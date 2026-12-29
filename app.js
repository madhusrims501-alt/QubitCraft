// All results shown come from POST /api/compile; nothing is computed or faked in the browser.
const API = location.protocol === "file:" ? "http://127.0.0.1:5000" : "";
const EX = {
  "Bell state": "qubit q0\nqubit q1\nH q0\nCX q0, q1\nMEASURE q0\nMEASURE q1",
  "Cancellation (H H, X X)": "qubit q0\nH q0\nH q0\nX q0\nX q0\nY q0\nMEASURE q0",
  "Nested cancellation": "qubit q0\nqubit q1\nH q0\nX q0\nX q0\nH q0\nCX q0, q1\nCX q0, q1\nZ q1",
  "Measurement blocks cancel": "qubit q0\nH q0\nMEASURE q0\nH q0\nMEASURE q0",
  "Routing needs SWAP": "qubit q0\nqubit q1\nqubit q2\nH q0\nCX q0, q2\nMEASURE q2",
  "Syntax error demo": "qubit q0\nH q1\nCX q0 q0"
};
const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
const CEX = {
  "Basic program": "#include <stdio.h>\n\nint main() {\n    int a = 10;\n    float b = 3.14;\n    char c = 'x';\n    printf(\"a = %d\\n\", a);\n    return 0;\n}",
  "Loops and conditionals": "int sum(int n) {\n    int total = 0;\n    for (int i = 0; i < n; i++) {\n        if (i % 2 == 0 && i != 4) {\n            total += i;\n        } else {\n            total -= 1;\n        }\n    }\n    while (total >= 100) total /= 2;\n    return total;\n}",
  "Comments": "// single-line comment with int x = 5;\n/* multi-line\n   comment with \"quotes\" and if (x) */\nint x = 1; // trailing comment\n",
  "Strings and characters": "char *s = \"if (a == b) { /* not a comment */ }\";\nchar q = '\\'';\nchar nl = '\\n';\nconst char *t = \"say \\\"hi\\\"\";",
  "Multiple operators": "int r = (a + b) * c / d % e;\nr += 2; r -= 1; r <<= 1;\nint ok = a <= b || c >= d && e != f;\nint p = !x ? y++ : --z;\nint *ptr = &r; s->len = arr[0] & 0xFF;",
  "Invalid characters": "int main() {\n    int a = 5 @ 3;\n    int b = $x;\n    char *s = \"open;\n    return 0;\n}"
};
const LANG_UI = {
  qubit: { ex: EX, first: "Bell state", btn: "Compile", title: "Source code" },
  c: { ex: CEX, first: "Basic program", btn: "Generate Tokens", title: "C source code" }
};
let lang = "qubit";
const QUBIT_REF = $("ref") ? $("ref").textContent : "";
const C_REF = "Generate Tokens lists every token of a\nC program with its type, line and column.\nTypes: KEYWORD, IDENTIFIER,\nINTEGER_CONSTANT, FLOAT_CONSTANT,\nCHARACTER_CONSTANT, STRING_LITERAL, OPERATOR,\nSEPARATOR, PREPROCESSOR, HEADER_NAME,\nCOMMENT, UNKNOWN";
function setLang(l) {
  lang = l; const ui = LANG_UI[l];
  $("example").innerHTML = ""; Object.keys(ui.ex).forEach(k => $("example").add(new Option(k, k)));
  $("code").value = ui.ex[ui.first];
  $("compile").textContent = ui.btn; $("src-title").textContent = ui.title;
  $("qopts").hidden = $("qgen").hidden = l === "c";
  $("ref").textContent = l === "c" ? C_REF : QUBIT_REF;
  $("error").hidden = true; $("codegen").hidden = true;
  $("results").innerHTML = l === "c"
    ? '<p class="empty">Write or pick a C program, then choose Generate Tokens. The token table appears here.</p>'
    : '<p class="empty">Write or pick a program, then choose Compile. Tokens, AST, optimization log, hardware mapping and circuits appear here.</p>';
}
$("lang").onchange = () => setLang($("lang").value);
$("example").onchange = () => $("code").value = LANG_UI[lang].ex[$("example").value];
$("clear").onclick = () => {
  $("code").value = ""; $("error").hidden = true; $("codegen").hidden = true;
  $("results").innerHTML = '<p class="empty">Input cleared. Enter code, then choose ' + LANG_UI[lang].btn + ".</p>"; $("code").focus();
};
Object.keys(EX).forEach(k => $("example").add(new Option(k, k)));
$("code").value = EX["Bell state"];

fetch(API + "/api/health").then(r => r.json()).then(h => {
  $("health").textContent = "Backend online · Qiskit " + h.qiskit; $("health").className = "pill ok";
}).catch(() => { $("health").textContent = "Backend offline: start python backend/app.py"; $("health").className = "pill bad"; });

$("compile").onclick = async () => {
  const btn = $("compile"); btn.disabled = true; btn.textContent = lang === "c" ? "Tokenizing…" : "Compiling…"; $("error").hidden = true;
  try {
    if (lang === "c") {
      const r = await fetch(API + "/api/tokenize-c", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ code: $("code").value })
      });
      const d = await r.json();
      if (!r.ok) { $("results").innerHTML = ""; showError(d.error); return; }
      renderC(d); return;
    }
    const res = await fetch(API + "/api/compile", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code: $("code").value, topology: $("topology").value, num_physical: parseInt($("nphys").value, 10) })
    });
    const data = await res.json();
    if (!res.ok) { showError(data.error); return; }
    render(data);
  } catch (e) { showError({ phase: "network", message: "Cannot reach the backend. Is python backend/app.py running?" }); }
  finally { btn.disabled = false; btn.textContent = LANG_UI[lang].btn; }
};

