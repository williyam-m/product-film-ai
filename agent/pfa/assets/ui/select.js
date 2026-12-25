// A single native form control owns the value, label, validation and change events.
// Its option list is rendered in the top layer, including inside scrolling dialogs.
let serial = 0;

/** @param {HTMLSelectElement} select */
export function bindSelect(select) {
  const lifetime = new AbortController();
  const id = "choices-" + ++serial;
  let list, popup, items, current, typeAhead = "", lastKey = 0;
  const on = (event, fn, options) => select.addEventListener(event, fn, { signal: lifetime.signal, ...options });

  function close() {
    if (!list) return;
    popup.abort();
    list.remove();
    list = null;
    typeAhead = "";
    select.setAttribute("aria-expanded", "false");
    select.removeAttribute("aria-controls");
    select.removeAttribute("aria-activedescendant");
  }

  function place() {
    const r = select.getBoundingClientRect();
    const gap = 7, inset = 10;
    const w = document.documentElement.clientWidth;
    const h = window.visualViewport?.height ?? window.innerHeight;
    const top = window.visualViewport?.offsetTop ?? 0;
    const below = h + top - r.bottom - gap - inset;
    const above = r.top - gap - top - inset;
    if (h && r.height && (r.bottom <= top || r.top >= h + top)) { close(); return; }
    const up = below < Math.min(list.scrollHeight + 2, 294) && above > below;
    const width = Math.min(w - 2 * inset, Math.max(204, r.width));
    Object.assign(list.style, {
      width: width + "px",
      maxHeight: Math.max(44, Math.min(294, up ? above : below)) + "px",
      left: Math.max(inset, Math.min(w - width - inset, r.left)) + "px",
      top: (up ? r.top - gap : r.bottom + gap) + "px",
      transform: up ? "translateY(-100%)" : "none",
      transformOrigin: up ? "bottom" : "top",
    });
  }

  function highlight(index, scroll = true) {
    if (!items[index] || items[index].disabled) return;
    if (items[current]) delete items[current].node.dataset.active;
    current = index;
    const { node } = items[index];
    node.dataset.active = "";
    select.setAttribute("aria-activedescendant", node.id);
    if (!scroll) return;
    if (node.offsetTop < list.scrollTop) list.scrollTop = node.offsetTop - 6;
    if (node.offsetTop + node.offsetHeight > list.scrollTop + list.clientHeight)
      list.scrollTop = node.offsetTop + node.offsetHeight - list.clientHeight + 6;
  }

  function choose(index) {
    const item = items[index];
    if (!item || item.disabled || select.matches(":disabled")) return;
    close();
    select.focus({ preventScroll: true });
    if (item.index === select.selectedIndex) return;
    select.selectedIndex = item.index;
    select.dispatchEvent(new Event("input", { bubbles: true }));
    select.dispatchEvent(new Event("change", { bubbles: true }));
  }

  function open() {
    if (list || !select.options.length || select.matches(":disabled")) return;
    select.focus({ preventScroll: true });
    popup = new AbortController();
    const { signal } = popup;
    list = document.createElement("div");
    list.id = id;
    list.className = "choice-list";
    list.setAttribute("role", "listbox");
    list.setAttribute("aria-label", select.getAttribute("aria-label") || select.labels?.[0]?.firstChild?.textContent?.trim() || "Choices");
    if (list.showPopover) list.popover = "manual";
    items = Array.from(select.options, option => {
      const { index, disabled, selected, label } = option;
      const node = document.createElement("div");
      node.id = id + "-" + index;
      node.setAttribute("role", "option");
      node.setAttribute("aria-selected", String(selected));
      if (disabled) node.setAttribute("aria-disabled", "true");
      node.textContent = label;
      node.dir = "auto";
      if (option.lang) node.lang = option.lang;
      node.onpointermove = event => { if (event.pointerType === "mouse") highlight(index, false); };
      node.onclick = () => choose(index);
      list.append(node);
      return { node, index, disabled, label };
    });
    list.onmousedown = e => e.preventDefault();
    (select.closest("dialog, .menu-panel, :fullscreen") || document.body).append(list);
    list.showPopover?.();
    select.setAttribute("aria-expanded", "true");
    select.setAttribute("aria-controls", id);
    place();
    if (!list) return;
    current = -1;
    highlight(select.selectedIndex);
    if (current < 0) highlight(items.findIndex(item => !item.disabled));
    const outside = e => {
      if (e.target !== select && !list.contains(e.target)) close();
    };
    document.addEventListener("pointerdown", outside, { capture: true, signal });
    document.addEventListener("focusin", outside, { signal });
    document.addEventListener("scroll", e => { if (e.target !== list) place(); }, { capture: true, signal });
    window.addEventListener("resize", place, { signal });
    window.visualViewport?.addEventListener("resize", place, { signal });
    const observer = new MutationObserver(close);
    observer.observe(select, { childList: true, subtree: true, attributes: true, attributeFilter: ["disabled"] });
    signal.addEventListener("abort", () => observer.disconnect());
  }

  select.setAttribute("aria-expanded", "false");
  on("mousedown", e => { if (e.button === 0) e.preventDefault(); });
  on("click", e => {
    e.preventDefault();
    if (list) close(); else open();
  });
  on("change", close);
  on("blur", close);
  on("keydown", e => {
    if (e.ctrlKey || e.metaKey) return;
    if (e.key === "Tab") { close(); return; }
    if (e.key === "Escape") {
      if (list) { e.preventDefault(); e.stopPropagation(); close(); }
      return;
    }
    if ([" ", "Enter", "F4"].includes(e.key)) {
      e.preventDefault();
      if (!list) open();
      else if (current >= 0) choose(current);
      else close();
      return;
    }
    const directions = { ArrowUp: -1, ArrowDown: 1, Home: -Infinity, End: Infinity, PageUp: -6, PageDown: 6 };
    if (!Object.hasOwn(directions, e.key) && e.key.length !== 1) return;
    e.preventDefault();
    open();
    if (!list) return;
    const enabled = items.filter(item => !item.disabled);
    if (!enabled.length) return;
    const index = enabled.findIndex(item => item.index === current);
    if (e.key in directions) {
      highlight(enabled[Math.max(0, Math.min(enabled.length - 1, index + directions[e.key]))].index);
    } else {
      const now = performance.now();
      typeAhead = (now - lastKey < 700 ? typeAhead : "") + e.key.toLocaleLowerCase();
      lastKey = now;
      const match = enabled.find(item => item.label.toLocaleLowerCase().startsWith(typeAhead));
      if (match) highlight(match.index);
    }
  });
  return () => { close(); lifetime.abort(); };
}
