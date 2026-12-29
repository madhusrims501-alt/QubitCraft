// Multi-language code generation UI. Everything shown comes from POST /api/generate; nothing is generated in the browser.
// Uses API, $, esc and showError from app.js (loaded first).
(() => {
  const ORDER = ["c", "cpp", "java", "python"];
  const C_KW = "auto break case const continue default do else enum extern for goto if inline register restrict return sizeof static struct switch typedef union volatile while";
  const C_TY = "void char short int long float double signed unsigned size_t uint64_t uint8_t uint32_t bool FILE";
  const LANGS = {
    c: { kw: C_KW, ty: C_TY, pp: true, comment: "//[^\\n]*|/\\*[\\s\\S]*?\\*/" },
    cpp: { kw: C_KW + " class namespace constexpr explicit public private nullptr new delete template typename using this true false", ty: C_TY + " std string vector auto", pp: true, comment: "//[^\\n]*|/\\*[\\s\\S]*?\\*/" },
    java: { kw: "abstract boolean break case catch class continue default else extends final finally for if implements import instanceof new package private protected public return static super switch this throw throws try void while true false null",
            ty: "boolean byte char double float int long short String StringBuilder Math System Arrays Locale Simulator", pp: false, comment: "//[^\\n]*|/\\*[\\s\\S]*?\\*/" },
    python: { kw: "and as assert break class continue def del elif else except finally for from if import in is lambda not or pass raise return try while with yield True False None",
              ty: "int float str bool list dict set tuple print len range sorted enumerate abs QuantumCircuit Statevector BasicSimulator", pp: false, comment: "#[^\\n]*", triple: true }
  };
  const words = w => "\\b(?:" + w.trim().split(/\s+/).join("|") + ")\\b";

  function highlight(code, lang) {
    const L = LANGS[lang];
    const parts = [];
    if (L.triple) parts.push("(?<s3>\"\"\"[\\s\\S]*?\"\"\")");
    parts.push("(?<c>" + L.comment + ")");
    parts.push("(?<s>\"(?:\\\\.|[^\"\\\\\\n])*\"|'(?:\\\\.|[^'\\\\\\n])*')");
    if (L.pp) parts.push("(?<p>^[ \\t]*#[ \\t]*[A-Za-z_]+)");
    parts.push("(?<n>\\b(?:0[xX][0-9a-fA-F]+|\\d+\\.?\\d*(?:[eE][+-]?\\d+)?)[uUlLfF]*\\b)");
    parts.push("(?<k>" + words(L.kw) + ")", "(?<t>" + words(L.ty) + ")", "(?<f>\\b[A-Za-z_]\\w*(?=\\())");
    const re = new RegExp(parts.join("|"), "gm");
    let out = "", last = 0, m;
    while ((m = re.exec(code))) {
      if (m[0] === "") { re.lastIndex++; continue; }
      const g = m.groups, cls = g.s3 !== undefined ? "s" : Object.keys(g).find(k => g[k] !== undefined);
      out += esc(code.slice(last, m.index)) + `<span class="tk-${cls}">${esc(m[0])}</span>`;
      last = m.index + m[0].length;
    }
    return out + esc(code.slice(last));
  }

  async function copyText(text) {
    try { await navigator.clipboard.writeText(text); return true; } catch (e) { /* fall back below (e.g. file:// pages) */ }
    const ta = document.createElement("textarea");
    ta.value = text; ta.style.position = "fixed"; ta.style.opacity = "0"; document.body.appendChild(ta); ta.select();
    let ok = false; try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
    ta.remove(); return ok;
  }

  function download(name, text) {
    const url = URL.createObjectURL(new Blob([text], { type: "text/plain;charset=utf-8" }));
    const a = document.createElement("a"); a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  let current = null, view = "grid", active = "c";

  function setView(v) {
    view = v;
    $("view-grid").classList.toggle("on", v === "grid"); $("view-tabs").classList.toggle("on", v === "tabs");
    $("view-grid").setAttribute("aria-pressed", v === "grid"); $("view-tabs").setAttribute("aria-pressed", v === "tabs");
    $("cg-tabs").hidden = v !== "tabs"; $("cg-panels").classList.toggle("tabbed", v === "tabs");
    selectTab(active);
  }
  function selectTab(k) {
    active = k;
    document.querySelectorAll("#cg-tabs button").forEach(b => b.setAttribute("aria-selected", b.dataset.k === k));
    document.querySelectorAll(".cg-panel").forEach(p => p.classList.toggle("active", p.dataset.k === k));
  }

  function renderCode(d) {
    current = d;
    $("cg-meta").textContent = `stage: ${d.stage} · ${d.ir.num_qubits} qubits · ${d.ir.num_clbits} classical bits · ${d.ir.ops.length} operations`;
    $("cg-tabs").innerHTML = ORDER.map(k => `<button type="button" role="tab" data-k="${k}">${esc(d.outputs[k].language)}</button>`).join("");
    $("cg-panels").innerHTML = ORDER.map(k => {
      const o = d.outputs[k];
      return `<article class="cg-panel" data-k="${k}" aria-label="${esc(o.language)} code">
        <div class="cg-bar"><div><b>${esc(o.language)}</b><span>${esc(o.filename)}</span></div>
          <div class="cg-actions"><button type="button" data-copy="${k}">Copy code</button><button type="button" data-dl="${k}">Download</button></div></div>
        <pre class="cg-code"><code>${highlight(o.code, o.highlight)}</code></pre>
        <div class="cg-run"><p>Build:</p><code>${esc(o.build)}</code><p>Run (Windows; on Linux/macOS use ./ and drop .exe):</p><code>${esc(o.run)}</code>
          ${o.notes.map(n => `<p>${esc(n)}</p>`).join("")}</div></article>`;
    }).join("");
    $("cg-limits").innerHTML = d.limitations.map(n => `<li>${esc(n)}</li>`).join("") + d.ir.notes.map(n => `<li>${esc(n)}</li>`).join("");
    $("cg-ir").textContent = d.ir.text;
    document.querySelectorAll("#cg-tabs button").forEach(b => b.onclick = () => selectTab(b.dataset.k));
    document.querySelectorAll("[data-copy]").forEach(b => b.onclick = async () => {
      const ok = await copyText(current.outputs[b.dataset.copy].code), t = b.textContent;
      b.textContent = ok ? "Copied!" : "Copy failed"; setTimeout(() => b.textContent = t, 1500);
    });
    document.querySelectorAll("[data-dl]").forEach(b => b.onclick = () => {
      const o = current.outputs[b.dataset.dl]; download(o.filename, o.code);
    });
    $("codegen").hidden = false; setView(view);
  }

  $("view-grid").onclick = () => setView("grid");
  $("view-tabs").onclick = () => setView("tabs");

  $("generate").onclick = async () => {
    const btn = $("generate"); btn.disabled = true; btn.textContent = "Generating…"; $("error").hidden = true;
    try {
      const res = await fetch(API + "/api/generate", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code: $("code").value, stage: $("stage").value, topology: $("topology").value,
          num_physical: parseInt($("nphys").value, 10), shots: parseInt($("shots").value, 10), seed: parseInt($("seed").value, 10) })
      });
      const data = await res.json();
      if (!res.ok) { $("codegen").hidden = true; showError(data.error); $("error").scrollIntoView({ block: "nearest" }); return; }
      renderCode(data);
    } catch (e) {
      $("codegen").hidden = true;
      showError({ phase: "network", message: "Cannot reach the backend. Is python backend/app.py running?" });
    } finally { btn.disabled = false; btn.textContent = "Generate All Languages"; }
  };
})();
