// This adapter is included only in a course ZIP. It never contacts the product-film-ai server.
function createCoursePlayer(byId, lessons, release) {
  const saved = byId("saved");
  const movie = byId("movie"), frame = byId("player");
  const start = Date.now();
  let connected = false, review = false, finished = false, credited = false;
  let lastState = "", currentTour = 0, onComplete, captions;

  function findAPI(win) {
    try {
      for (let i = 0; win && i < 32; i++) {
        if (typeof win.API?.LMSInitialize === "function") return win.API;
        if (win.parent === win) break;
        win = win.parent;
      }
    } catch { /* A cross-origin frame cannot supply the SCORM API. */ }
    return null;
  }

  const api = findAPI(window) || findAPI(window.opener);
  const managed = !!api || window.parent !== window || location.protocol !== "file:";
  const truth = result => String(result) === "true";
  function get(name) {
    const value = api.LMSGetValue(name);
    const code = String(api.LMSGetLastError?.() ?? "0");
    // Some hosts use 403 (uninitialized) for a first attempt without suspend data.
    if (code !== "0" && !(name === "cmi.suspend_data" && !value && code === "403")) throw new Error();
    return value;
  }
  function protectRecord() {
    review = true;
    saved.textContent = "Could not load LMS progress. Record unchanged.";
  }
  if (managed) {
    // A shared LMS origin must never restore another learner's local browser progress.
    byId("reset").hidden = true;
    saved.textContent = "LMS unavailable. Progress lasts until you leave.";
    try {
      connected = !!api && truth(api.LMSInitialize(""));
      if (connected) {
        const status = get("cmi.core.lesson_status");
        credited = status === "completed" || status === "passed";
        review = credited || ["browse", "review"].includes(get("cmi.core.lesson_mode")) || get("cmi.core.credit") === "no-credit";
        if (review) saved.textContent = "Review mode · LMS record unchanged";
      }
    } catch { protectRecord(); }
  }

  function read() {
    if (!connected) return null;
    try {
      const value = get("cmi.suspend_data");
      if (!value) return null;
      const state = JSON.parse(value);
      return state.release === release ? JSON.stringify(state) : null;
    } catch { protectRecord(); return null; }
  }

  function save(data, index, complete) {
    if (!connected || review || finished || lastState === data) return;
    try {
      const value = JSON.stringify({...JSON.parse(data), release});
      if (value.length > 4096) throw new Error();
      const set = (name, value) => truth(api.LMSSetValue(name, value));
      const resume = set("cmi.suspend_data", value);
      set("cmi.core.lesson_location", String(index + 1));
      const status = set("cmi.core.lesson_status", credited || complete ? "completed" : "incomplete");
      const exit = set("cmi.core.exit", credited || complete ? "" : "suspend");
      if (!truth(api.LMSCommit("")) || !status) throw new Error();
      credited ||= complete;
      byId("retry").hidden = true;
      if (!resume || !exit) {
        saved.textContent = "Status saved. LMS resume unavailable.";
        return;
      }
      lastState = data;
      saved.textContent = credited ? "Completion sent to LMS" : "Progress saved to LMS";
    } catch {
      lastState = "";
      saved.textContent = "LMS save failed. Keep this page open and retry.";
      byId("retry").hidden = false;
    }
  }

  function finish() {
    if (finished || !connected) return;
    finished = true;
    try {
      if (!review) {
        const elapsed = Math.max(0, Math.round((Date.now() - start) / 10));
        const pad = n => String(n % 60).padStart(2, "0");
        const hours = String(Math.floor(elapsed / 360000)).padStart(4, "0");
        const time = hours + ":" + pad(Math.floor(elapsed / 6000)) + ":" + pad(Math.floor(elapsed / 100)) +
          "." + String(elapsed % 100).padStart(2, "0");
        api.LMSSetValue("cmi.core.session_time", time);
        api.LMSCommit("");
      }
    } catch { /* Always close the LMS session, even when optional fields are unsupported. */ }
    try { api.LMSFinish(""); } catch {}
  }

  window.addEventListener("message", event => {
    const localFile = location.protocol === "file:" && event.origin === "null";
    if (currentTour && event.source === frame.contentWindow && (localFile || event.origin === location.origin) &&
        event.data === "pfa:tourcomplete:" + currentTour) onComplete();
  });

  function open(film, index, tour, position, complete, trackPosition) {
    movie.pause();
    movie.hidden = tour;
    frame.hidden = !tour;
    currentTour = tour ? index + 1 : 0;
    onComplete = complete;
    movie.onloadedmetadata = movie.onended = movie.ontimeupdate = movie.onerror = null;
    movie.replaceChildren();
    if (captions) URL.revokeObjectURL(captions);
    if (tour) {
      movie.removeAttribute("src");
      movie.load();
      frame.src = film.folder + "practice.html";
      return;
    }
    frame.removeAttribute("src");
    movie.setAttribute("aria-label", film.title);
    movie.onloadedmetadata = () => { if (position) movie.currentTime = position; };
    movie.onended = complete;
    movie.ontimeupdate = () => trackPosition(movie);
    movie.onerror = () => { byId("error").hidden = false; };
    // A local file URL cannot reliably fetch a sibling .vtt. Use the included track text.
    captions = URL.createObjectURL(new Blob([film.vtt], {type: "text/vtt"}));
    const track = document.createElement("track");
    track.kind = "captions";
    track.label = film.lang || "Original";
    track.srclang = film.lang || "en";
    track.default = !!film.lang;
    track.src = captions;
    movie.append(track);
    movie.src = film.folder + "film.mp4";
    movie.load();
  }

  return {managed, open, read, save, finish};
}
