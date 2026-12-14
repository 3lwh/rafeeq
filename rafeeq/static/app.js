// Live intake preview: parse as you type (debounced) and show what Rafeeq understood.
(function () {
  const box = document.getElementById("text");
  const out = document.getElementById("preview-body");
  if (!box || !out) return;

  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const fmtDate = (iso) => iso ? new Date(iso + "T00:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "—";

  function render(p) {
    const dates = p.start_date ? (p.end_date && p.end_date !== p.start_date ? `${fmtDate(p.start_date)} → ${fmtDate(p.end_date)}` : fmtDate(p.start_date)) : "—";
    out.innerHTML = `
      <dl class="kv">
        <dt>Category</dt><dd><span class="chip cat-${p.category}">${esc(p.category_label)}</span></dd>
        <dt>Routed to</dt><dd>${esc(p.team)}</dd>
        <dt>Priority</dt><dd><span class="chip pri-${p.priority}">${esc(p.priority)}</span></dd>
        <dt>SLA</dt><dd>${p.sla_hours} hours</dd>
        <dt>Dates</dt><dd>${dates}${p.days ? ` <span style="color:var(--muted);font-weight:500">(${p.days} day${p.days > 1 ? "s" : ""})</span>` : ""}</dd>
        <dt>Amount</dt><dd>${p.amount ? "SAR " + Number(p.amount).toLocaleString() : "—"}</dd>
        <dt>Title</dt><dd>${esc(p.title)}</dd>
        <dt>Confidence</dt><dd>${Math.round(p.confidence * 100)}% <span style="color:var(--muted);font-weight:500">· ${p.source === "claude" ? "Claude" : "rules"}</span>
          <div class="conf"><span style="width:${Math.round(p.confidence * 100)}%"></span></div></dd>
      </dl>
      ${p.signals.length ? `<div class="signals">${p.signals.map((s) => `<span>${esc(s)}</span>`).join("")}</div>` : ""}`;
  }

  let timer;
  async function update() {
    const text = box.value.trim();
    if (text.length < 4) {
      out.innerHTML = '<div class="empty">Start typing — Rafeeq will classify, route and prioritise your request live.</div>';
      return;
    }
    const res = await fetch("/api/parse", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ text }) });
    if (res.ok) render(await res.json());
  }
  box.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(update, 250); });
  document.querySelectorAll("[data-example]").forEach((b) =>
    b.addEventListener("click", () => { box.value = b.dataset.example; box.focus(); update(); }));
  update();
})();
