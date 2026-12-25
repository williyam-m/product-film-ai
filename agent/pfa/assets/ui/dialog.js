// Plain DOM so exported courses use the same decision and copy dialogs as the workspace.
function ask(title, message, action, value) {
  return new Promise(resolve => {
    const dialog = document.createElement("dialog");
    dialog.className = "decision";
    dialog.setAttribute("aria-label", title);
    const heading = document.createElement("h2");
    heading.textContent = title;
    const body = document.createElement("p");
    body.id = "decision-text";
    body.textContent = message;
    dialog.setAttribute("aria-describedby", body.id);
    dialog.append(heading, body);
    const actions = document.createElement("div");
    const copy = value !== undefined;
    function finish(result) {
      dialog.close();
      dialog.remove();
      resolve(result);
    }
    const button = (text, result) => {
      const el = document.createElement("button");
      el.type = "button";
      el.textContent = text;
      el.onclick = () => finish(result);
      actions.append(el);
    };
    if (copy) {
      const field = document.createElement("textarea");
      field.value = value;
      field.readOnly = true;
      field.setAttribute("aria-label", title);
      field.onfocus = () => field.select();
      dialog.append(field);
    } else button("Cancel", false);
    button(action, true);
    dialog.append(actions);
    dialog.oncancel = event => { event.preventDefault(); finish(false); };
    dialog.onclick = event => {
      if (event.target !== dialog) return;
      const r = dialog.getBoundingClientRect();
      if (event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom) finish(false);
    };
    document.body.append(dialog);
    dialog.showModal();
  });
}

/** @returns {Promise<boolean>} */
export function confirmAction(message, action) {
  return ask(action + "?", message, action);
}

export function showCopy(title, text) {
  return ask(title, "Select and copy the text below.", "Done", text);
}
