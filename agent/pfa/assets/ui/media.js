// No external scripts or icons. The same transport runs in Studio, embeds and local files.
const transportIcons = {
  play: "M7 4 20 12 7 20Z",
  pause: "M7 5h3v14H7zM14 5h3v14h-3z",
  volume: "M3 9h4l5-4v14l-5-4H3zM16 9q3 3 0 6M19 6q6 6 0 12",
  muted: "M3 9h4l5-4v14l-5-4H3zM16 10l5 5m0-5-5 5",
  captions: "M4 4h16q2 0 2 2v12q0 2-2 2H4q-2 0-2-2V6q0-2 2-2M10 9H7v6h3M17 9h-3v6h3",
  expand: "M9 4H4v5m11-5h5v5M4 15v5h5m6 0h5v-5",
  shrink: "M4 9h5V4m6 0v5h5m-5 11v-5h5M9 20v-5H4",
  more: "M5 12h.5M12 12h.5M19 12h.5",
};

function clockText(value) {
  const time = Number.isFinite(value) ? Math.max(0, Math.floor(value)) : 0;
  return Math.floor(time / 60) + ":" + String(time % 60).padStart(2, "0");
}

/** @param {HTMLMediaElement} media */
export function bindMedia(media) {
  const shell = media.parentElement;
  const video = media.tagName === "VIDEO";
  const events = new AbortController();
  const listen = (target, name, callback) => target?.addEventListener?.(name, callback, { signal: events.signal });
  const el = (tag, parent, className) => {
    const node = document.createElement(tag);
    node.className = className;
    parent.append(node);
    return node;
  };
  const bar = el("div", shell, "transport");
  bar.setAttribute("role", "group");
  bar.setAttribute("aria-label", video ? "Playback controls" : media.getAttribute("aria-label") || "Audio playback");
  const row = el("div", bar, "transport-row");
  const icon = (button, name, label) => {
    if (button.dataset.icon === name) return;
    button.dataset.icon = name;
    button.setAttribute("aria-label", label);
    // Only static paths from transportIcons are inserted as markup.
    button.innerHTML = '<svg aria-hidden="true" viewBox="0 0 24 24"><path d="' + transportIcons[name] + '"/></svg>';
  };
  const tool = (name, label, action) => {
    const button = el("button", row, "transport-tool");
    button.type = "button";
    icon(button, name, label);
    button.onclick = action;
    return button;
  };
  function range(label, cls, step, update) {
    const input = el("input", row, cls);
    input.type = "range";
    input.min = "0";
    input.step = step;
    input.setAttribute("aria-label", label);
    input.oninput = () => update(input.valueAsNumber);
    return input;
  }
  function paint(input, value, max) {
    input.max = String(max);
    input.value = String(value);
    input.style.setProperty("--fill", (max ? value / max * 100 : 0) + "%");
  }

  let timer;
  function reveal() {
    clearTimeout(timer);
    bar.classList.remove("idle");
    if (video && !media.paused && panel.hidden) timer = setTimeout(() => bar.classList.add("idle"), 2500);
  }
  function toggle() {
    if (!media.paused) media.pause();
    else media.play().catch(() => reveal());
  }
  const play = tool("play", "Play", toggle);
  const seek = range("Seek", "transport-seek", "0.1", value => { media.currentTime = value; syncTime(); });
  const time = el("span", row, "transport-time");
  const mute = tool("volume", "Mute", () => {
    if (!media.volume) { media.volume = 1; media.muted = false; }
    else media.muted = !media.muted;
  });
  const volume = range("Volume", "transport-volume", "0.01", value => { media.volume = value; media.muted = !value; });
  const tracks = () => Array.from(media.textTracks || []).filter(t => ["subtitles", "captions"].includes(t.kind));
  function setTrack(target) {
    for (const track of tracks()) track.mode = target === track ? "showing" : "disabled";
    syncTracks();
  }
  const captions = tool("captions", "Captions", () => {
    setTrack(tracks().some(t => t.mode === "showing") ? null : tracks()[0]);
  });
  const more = tool("more", "Playback settings", () => panel.hidden ? settings() : hide());
  more.setAttribute("aria-expanded", "false");
  const full = tool("expand", "Enter fullscreen", async () => {
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else if (document.fullscreenEnabled) await shell.requestFullscreen();
      else media.webkitEnterFullscreen?.();
    } catch { reveal(); }
  });
  full.hidden = !video || !(document.fullscreenEnabled || media.webkitEnterFullscreen);
  const panel = el("div", shell, "transport-panel");
  panel.hidden = true;
  panel.setAttribute("role", "group");
  panel.setAttribute("aria-label", "Playback settings");

  function hide(focus = true) {
    panel.hidden = true;
    more.setAttribute("aria-expanded", "false");
    if (focus) more.focus({ preventScroll: true });
    reveal();
  }
  function settings() {
    panel.replaceChildren();
    function choice(label, selected, change) {
      const button = el("button", panel, "transport-option");
      button.type = "button";
      button.textContent = label;
      if (selected !== null) button.setAttribute("aria-pressed", String(selected));
      button.onclick = () => { change(); hide(); };
    }
    el("strong", panel, "").textContent = "Playback speed";
    for (const rate of [0.5, 0.75, 1, 1.25, 1.5, 2]) {
      choice(rate + "×", media.playbackRate === rate, () => media.playbackRate = rate);
    }
    if (tracks().length) {
      el("strong", panel, "").textContent = "Captions";
      choice("Off", !tracks().some(t => t.mode === "showing"), () => setTrack(null));
      tracks().forEach(t => choice(t.label || t.language, t.mode === "showing", () => setTrack(t)));
    }
    if (video && document.pictureInPictureEnabled && media.requestPictureInPicture) {
      choice("Picture in picture", null, () => {
        const switchMode = document.pictureInPictureElement ? document.exitPictureInPicture() : media.requestPictureInPicture();
        switchMode.catch(() => reveal());
      });
    }
    more.setAttribute("aria-expanded", "true");
    panel.hidden = false;
    panel.querySelector("[aria-pressed=true], button")?.focus({ preventScroll: true });
    reveal();
  }
  function syncTime() {
    const end = Number.isFinite(media.duration) ? media.duration : 0;
    seek.disabled = !end;
    paint(seek, media.currentTime, end);
    time.textContent = clockText(media.currentTime) + " / " + clockText(end);
    seek.setAttribute("aria-valuetext", time.textContent);
  }
  function syncPlay() {
    icon(play, media.paused ? "play" : "pause", media.paused ? "Play" : "Pause");
    reveal();
  }
  function syncVolume() {
    const silent = media.muted || !media.volume;
    icon(mute, silent ? "muted" : "volume", silent ? "Unmute" : "Mute");
    paint(volume, silent ? 0 : media.volume, 1);
  }
  function syncTracks() {
    captions.hidden = !tracks().length;
    captions.setAttribute("aria-pressed", String(tracks().some(t => t.mode === "showing")));
  }
  for (const event of ["timeupdate", "durationchange", "emptied", "loadedmetadata"]) listen(media, event, syncTime);
  for (const event of ["play", "pause", "ended"]) listen(media, event, syncPlay);
  for (const event of ["change", "addtrack", "removetrack"]) listen(media.textTracks, event, syncTracks);
  listen(media, "volumechange", syncVolume);
  listen(media, "click", () => {
    if (!panel.hidden) hide();
    else if (bar.classList.contains("idle")) reveal();
    else toggle();
  });
  listen(shell, "pointermove", reveal);
  listen(shell, "focusin", reveal);
  listen(document, "fullscreenchange", () => {
    if (document.fullscreenElement === shell) icon(full, "shrink", "Exit fullscreen");
    else icon(full, "expand", "Enter fullscreen");
  });
  for (const event of ["pointerdown", "focusin"]) listen(document, event, e => {
    if (!panel.hidden && !shell.contains(e.target)) hide(false);
  });
  listen(shell, "keydown", e => {
    if (!panel.hidden && e.key === "Escape") { e.preventDefault(); e.stopPropagation(); hide(); return; }
    if (e.target !== media) return;
    if (e.key === " " || e.key === "k") toggle();
    else if (e.key === "ArrowLeft" || e.key === "ArrowRight") media.currentTime = Math.max(0, media.currentTime + (e.key === "ArrowLeft" ? -5 : 5));
    else if (e.key === "m") mute.click();
    else return;
    e.preventDefault();
    reveal();
  });
  syncTime();
  syncPlay();
  syncVolume();
  syncTracks();
  shell.classList.add("media-shell");
  media.controls = false;
  if (video) media.tabIndex = 0;
  return () => {
    events.abort();
    clearTimeout(timer);
    panel.remove();
    bar.remove();
    shell.classList.remove("media-shell");
  };
}
