// TaoTrace demo: decode pasted Bittensor errors in the browser with the same rules as `taotrace explain`.
"use strict";
(() => {
  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  let DATA = null;

  const num = (tok) => {
    tok = tok.trim().replace(/^['"]|['"]$/g, "");
    return /^0x/i.test(tok) ? parseInt(tok.slice(2, 4) || "0", 16) : parseInt(tok, 10);
  };

  function parse(ref) {
    const s = ref.trim();
    let m = s.match(/index\W+(\d+)\W+error\W+(\[\s*\d+|0x[0-9a-fA-F]+|\d+)/);
    if (m) return [parseInt(m[1], 10), num(m[2].replace(/^\[\s*/, ""))];
    m = s.match(/^(\d+)\s*[:/,]\s*(0x[0-9a-fA-F]+|\d+)$/);
    if (m) return [parseInt(m[1], 10), num(m[2])];
    m = s.match(/^(?:[A-Za-z]+\.)?([A-Z][A-Za-z0-9]+)$/);
    if (m) return m[1];
    return null;
  }

  function lookup(parsed) {
    for (const p of DATA.pallets) {
      for (const [idx, name, docs] of p.errors) {
        if ((Array.isArray(parsed) && parsed[0] === p.index && parsed[1] === idx) || parsed === name) {
          return { pallet: p.name, pIdx: p.index, idx, name, docs };
        }
      }
    }
    return null;
  }

  function render(ref) {
    const out = $("#out");
    if (!ref.trim()) { out.innerHTML = ""; return; }
    const parsed = parse(ref);
    if (parsed === null) {
      out.innerHTML = `<div class="card miss"><h3>Could not read an error</h3><p class="meta">Try <code>7:29</code>, ` +
        `<code>Module { index: 7, error: [29, 0, 0, 0] }</code> or an error name.</p></div>`;
      return;
    }
    const hit = lookup(parsed);
    const hint = hit ? DATA.hints[hit.name] : (typeof parsed === "string" ? DATA.hints[parsed] : null);
    if (!hit && !hint) {
      const what = Array.isArray(parsed) ? `pallet ${parsed[0]}, error ${parsed[1]}` : parsed;
      out.innerHTML = `<div class="card miss"><h3>${esc(what)}</h3><p class="meta">Not in runtime ${esc(DATA.spec_version)}. ` +
        `If the chain upgraded, <code>taotrace decode</code> reads the live error table.</p></div>`;
      return;
    }
    const title = hit ? `${hit.pallet}.${hit.name}` : parsed;
    const meta = hit ? `pallet ${hit.pIdx} · error ${hit.idx} · runtime ${DATA.spec_version}` : "known error";
    const why = hint ? hint[0] : (hit.docs || "The runtime rejected the call with this error.");
    const fix = hint ? hint[1] : "Run `taotrace why --netuid N --hotkey HK`; the neuron state usually explains it.";
    out.innerHTML = `<div class="card"><h3>${esc(title)}</h3><p class="meta">${esc(meta)}</p><dl>` +
      (hit && hit.docs ? `<dt>chain docs</dt><dd>${esc(hit.docs)}</dd>` : "") +
      `<dt>why</dt><dd>${esc(why)}</dd><dt>fix</dt><dd class="fix">${esc(fix)}</dd></dl></div>`;
  }

  function init() {
    $("#spec").textContent = DATA.spec_version;
    $("#ver").textContent = DATA.version;
    $("#f-err").textContent = DATA.pallets.reduce((n, p) => n + p.errors.length, 0);
    $("#f-hint").textContent = Object.keys(DATA.hints).length;
    const fromHash = decodeURIComponent((location.hash.match(/^#q=(.+)$/) || [])[1] || "");
    if (fromHash) { $("#q").value = fromHash; render(fromHash); }
  }

  $("#f").addEventListener("submit", (e) => {
    e.preventDefault();
    const v = $("#q").value;
    render(v);
    try { history.replaceState(null, "", "#q=" + encodeURIComponent(v)); } catch (_) { /* file:// */ }
  });
  $("#chips").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-q]");
    if (!b) return;
    $("#q").value = b.dataset.q;
    $("#f").requestSubmit();
  });
  document.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => {
    document.querySelectorAll(".tabs button").forEach((x) => {
      x.setAttribute("aria-selected", String(x === b));
      document.getElementById(x.dataset.t).hidden = x !== b;
    });
  }));
  $("#copy").addEventListener("click", async () => {
    try { await navigator.clipboard.writeText($("#pip").textContent); $("#copy").textContent = "Copied"; }
    catch (_) { $("#copy").textContent = "Select it"; }
    setTimeout(() => { $("#copy").textContent = "Copy"; }, 1600);
  });

  fetch("data.json").then((r) => r.json()).then((d) => { DATA = d; init(); })
    .catch(() => { $("#out").innerHTML = `<div class="card miss"><h3>Could not load the error table</h3></div>`; });
})();
