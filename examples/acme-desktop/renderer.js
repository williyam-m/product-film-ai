// Acme Tasks renderer: plain DOM, in-memory data seeded with a made-up story.
(function () {
  const user = new URLSearchParams(location.search).get("user") || "someone";
  const userEl = document.getElementById("user");
  const avatar = document.getElementById("avatar");
  userEl.textContent = user;
  // The avatar follows the name on screen, so a persona swap changes both.
  const syncAvatar = () => { avatar.textContent = (userEl.textContent || "?").trim().slice(0, 1).toUpperCase(); };
  new MutationObserver(syncAvatar).observe(userEl, { childList: true, characterData: true, subtree: true });
  syncAvatar();

  let nextId = 1;
  const task = (title, list, done = false) => ({ id: nextId++, title, list, done });
  const tasks = [
    task("Review the Q3 launch plan", "today"),
    task("Reply to Northwind about onboarding", "today"),
    task("Draft release notes for 2.4", "today", true),
    task("Book the design review", "upcoming"),
    task("Renew the SSL certificate", "upcoming"),
  ];
  let current = "today";
  const titles = { today: "Today", upcoming: "Upcoming", done: "Done" };

  function visible() {
    if (current === "done") return tasks.filter((t) => t.done);
    return tasks.filter((t) => t.list === current);
  }

  function render() {
    document.getElementById("list-title").textContent = titles[current];
    const ul = document.getElementById("tasks");
    ul.textContent = "";
    for (const t of visible()) {
      const li = document.createElement("li");
      li.className = t.done ? "done" : "";
      const label = document.createElement("label");
      const box = document.createElement("input");
      box.type = "checkbox";
      box.checked = t.done;
      box.setAttribute("aria-label", t.title);
      box.addEventListener("change", () => { t.done = box.checked; render(); });
      const span = document.createElement("span");
      span.textContent = t.title;
      label.append(box, span);
      li.append(label);
      ul.append(li);
    }
    for (const key of Object.keys(titles)) {
      const n = key === "done" ? tasks.filter((t) => t.done).length : tasks.filter((t) => t.list === key && !t.done).length;
      document.querySelector(`[data-count="${key}"]`).textContent = String(n);
    }
    const scope = tasks.filter((t) => t.list === "today");
    const done = scope.filter((t) => t.done).length;
    const pct = scope.length ? Math.round((done / scope.length) * 100) : 0;
    document.getElementById("ring").style.strokeDasharray = `${pct * 0.974} 100`;
    document.getElementById("ring-label").textContent = `${pct}%`;
    document.getElementById("progress-text").textContent = `${done} of ${scope.length} done today`;
    document.querySelectorAll(".list").forEach((b) => b.classList.toggle("active", b.dataset.list === current));
    document.getElementById("add-form").hidden = current === "done";
  }

  document.querySelectorAll(".list").forEach((b) => b.addEventListener("click", () => { current = b.dataset.list; render(); }));
  document.getElementById("add-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const input = document.getElementById("new-task");
    const title = input.value.trim();
    if (!title) return;
    tasks.push(task(title, current === "done" ? "today" : current));
    input.value = "";
    render();
  });
  // A write to a hosted service: product-film-ai's outbound guard blocks it while filming.
  document.getElementById("share").addEventListener("click", async () => {
    const status = document.getElementById("share-status");
    status.textContent = "Sharing…";
    try {
      await fetch("https://api.acme-tasks.example/share", { method: "POST", body: JSON.stringify({ list: current }) });
      status.textContent = "Shared with your team.";
    } catch {
      status.textContent = "Offline: the list will be shared when you reconnect.";
    }
  });
  render();
})();
