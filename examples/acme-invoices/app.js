// Acme Invoices: a tiny demo app for product-film-ai's examples and end-to-end tests.
(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const money = (n) => "$" + n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const state = { invoices: [], customers: [], me: null, flash: null };

  async function api(path, opts = {}) {
    const res = await fetch(path, { headers: { "content-type": "application/json" }, ...opts });
    if (!res.ok) throw new Error(await res.text());
    return res.json();
  }

  function track(event) {
    // Hosted analytics: product-film-ai's outbound guard blocks this while recording.
    fetch("https://analytics.acme-cloud.example/collect", { method: "POST", body: JSON.stringify({ event }), mode: "no-cors" }).catch(() => {});
  }

  async function boot() {
    const me = await api("/api/me");
    if (!me.signedIn) return showSignin();
    state.me = me;
    $("#me-name").textContent = me.name;
    $("#me-avatar").textContent = me.name[0];
    const data = await api("/api/data");
    Object.assign(state, data);
    $("#signin").hidden = true;
    $("#app").hidden = false;
    route();
  }

  function showSignin() {
    $("#signin").hidden = false;
    $("#app").hidden = true;
    $("#signin-form").onsubmit = async (e) => {
      e.preventDefault();
      const f = new FormData(e.target);
      try {
        await api("/api/login", { method: "POST", body: JSON.stringify({ email: f.get("email"), password: f.get("password") }) });
        boot();
      } catch {
        $("#signin-error").hidden = false;
      }
    };
  }

  function nav(hash) {
    document.querySelectorAll("nav a").forEach((a) => a.classList.toggle("active", hash.startsWith(a.getAttribute("href"))));
  }

  function route() {
    const h = location.hash || "#/invoices";
    nav(h);
    if (h === "#/invoices/new") return newInvoice();
    if (h.startsWith("#/invoices/")) return showInvoice(h.split("/")[2]);
    if (h === "#/customers") return customers();
    if (h === "#/settings") return settingsView();
    return invoices();
  }

  function invoices() {
    const flash = state.flash;
    state.flash = null;
    const rows = state.invoices
      .map((i) => `<tr><td><a href="#/invoices/${i.id}">${i.number}</a></td><td>${i.customer}</td><td>${money(i.total)}</td><td><span class="pill ${i.status}">${i.status}</span></td></tr>`)
      .join("");
    $("#view").innerHTML = `
      ${flash ? `<div class="banner" role="status">${flash}</div>` : ""}
      <div class="top"><h1>Invoices</h1><button class="primary" id="new-invoice">New invoice</button></div>
      <table><thead><tr><th>Number</th><th>Customer</th><th>Total</th><th>Status</th></tr></thead><tbody>${rows || `<tr><td colspan=4 class=empty>No invoices yet.</td></tr>`}</tbody></table>`;
    $("#new-invoice").onclick = () => (location.hash = "#/invoices/new");
  }

  function newInvoice() {
    const opts = state.customers.map((c) => `<option>${c.name}</option>`).join("");
    $("#view").innerHTML = `
      <div class="top"><h1>New invoice</h1></div>
      <div class="card">
        <div class="grid2">
          <label>Customer <select id="customer" aria-label="Customer"><option value="">Choose a customer</option>${opts}</select></label>
          <label>Due date <input id="due" type="date" value="2027-01-15" aria-label="Due date"></label>
        </div>
        <table class="items"><thead><tr><th>Item</th><th style="width:120px">Qty</th><th style="width:160px">Price</th><th style="width:140px">Amount</th></tr></thead>
          <tbody id="lines"></tbody></table>
        <button class="link" id="add-line">+ Add line item</button>
        <div class="total">Total <b id="total">${money(0)}</b></div>
        <div class="actions"><button id="save-draft">Save draft</button><button class="primary" id="send">Send invoice</button></div>
      </div>`;
    const lines = [];
    const render = () => {
      $("#lines").innerHTML = lines
        .map((l, i) => `<tr><td><input aria-label="Item ${i + 1}" placeholder="Description" value="${l.desc}" data-i="${i}" data-k="desc"></td>
          <td><input aria-label="Quantity ${i + 1}" type="number" min="1" value="${l.qty}" data-i="${i}" data-k="qty"></td>
          <td><input aria-label="Price ${i + 1}" type="number" min="0" step="0.01" value="${l.price || ""}" placeholder="0.00" data-i="${i}" data-k="price"></td>
          <td class="amt">${money(l.qty * (l.price || 0))}</td></tr>`)
        .join("");
      $("#lines").querySelectorAll("input").forEach((inp) =>
        inp.addEventListener("input", () => {
          const l = lines[+inp.dataset.i];
          l[inp.dataset.k] = inp.dataset.k === "desc" ? inp.value : parseFloat(inp.value) || 0;
          inp.closest("tr").querySelector(".amt").textContent = money(l.qty * (l.price || 0));
          $("#total").textContent = money(lines.reduce((s, x) => s + x.qty * (x.price || 0), 0));
        })
      );
    };
    $("#add-line").onclick = () => { lines.push({ desc: "", qty: 1, price: 0 }); render(); $(`#lines tr:last-child input`).focus(); };
    lines.push({ desc: "", qty: 1, price: 0 });
    render();
    const submit = async (status) => {
      const customer = $("#customer").value;
      if (!customer) return alert("Choose a customer first.");
      const inv = await api("/api/invoices", { method: "POST", body: JSON.stringify({ customer, due: $("#due").value, lines, status }) });
      state.invoices.unshift(inv);
      track(status === "sent" ? "invoice_sent" : "invoice_saved");
      state.flash = status === "sent"
        ? `Sent ${inv.number} to ${customer}. They get a payment link: <code>${inv.payLink}</code>`
        : `Saved ${inv.number} as a draft.`;
      location.hash = "#/invoices";
    };
    $("#send").onclick = () => submit("sent");
    $("#save-draft").onclick = () => submit("draft");
  }

  function showInvoice(id) {
    const i = state.invoices.find((x) => String(x.id) === id);
    if (!i) return invoices();
    $("#view").innerHTML = `<div class="top"><h1>${i.number}</h1><span class="pill ${i.status}">${i.status}</span></div>
      <div class="card"><p><b>${i.customer}</b> · due ${i.due}</p><p class="total">Total <b>${money(i.total)}</b></p></div>`;
  }

  function customers() {
    const rows = state.customers.map((c) => `<tr><td>${c.name}</td><td>${c.email}</td></tr>`).join("");
    $("#view").innerHTML = `<div class="top"><h1>Customers</h1></div><table><thead><tr><th>Name</th><th>Email</th></tr></thead><tbody>${rows}</tbody></table>`;
  }

  function settingsView() {
    $("#view").innerHTML = `<div class="top"><h1>Settings</h1></div><div class="card"><p>Signed in as <b>${state.me.name}</b> (${state.me.email}).</p></div>`;
  }

  window.addEventListener("hashchange", route);
  boot();
})();
