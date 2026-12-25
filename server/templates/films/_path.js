(() => {
  const byId = id => document.getElementById(id);
  const lessons = JSON.parse(byId("playlist").textContent);
  const path = document.querySelector("main").dataset.path;
  const frame = byId("player"), search = byId("find"), list = byId("contents");
  const language = byId("language");
  const course = byId("movie") ? createCoursePlayer(byId, lessons, path) : null;
  const key = "pfa.path." + path;
  const params = new URLSearchParams(course ? "" : location.search);
  const requested = lessons.findIndex(f => f.slug === params.get("film"));
  let store = {};
  try { store = JSON.parse(course?.managed ? course.read() : localStorage.getItem(key)) || {}; } catch {}
  const positions = {};
  for (const f of lessons) {
    const value = store.positions?.[f.cut] ?? (store.cut === f.cut ? store.position : 0);
    if (Number.isFinite(value) && value > 0 && value < f.duration) positions[f.cut] = value;
  }
  const completed = new Set(lessons.filter(f => Array.isArray(store.done) && store.done.includes(f.cut)).map(f => f.cut));
  let index = -1, tour = false, position = 0, lastWrite = 0;

  function save() {
    if (index < 0) return;
    try {
      const cut = lessons[index].cut;
      positions[cut] = Math.round(position * 100) / 100;
      const data = JSON.stringify({cut, done: [...completed], positions, tour});
      if (course?.managed) course.save(data, index, completed.size === lessons.length);
      else localStorage.setItem(key, data);
    } catch {
      byId("saved").textContent = "Progress lasts until you leave";
    }
  }

  function link(timed) {
    const url = new URL("/learn/" + path, location.origin);
    url.searchParams.set("film", lessons[index].slug);
    if (tour) url.searchParams.set("tour", "1");
    if (language?.value) url.searchParams.set("lang", language.value);
    if (timed && !tour && position > 0) url.searchParams.set("t", position.toFixed(2));
    return url;
  }

  function navigate(url) {
    if (location.pathname.endsWith("/embed")) url.pathname += "/embed";
    return url.href;
  }

  function text(tag, value, cls) {
    const el = document.createElement(tag);
    el.textContent = value;
    if (cls) el.className = cls;
    return el;
  }

  function localize(node, film) {
    node.dir = "auto";
    node.lang = film.lang || "en";
    return node;
  }

  function contents() {
    const q = search.value.trim().toLocaleLowerCase();
    let matches = 0;
    const fragment = document.createDocumentFragment();
    lessons.forEach((f, i) => {
      const lines = q ? f.lines.filter(line => (line.chapter + " " + line.text).toLocaleLowerCase().includes(q)) : [];
      if (q && !lines.length && !f.title.toLocaleLowerCase().includes(q)) return;
      matches++;
      const button = document.createElement("button");
      button.dataset.index = i;
      const checked = completed.has(f.cut);
      const num = text("span", checked ? "✓" : String(i + 1), checked ? "num checked" : "num");
      if (checked) num.setAttribute("aria-label", "Completed");
      const info = document.createElement("span");
      info.append(localize(text("bdi", f.title), f));
      info.append(text("small", [f.length, f.lines.length + (f.lines.length === 1 ? " step" : " steps"),
        f.tour ? "Interactive" : "", language?.value && !f.lang ? "Original" : ""].filter(Boolean).join(" · ")));
      button.append(num, info);
      if (index === i) button.setAttribute("aria-current", "step");
      if (positions[f.cut] && !checked && index !== i) {
        const seconds = Math.floor(positions[f.cut]);
        info.append(text("small", "Resume at " + Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0")));
      }
      button.onclick = () => open(i, false, positions[f.cut] || 0, true);
      fragment.append(button);
      for (const line of lines) {
        const hit = text("button", "", "match");
        const label = [line.chapter, line.text].filter(Boolean).join(" · ");
        hit.append(text("time", line.time), localize(text("span", label), f));
        hit.onclick = () => open(i, false, line.start, true);
        fragment.append(hit);
      }
    });
    list.replaceChildren(fragment);
    byId("results").hidden = !q;
    byId("results").textContent = matches ? matches + (matches === 1 ? " matching lesson" : " matching lessons") :
      "No matches. Try another word.";
  }

  function update() {
    const done = completed.has(lessons[index].cut);
    byId("done").setAttribute("aria-pressed", String(done));
    byId("done").textContent = done ? "✓ Completed" : "Mark complete";
    byId("count").textContent = completed.size === lessons.length ? "Path complete" : completed.size + " of " + lessons.length + " complete";
    byId("progress").value = completed.size;
    const last = index === lessons.length - 1;
    const unfinished = lessons.findIndex((f, i) => i !== index && !completed.has(f.cut));
    byId("next").hidden = last && unfinished === -1;
    byId("next").textContent = last ? "Continue →" : "Next lesson →";
    byId("next").onclick = () => {
      const next = last ? unfinished : index + 1;
      open(next, false, positions[lessons[next].cut] || 0, true);
    };
    const focused = document.activeElement?.dataset.index;
    contents();
    if (focused) list.querySelector('[data-index="' + focused + '"]')?.focus({preventScroll:true});
    const active = list.querySelector("[aria-current]");
    if (active && !search.value) {
      const row = active.getBoundingClientRect(), box = list.getBoundingClientRect();
      if (row.top < box.top || row.bottom > box.bottom) list.scrollTop += row.top - box.top - 8;
    }
    save();
  }

  function complete() {
    completed.add(lessons[index].cut);
    position = 0;
    update();
  }

  function open(i, interactive, start, focus = false) {
    if (index >= 0) save();
    const f = lessons[i];
    index = i;
    tour = interactive && f.tour;
    position = Number.isFinite(start) && start > 0 && start < f.duration ? start : 0;
    byId("error").hidden = true;
    byId("done").disabled = false;
    frame.closest(".stage").classList.toggle("interactive", tour);
    frame.title = f.title;
    if (course) {
      course.open(f, i, tour, position, complete, trackPosition);
    } else {
      const src = new URL("/embed/" + f.slug, location.origin);
      src.searchParams.set("pfa_path", path);
      src.searchParams.set("cut", f.cut);
      if (f.lang) src.searchParams.set("lang", f.lang);
      if (tour) src.searchParams.set("tour", "1");
      else if (position) src.searchParams.set("t", position.toFixed(2));
      frame.src = src.href;
    }
    byId("title").textContent = f.title;
    localize(byId("title"), f);
    byId("number").textContent = "Lesson " + (i + 1) + " of " + lessons.length + (language?.value && !f.lang ? " · Original language" : "");
    byId("tour").hidden = !f.tour;
    byId("watch").setAttribute("aria-pressed", String(!tour));
    byId("tour").setAttribute("aria-pressed", String(tour));
    const lang = f.lang ? "?lang=" + f.lang : "";
    byId("guide").href = course ? f.folder + "index.html" : "/f/" + f.slug + "/guide" + lang;
    byId("full").href = course ? f.folder + "transcript.txt" : "/f/" + f.slug + lang;
    if (focus) {
      byId("title").focus({preventScroll:true});
      if (frame.getBoundingClientRect().top < 0) frame.scrollIntoView({block:"start"});
    }
    // Keep an explicit lesson link independent of the local resume point.
    if (!course) try { history.replaceState(null, "", navigate(link(false))); } catch {}
    update();
  }

  function trackPosition(video) {
    if (video.ended || video.readyState < 1 || !Number.isFinite(video.currentTime)) return;
    position = video.currentTime;
    if (Date.now() - lastWrite > (course?.managed ? 15000 : 3000)) { save(); lastWrite = Date.now(); }
  }

  if (!course) frame.addEventListener("load", () => {
    const doc = frame.contentDocument;
    if (!doc || doc.URL === "about:blank" || doc.URL !== frame.src) return;
    const video = doc.querySelector("video");
    if (tour && doc.getElementById("slides")) {
      doc.addEventListener("tourcomplete", complete);
    } else if (!tour && video) {
      video.addEventListener("ended", complete);
      video.addEventListener("timeupdate", () => trackPosition(video));
    } else {
      byId("error").hidden = false;
      byId("done").disabled = true;
    }
  });
  if (course) byId("retry").onclick = save;
  window.addEventListener("pagehide", () => { save(); course?.finish(); });
  document.addEventListener("visibilitychange", () => { if (document.hidden) save(); });
  window.addEventListener("pageshow", e => { if (e.persisted) location.reload(); });
  search.oninput = () => { contents(); list.scrollTop = 0; };
  byId("done").onclick = () => {
    if (completed.delete(lessons[index].cut)) update();
    else complete();
  };
  byId("reset").onclick = async () => {
    if (!await confirmAction("Clear your progress for this path on this device?", "Reset progress")) return;
    completed.clear();
    for (const cut of Object.keys(positions)) delete positions[cut];
    index = -1;
    search.value = "";
    open(0, false, 0, true);
  };
  byId("watch").onclick = () => { if (tour) open(index, false, position); };
  byId("tour").onclick = () => { if (!tour) open(index, true, position); };
  if (!course) byId("copy").onclick = async () => {
    const url = link(true).href;
    try {
      await navigator.clipboard.writeText(url);
      byId("copy").lastElementChild.textContent = "Link copied";
      setTimeout(() => byId("copy").lastElementChild.textContent = "Copy lesson link", 1800);
    } catch { void showCopy("Copy lesson link", url); }
  };
  language?.addEventListener("change", () => location.assign(navigate(link(true))));
  document.querySelector(".layout").hidden = false;
  const saved = lessons.findIndex(f => f.cut === store.cut);
  const initial = requested >= 0 ? requested : Math.max(0, saved);
  const resume = saved === initial && !params.has("t") && requested < 0;
  open(initial, params.has("tour") ? params.get("tour") === "1" : resume && !!store.tour,
    params.has("t") ? Number(params.get("t")) : positions[lessons[initial].cut] || 0);
})();
