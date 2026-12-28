// Shared by the workspace and the published viewer. Only static markup goes into innerHTML.
export function showPathGuide(pathId, bindSelect, initialLanguage = "") {
  const dialog = document.createElement("dialog");
  dialog.className = "picker path-guide";
  dialog.setAttribute("aria-label", "Copy for AI");
  dialog.innerHTML = `
    <section>
      <button type="button" aria-label="Close" class="close-guide">×</button>
      <h2>Copy for AI</h2>
      <p>Paste the published steps into your assistant, or share a live link. Links give access to the entire path, including unlisted films.</p>
      <div class="guide-options">
        <label>Include<select class="select" aria-label="Include lessons"><option value="">All lessons</option></select></label>
        <label>Language<select class="select" aria-label="Guide language"><option value="">Original</option></select></label>
      </div>
      <textarea aria-label="Markdown preview" readonly spellcheck="false"></textarea>
      <div class="guide-message"><span role="status"></span><button type="button" hidden>Retry</button></div>
      <div class="guide-buttons">
        <button type="button">Copy Markdown link</button>
        <button type="button">Copy JSON link</button>
        <button type="button">Copy guide</button>
      </div>
    </section>`;
  const [lesson, language] = dialog.querySelectorAll("select");
  const preview = dialog.querySelector("textarea");
  const message = dialog.querySelector("[role=status]");
  const retry = dialog.querySelector(".guide-message button");
  const buttons = dialog.querySelectorAll(".guide-buttons button");
  const [md, json, copy] = buttons;
  const cleanups = [bindSelect(lesson), bindSelect(language)];
  const base = "/learn/" + encodeURIComponent(pathId);
  let pending, canonical, markdown;
  function endpoint(ext, lang, slug) {
    const params = new URLSearchParams();
    if (lang) params.set("lang", lang);
    if (slug) params.set("film", slug);
    return "/guide." + ext + (params.size ? "?" + params : "");
  }

  async function load(lang, slug) {
    pending?.abort();
    const controller = pending = new AbortController();
    const options = { signal: controller.signal, credentials: "omit", cache: "no-store" };
    buttons.forEach(b => b.disabled = true);
    retry.hidden = true;
    preview.value = "";
    message.textContent = "Loading published guide…";
    try {
      const url = new URL(base + "/guide.json", location.origin);
      url.searchParams.set("outline", "1");
      if (lang) url.searchParams.set("lang", lang);
      const [outline, text] = await Promise.all([
        fetch(url, options), fetch(base + endpoint("md", lang, slug), options),
      ]);
      if (!outline.ok || !text.ok || !text.headers.get("Content-Type")?.startsWith("text/markdown")) {
        throw new Error("Guide unavailable");
      }
      const [data, body] = await Promise.all([outline.json(), text.text()]);
      if (controller.signal.aborted) return;
      canonical = data.url.split("?")[0];
      language.replaceChildren(new Option("Original", ""));
      for (const [code, name] of Object.entries(data.languages)) language.add(new Option(name, code));
      if (lang && !data.languages[lang]) language.add(new Option(lang + " (unavailable)", lang));
      language.value = lang;
      lesson.replaceChildren(new Option("All lessons (" + data.lessons.length + ")", ""));
      for (const f of data.lessons) lesson.add(new Option(f.number + ". " + f.title, f.slug));
      lesson.value = slug;
      if (slug && !lesson.value) throw new Error("Lesson changed");
      markdown = preview.value = body;
      preview.scrollTop = 0;
      message.textContent = data.task_needs_review ? "Task notes are hidden until reviewed." :
        "Copied text stays as shown. Links follow published changes.";
      buttons.forEach(b => b.disabled = false);
    } catch {
      if (controller.signal.aborted) return;
      message.textContent = "Couldn’t load this guide. Check that the path and lessons are still available.";
      retry.hidden = false;
    }
  }

  async function write(value, success) {
    const current = pending;
    try {
      await navigator.clipboard.writeText(value);
      if (current !== pending) return;
      message.textContent = success;
      preview.value = markdown;
    } catch {
      if (current !== pending) return;
      preview.value = value;
      preview.focus();
      preview.select();
      message.textContent = "Clipboard unavailable. Copy the selected text manually.";
    }
  }
  md.onclick = () => write(canonical + endpoint("md", language.value, lesson.value), "Markdown link copied");
  json.onclick = () => write(canonical + endpoint("json", language.value, lesson.value), "JSON link copied");
  copy.onclick = () => write(markdown, "Guide copied");
  retry.onclick = lesson.onchange = language.onchange = () => load(language.value, lesson.value);
  dialog.querySelector(".close-guide").onclick = () => dialog.close();
  dialog.onclose = () => {
    pending?.abort();
    cleanups.forEach(cleanup => cleanup());
    dialog.remove();
  };
  document.body.append(dialog);
  dialog.showModal();
  void load(initialLanguage, "");
}
