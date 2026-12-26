"""Per-frame motion plan: camera (auto zoom and pan), cursor path, clicks, overlays.

Everything here is plain numbers computed once per render, so the film can be rendered in
parallel chunks that all agree on where the camera and cursor are at every frame.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from pfa.manifest import Manifest

from .timeline import Timeline

CLICK_ACTIONS = {"click", "dblclick", "select", "drag", "fill"}


@dataclass
class Layout:
    """Where the window and its content sit on the canvas (canvas pixels)."""

    canvas_w: int
    canvas_h: int
    win_x: float
    win_y: float
    win_w: float
    win_h: float
    bar_h: float  # toolbar height on canvas
    content_x: float
    content_y: float
    content_w: float
    content_h: float
    vw: int  # viewport CSS width
    vh: int

    def css_to_canvas(self, x: float, y: float) -> tuple[float, float]:
        return (self.content_x + x * self.content_w / self.vw, self.content_y + y * self.content_h / self.vh)

    def as_dict(self) -> dict:
        return self.__dict__.copy()


def make_layout(canvas: tuple[int, int], viewport: tuple[int, int], frame: str) -> Layout:
    cw, ch = canvas
    vw, vh = viewport
    unit = cw / 1920
    margin_x, margin_top, margin_bottom = 120 * unit, 70 * unit, 86 * unit
    bar_css = 0 if frame == "none" else 40
    max_w = cw - 2 * margin_x
    max_h = ch - margin_top - margin_bottom
    # window aspect: content + toolbar (toolbar scales with content)
    scale = min(max_w / vw, max_h / (vh + bar_css))
    content_w, content_h = vw * scale, vh * scale
    bar_h = bar_css * scale
    win_w, win_h = content_w, content_h + bar_h
    win_x = (cw - win_w) / 2
    win_y = margin_top + (max_h - win_h) / 2
    return Layout(cw, ch, win_x, win_y, win_w, win_h, bar_h, win_x, win_y + bar_h, content_w, content_h, vw, vh)


def _smoothstep(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def _ease_in_out(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return 4 * x * x * x if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def _box_scale(box: dict, vw: int, vh: int, strength: float) -> float:
    s = min(0.46 * vw / max(box["w"], 1), 0.46 * vh / max(box["h"], 1))
    s = min(max(s, 1.0), 1.75)
    return 1 + (s - 1) * strength


@dataclass
class Plan:
    camera: list[tuple[float, float, float]]  # (scale, cx, cy) canvas px
    cursor: list[tuple[float, float] | None]  # css px
    clicks: list[tuple[float, float, float]]  # (t_out, x_css, y_css)
    keys: list[float]  # t_out of key presses (sounds)
    keycaps: list[tuple[float, float, str]]
    callouts: list[tuple[float, float, str, dict | None]]
    highlights: list[tuple[float, float, dict]]

    def as_dict(self) -> dict:
        return {
            "camera": [[round(a, 4), round(b, 2), round(c, 2)] for a, b, c in self.camera],
            "cursor": [[round(p[0], 1), round(p[1], 1)] if p else None for p in self.cursor],
            "clicks": [[round(t, 3), x, y] for t, x, y in self.clicks],
            "keys": [round(t, 3) for t in self.keys],
            "keycaps": [list(k) for k in self.keycaps],
            "callouts": [list(c) for c in self.callouts],
            "highlights": [list(h) for h in self.highlights],
        }


def focus_box(framing: dict, layout: Layout) -> dict:
    return {k: v * (layout.vw if k in ("x", "w") else layout.vh) for k, v in framing.items()}


def _directed_camera(layout: Layout, framing: dict, fraction: float):
    """Cut directly to the selected subject, leaving room below for subtitles."""
    box = focus_box(framing, layout)
    scale = min(layout.canvas_w * 0.84 / (layout.content_w * framing["w"]),
                layout.canvas_h * 0.60 / (layout.content_h * framing["h"]), 2.65)
    # A gentle push settles before the final frame. Never crop into the chosen area.
    scale = 1 + max(0.0, scale - 1) * (0.94 + 0.06 * _smoothstep(fraction * 1.5))
    cx = box["x"] + box["w"] / 2
    cy = box["y"] + box["h"] / 2 + 0.075 * layout.canvas_h / scale * layout.vh / layout.content_h
    return _camera_canvas(layout, scale, cx, cy)


def _action_time(step, footage_len):
    return min(step.t_act if step.t_act is not None else step.t_start + 0.3, footage_len)


def sound_events(manifest: Manifest, tl: Timeline):
    """Reconstruct only the interaction sounds, without planning any camera frames."""
    beats = {b.id: b for b in manifest.beats}
    clicks, keys = [], []
    for seg in tl.beats():
        length = seg.footage_end - seg.footage_start
        for st in beats[seg.beat_id].steps:
            at = seg.out_start + _action_time(st, length)
            if st.action in CLICK_ACTIONS and st.point:
                clicks.append((at, *st.point))
            keys.extend(seg.out_start + k for k in st.keystrokes if k <= length)
            if st.key_display:
                keys.append(at)
    return clicks, sorted(keys)


def build(manifest: Manifest, tl: Timeline, layout: Layout, fps: int, style: dict) -> Plan:
    n = max(1, int(math.ceil(tl.duration * fps)))
    beats = {b.id: b for b in manifest.beats}
    vw, vh = layout.vw, layout.vh
    strength = float(style.get("zoom_strength", 1.0))
    show_cursor = bool(style.get("cursor", True)) and manifest.kind in {"web", "electron"}

    # ---- targets: (t_out_start, scale, x_css, y_css) step function
    targets: list[tuple[float, float, float, float]] = [(0.0, 1.0, vw / 2, vh / 2)]
    clicks, keys = sound_events(manifest, tl)
    keycaps: list[tuple[float, float, str]] = []
    callouts: list[tuple[float, float, str, dict | None]] = []
    highlights: list[tuple[float, float, dict]] = []
    waypoints: list[tuple[float, float, float]] = []  # (t_arrive_out, x, y)

    segs = tl.beats()
    directed = {seg.beat_id: seg.framing for seg in segs if seg.framing}
    pointer_end = {}
    for si, seg in enumerate(segs):
        beat = beats[seg.beat_id]
        base = seg.out_start
        local_end = seg.out_end - seg.out_start
        footage_len = seg.footage_end - seg.footage_start
        interests: list[tuple[float, dict]] = []
        for st in beat.steps:
            t_act = _action_time(st, footage_len)
            if st.box:
                interests.append((t_act, st.box.model_dump()))
            if st.point and show_cursor:
                waypoints.append((base + t_act, st.point[0], st.point[1]))
                if st.action != "type":
                    pointer_end[beat.id] = base + t_act + 0.45
            if style.get("show_labels") and st.key_display:
                keycaps.append((base + t_act, min(base + t_act + 1.4, seg.out_end), st.key_display))
        focus = beat.focus.model_dump() if beat.focus else None
        # A trailing wait is not an interaction. A result recorded after an off-camera
        # wait is already on screen at the first frame of its beat.
        last_step_end = max((s.t_end for s in beat.steps if s.action != "wait"), default=0.0)
        if seg.framing:
            focus = focus_box(seg.framing, layout)
        if focus:
            interests.append((min(last_step_end, footage_len), focus))
        mode = seg.zoom if style.get("zoom") != "off" else "off"
        if seg.beat_id in directed:
            targets.append((base, 1.0, vw / 2, vh / 2))
        elif mode != "off" and interests:
            for t_i, box in interests:
                cx, cy = box["x"] + box["w"] / 2, box["y"] + box["h"] / 2
                s = _box_scale(box, vw, vh, strength)
                if box is focus and seg.payoff and 0 < box["w"] <= vw * 0.6:
                    # Text results often span a column. Fit the column with a readable margin.
                    fit = min(layout.canvas_w * 0.8 / (layout.content_w * box["w"] / vw),
                              layout.canvas_h * 0.56 / max(1, layout.content_h * box["h"] / vh), 2.2)
                    s = max(s, 1 + (fit - 1) * min(1, strength))
                targets.append((base + max(0.0, t_i - 0.55), s, cx, cy))
            nxt = segs[si + 1] if si + 1 < len(segs) else None
            next_early = False
            if nxt:
                nb = beats[nxt.beat_id]
                firsts = [(s.t_act or s.t_start) for s in nb.steps if s.box]
                next_early = bool(firsts) and firsts[0] < 1.4
            if seg.payoff and focus:
                # Keep the result legible to the cut, then release it for the next scene.
                if nxt:
                    targets.append((seg.out_end, 1.0, vw / 2, vh / 2))
            elif not next_early:
                # A late release must never override the next beat's first focus.
                release = max(local_end - 0.75, interests[-1][0] + 0.6)
                targets.append((min(base + release, seg.out_end), 1.0, vw / 2, vh / 2))
        elif mode == "off":
            targets.append((base, 1.0, vw / 2, vh / 2))
        anchor = focus or (interests[-1][1] if interests else None)
        if style.get("show_labels") and seg.callout:
            t0 = base + (interests[0][0] if interests else 0.5)
            callouts.append((t0, seg.out_end - 0.15, seg.callout, anchor))
        if seg.highlight and anchor:
            highlights.append((base + min(last_step_end, max(local_end - 1.2, 0.3)), seg.out_end - 0.1, anchor))
    # Cards: wide.
    for seg in tl.segments:
        if seg.kind != "beat":
            targets.append((seg.out_start, 1.0, vw / 2, vh / 2))
    targets.sort(key=lambda x: x[0])

    # ---- camera: spring towards the target at each frame
    target_index = 0

    camera: list[tuple[float, float, float]] = []
    s, x, y = 1.0, vw / 2, vh / 2
    vs = vx = vy = 0.0
    w_s, w_p = 5.2, 5.8
    substeps = max(2, math.ceil(16 / fps))  # stable spring integration at low capture rates
    h = 1 / (fps * substeps)
    for i in range(n):
        while target_index + 1 < len(targets) and targets[target_index + 1][0] <= i / fps:
            target_index += 1
        _, ts, tx, ty = targets[target_index]
        for _ in range(substeps):
            vs += (w_s * w_s * (ts - s) - 2 * w_s * vs) * h
            s += vs * h
            vx += (w_p * w_p * (tx - x) - 2 * w_p * vx) * h
            x += vx * h
            vy += (w_p * w_p * (ty - y) - 2 * w_p * vy) * h
            y += vy * h
        seg = tl.at(i / fps)
        if seg.kind != "beat":
            s, x, y, vs, vx, vy = 1.0, vw / 2, vh / 2, 0.0, 0.0, 0.0
        if seg.beat_id in directed:
            camera.append(_directed_camera(layout, directed[seg.beat_id], (i / fps - seg.out_start) / seg.duration))
        else:
            camera.append(_camera_canvas(layout, max(1.0, s), x, y))

    # ---- cursor: eased glides between waypoints
    cursor: list[tuple[float, float] | None] = [None] * n
    if show_cursor:
        waypoints.sort()
        pos = (vw * 0.62, vh * 0.58)
        wp_i = 0
        move_from, move_to, m_t0, m_t1 = pos, pos, 0.0, 0.0
        for i in range(n):
            t = i / fps
            seg = tl.at(t)
            while wp_i < len(waypoints) and waypoints[wp_i][0] - 0.9 <= t and (wp_i == 0 or t >= m_t1):
                ta, wx, wy = waypoints[wp_i]
                cur = _lerp_path(move_from, move_to, m_t0, m_t1, t)
                dist = math.hypot(wx - cur[0], wy - cur[1])
                travel = min(max(dist / 1300, 0.32), 0.85)
                move_from, move_to = cur, (wx, wy)
                m_t0, m_t1 = max(t, ta - travel), ta
                wp_i += 1
            pos = _lerp_path(move_from, move_to, m_t0, m_t1, t)
            # On a tight shot, a parked pointer obscures the words being typed or read.
            if seg.kind == "beat" and (seg.beat_id not in directed or t < pointer_end.get(seg.beat_id, 0)):
                cursor[i] = pos
    return Plan(camera, cursor, clicks, keys, keycaps, callouts, highlights)


def _lerp_path(a, b, t0, t1, t) -> tuple[float, float]:
    if t1 <= t0 or t >= t1:
        return b if t >= t1 else a
    if t <= t0:
        return a
    k = _ease_in_out((t - t0) / (t1 - t0))
    # a slight arc feels more human than a straight line
    mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    dx, dy = b[0] - a[0], b[1] - a[1]
    arc = 0.08
    cx, cy = mx - dy * arc, my + dx * arc
    x = (1 - k) ** 2 * a[0] + 2 * (1 - k) * k * cx + k * k * b[0]
    y = (1 - k) ** 2 * a[1] + 2 * (1 - k) * k * cy + k * k * b[1]
    return (x, y)


def _camera_canvas(L: Layout, s: float, x_css: float, y_css: float) -> tuple[float, float, float]:
    """Camera centre on the canvas for a zoom of ``s`` on CSS point (x, y), clamped to the window."""
    cw, ch = L.canvas_w, L.canvas_h
    if s <= 1.0001:
        return (1.0, cw / 2, ch / 2)
    px, py = L.css_to_canvas(x_css, y_css)
    view_w, view_h = cw / s, ch / s
    # Blend from canvas centre (s=1) to the focus point as zoom grows.
    k = _smoothstep((s - 1.0) / 0.35)
    tx = cw / 2 + (px - cw / 2) * k
    ty = ch / 2 + (py - ch / 2) * k
    lo_x, hi_x = L.win_x + view_w / 2, L.win_x + L.win_w - view_w / 2
    lo_y, hi_y = L.win_y + view_h / 2, L.win_y + L.win_h - view_h / 2
    tx = min(max(tx, lo_x), hi_x) if lo_x <= hi_x else L.win_x + L.win_w / 2
    ty = min(max(ty, lo_y), hi_y) if lo_y <= hi_y else L.win_y + L.win_h / 2
    # The view must always stay inside the canvas.
    tx = min(max(tx, view_w / 2), cw - view_w / 2)
    ty = min(max(ty, view_h / 2), ch - view_h / 2)
    return (s, tx, ty)


def tour_stops(manifest: Manifest, tl: Timeline, layout: Layout, plan: Plan) -> list[dict]:
    """Point to real controls just before each visible interaction, in output image coordinates."""
    if manifest.kind not in {"web", "electron"}:
        return []
    beats = {b.id: b for b in manifest.beats}
    stops = []
    fps = manifest.fps
    width, height = layout.canvas_w, layout.canvas_h
    for number, segment in enumerate(tl.beats(), 1):
        for step in beats[segment.beat_id].steps:
            if not step.point or step.action not in {"click", "dblclick", "type", "fill", "select"}:
                continue
            # The frame prior to activation still shows the control that the viewer should use.
            t = max(step.t_start, step.t_act - 0.12) if step.t_act is not None else step.t_start + 0.06
            t = min(t, segment.footage_end - segment.footage_start - 0.04)
            frame = max(math.ceil(segment.out_start * fps), int((segment.out_start + t) * fps))
            if frame >= len(plan.camera) or (stops and frame <= stops[-1]["frame"]):
                continue
            scale, cx, cy = plan.camera[frame]
            px, py = layout.css_to_canvas(*step.point)
            x = 0.5 + (px - cx) * scale / width
            y = 0.5 + (py - cy) * scale / height
            if not (0 <= x <= 1 and 0 <= y <= 1):
                continue
            stops.append({"step": number, "frame": frame, "x": round(100 * x, 3), "y": round(100 * y, 3)})
    # Limit the image budget on long recordings without cutting off the end of the journey.
    if len(stops) > 64:
        stops = [stops[round(n * (len(stops) - 1) / 63)] for n in range(64)]
    return stops