function showError(e) {
  const el = $("error"); el.hidden = false;
  el.textContent = `${e.phase} error${e.line ? " on line " + e.line : ""}: ${e.message}`;
}

function render(d) {
  const s = d.stats, m = d.mapping, o = d.optimization;
  const stat = (v, l, neg) => `<div class="card stat ${neg ? "neg" : ""}"><b>${v}</b><span>${l}</span></div>`;
  const inv = {}; for (const [l, p] of Object.entries(m.initial)) inv[p] = l;
  const invF = {}; for (const [l, p] of Object.entries(m.final)) invF[p] = l;
  const nodes = Array.from({ length: m.num_physical }, (_, i) =>
    `<div class="node">P${i}<small>start: ${inv[i] ?? "free"}</small><small>end: ${invF[i] ?? "free"}</small></div>`
  ).join('<span class="link">—</span>');
  const verdict = o.verified_equivalent === true ? "Unitary equivalence verified with Qiskit Operator."
    : o.verified_equivalent === false ? "Warning: equivalence check failed." : "Equivalence not checked (more than 10 qubits).";
  $("results").innerHTML = `
  <div class="grid">
    ${stat(s.original_gates, "original gates")}${stat(s.optimized_gates, "after optimization")}${stat(s.final_gates, "final gates (with SWAPs)")}
    ${stat(s.original_depth + " → " + s.final_depth, "depth original → mapped")}${stat(s.swap_count, "SWAPs inserted")}
    ${stat(s.reduction_after_optimization_pct + "%", "reduction from optimizer")}${stat(s.reduction_final_pct + "%", "reduction in final circuit", s.reduction_final_pct < 0)}
  </div>
  <div class="circuits">
    <section><h2>Original circuit</h2><div class="scroll"><pre>${esc(d.circuits.original)}</pre></div></section>
    <section><h2>Optimized circuit</h2><div class="scroll"><pre>${esc(d.circuits.optimized)}</pre></div></section>
    <section><h2>Mapped to ${m.topology} (${m.num_physical} qubits)</h2><div class="scroll"><pre>${esc(d.circuits.mapped)}</pre></div></section>
  </div>
  <section><h2>Hardware mapping</h2><div class="chain">${nodes}</div>
    ${m.topology === "ring" ? '<p class="warn">Ring: P' + (m.num_physical - 1) + " also connects to P0.</p>" : ""}
    <p>Logical → physical (start / end): ${Object.keys(m.initial).map(l => `<span class="tag">${esc(l)}: P${m.initial[l]} / P${m.final[l]}</span>`).join(" ")}</p>
    <p>Unsupported interactions before routing: ${m.unsupported_interactions.length ? m.unsupported_interactions.map(u => `CX on P${u.physical[0]}, P${u.physical[1]}`).join("; ") : "none"}.
    SWAPs: ${m.swaps.length ? m.swaps.map(w => `SWAP(P${w[0]}, P${w[1]})`).join(", ") : "none"}.</p></section>
  <section><h2>Optimization log</h2>${o.log.length ? "<ul>" + o.log.map(l => `<li>${esc(l.reason)}</li>`).join("") + "</ul>" : "<p class='empty'>No gates removed.</p>"}
    <p class="warn">${verdict} ${esc(o.note)}</p></section>
  <section><h2>Tokens (${d.tokens.length})</h2><div class="scroll"><table><tr><th>Line</th><th>Value</th><th>Type</th></tr>
    ${d.tokens.map(t => `<tr><td>${t.line}</td><td>${esc(t.value)}</td><td><span class="tag">${t.type}</span></td></tr>`).join("")}</table></div></section>
  <section><h2>Abstract syntax tree</h2><div class="scroll"><pre>${esc(JSON.stringify(d.ast, null, 2))}</pre></div></section>`;
}

// C tokenization: everything shown comes from POST /api/tokenize-c.
function renderC(d) {
  const sum = Object.entries(d.summary).map(([t, n]) => `<span class="tag ${t === "UNKNOWN" ? "bad" : ""}">${t}: ${n}</span>`).join(" ");
  const errs = d.errors.length
    ? `<div class="error"><b>${d.errors.length} invalid token${d.errors.length > 1 ? "s" : ""} found</b><ul>${d.errors.map(e => `<li>Line ${e.line}, column ${e.col}: ${esc(e.message)}</li>`).join("")}</ul></div>` : "";
  $("results").innerHTML = `${errs}
  <section><h2>Tokens (${d.count})</h2><p class="tags">${sum}</p>
    <div class="scroll"><table class="tok"><thead><tr><th>Token Value</th><th>Token Type</th><th>Line Number</th><th>Column Number</th></tr></thead><tbody>
    ${d.tokens.map(t => `<tr class="${t.type === "UNKNOWN" ? "unk" : ""}"><td><code>${esc(t.value).replace(/\n/g, "↵\n")}</code></td><td><span class="tag ${t.type === "UNKNOWN" ? "bad" : ""}">${t.type}</span></td><td>${t.line}</td><td>${t.col}</td></tr>`).join("")}
    </tbody></table></div></section>`;
}
