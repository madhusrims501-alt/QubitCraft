// C PROGRAM TOKENIZER (separate from the generated-code panels). Tokens come from POST /api/tokenize-c.
// Reads the C code currently displayed in the C panel of the code generator. Uses API, $ and esc from app.js.
(() => {
  let data = null;
  const NAMES = { c: "c_tokens" };
  const source = () => { const c = document.querySelector('.cg-panel[data-k="c"] code'); return c ? c.textContent : ""; };
  // Long values (e.g. the multi-line header comment) are abbreviated in the table and TXT; the CSV and the hover title keep the full text.
  const MAXV = 60;
  const short = v => { const one = v.replace(/\n/g, " "), n = v.split("\n").length; return one.length > MAXV ? one.slice(0, MAXV - 1) + "…" + (n > 1 ? ` (${n} lines)` : "") : one; };

  function message(text, bad) { const m = $("ctok-msg"); m.textContent = text; m.hidden = !text; m.classList.toggle("bad", !!bad); }
  function reset() {
    data = null; $("ctok-out").hidden = true; $("ctok-search").value = "";
    message("Click Generate Tokens to list every token of the C program above.");
  }

  function renderRows() {
    const q = $("ctok-search").value.trim().toLowerCase();
    const rows = [];
    data.tokens.forEach((t, i) => {
      if (q && !(t.value.toLowerCase().includes(q) || t.type.toLowerCase().includes(q) || String(t.line) === q)) return;
      const bad = t.type === "UNKNOWN";
      rows.push(`<tr class="${bad ? "unk" : ""}"><td>${i + 1}</td><td><code title="${esc(t.value).replace(/"/g, "&quot;")}">${esc(short(t.value))}</code></td>` +
        `<td><span class="tag ${bad ? "bad" : ""}">${t.type}</span></td><td>${t.line}</td><td>${t.col}</td></tr>`);
    });
    $("ctok-body").innerHTML = rows.length ? rows.join("") : '<tr><td colspan="5">No tokens match the search.</td></tr>';
    $("ctok-count").textContent = `Showing ${rows.length} of ${data.count} tokens`;
  }

  function render(d) {
    data = d; message("");
    $("ctok-total").innerHTML = `Total tokens: <b>${d.count}</b>`;
    $("ctok-types").innerHTML = Object.entries(d.summary).map(([t, n]) => `<span class="tag ${t === "UNKNOWN" ? "bad" : ""}">${t}: ${n}</span>`).join(" ");
    const er = $("ctok-errors");
    er.hidden = !d.errors.length;
    er.innerHTML = d.errors.length ? `<b>${d.errors.length} invalid token${d.errors.length > 1 ? "s" : ""}</b><ul>${d.errors.map(e => `<li>Line ${e.line}, column ${e.col}: ${esc(e.message)}</li>`).join("")}</ul>` : "";
    $("ctok-out").hidden = false; renderRows();
  }

  function exportText(fmt) {
    if (fmt === "csv") {
      const q = v => '"' + String(v).replace(/"/g, '""') + '"';
      return ["No.,Token,Token Type,Line,Column"].concat(data.tokens.map((t, i) => [i + 1, q(t.value), t.type, t.line, t.col].join(","))).join("\r\n") + "\r\n";
    }
    const rows = data.tokens.map((t, i) => [String(i + 1), short(t.value), t.type, String(t.line), String(t.col)]);
    const head = ["No.", "Token", "Token Type", "Line", "Column"];
    const w = head.map((h, c) => Math.max(h.length, ...rows.map(r => r[c].length)));
    const fmt1 = r => r.map((v, c) => v.padEnd(w[c])).join("  ").trimEnd();
    return [fmt1(head), w.map(n => "-".repeat(n)).join("  ")].concat(rows.map(fmt1)).join("\n") + "\n";
  }

  async function copyText(text) {
    try { await navigator.clipboard.writeText(text); return true; } catch (e) { /* fall back below (e.g. file:// pages) */ }
    const ta = document.createElement("textarea");
    ta.value = text; ta.style.position = "fixed"; ta.style.opacity = "0"; document.body.appendChild(ta); ta.select();
    let ok = false; try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
    ta.remove(); return ok;
  }
  function download(name, text, type) {
    const url = URL.createObjectURL(new Blob([text], { type }));
    const a = document.createElement("a"); a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  $("ctok-go").onclick = async () => {
    const btn = $("ctok-go"), code = source();
    if (!code.trim()) { data = null; $("ctok-out").hidden = true; message("The C source code is empty. Generate the C code first, then click Generate Tokens.", true); return; }
    btn.disabled = true; btn.textContent = "Tokenizing…";
    try {
      const res = await fetch(API + "/api/tokenize-c", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ code }) });
      const d = await res.json();
      if (!res.ok) { data = null; $("ctok-out").hidden = true; message(d.error.message, true); return; }
      render(d);
    } catch (e) { data = null; $("ctok-out").hidden = true; message("Cannot reach the backend. Is python backend/app.py running?", true); }
    finally { btn.disabled = false; btn.textContent = "Generate Tokens"; }
  };
  $("ctok-clear").onclick = reset;
  $("ctok-search").oninput = () => { if (data) renderRows(); };
  $("ctok-copy").onclick = async () => {
    if (!data) return;
    const ok = await copyText(exportText($("ctok-fmt").value)), b = $("ctok-copy"), t = b.textContent;
    b.textContent = ok ? "Copied!" : "Copy failed"; setTimeout(() => b.textContent = t, 1500);
  };
  $("ctok-dl").onclick = () => {
    if (!data) return;
    const f = $("ctok-fmt").value;
    download(NAMES.c + "." + f, exportText(f), f === "csv" ? "text/csv;charset=utf-8" : "text/plain;charset=utf-8");
  };
  // The tokens describe one specific program: drop them whenever the C code is regenerated.
  new MutationObserver(reset).observe($("cg-panels"), { childList: true });
})();
