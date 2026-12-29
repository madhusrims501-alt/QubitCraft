# QubitCraft: Interactive Quantum Circuit Compiler and Hardware Mapper

A compiler-design mini project. A tiny quantum language goes through lexing, parsing (AST), optimization and
hardware mapping (Qiskit transpiler with an explicit coupling map). Every result in the UI comes from the Flask API.

## Folder structure (create exactly this in VS Code)
```
QubitCraft/
  requirements.txt
  README.md
  backend/  c_lexer.py  lexer.py  parser.py  optimizer.py  mapper.py  compiler.py  app.py
            ir.py  codegen.py  generators/ (__init__, common, c_gen, cpp_gen, java_gen, python_gen)
  frontend/ index.html  style.css  app.js  codegen.js
  tests/    test_qubitcraft.py  test_codegen.py  test_c_lexer.py
```
In VS Code: File > Open Folder, pick or create `QubitCraft`, then use the Explorer "New Folder / New File" buttons to create each file above and paste its contents.

## Modules
| File | Role |
|---|---|
| lexer.py | Tokenizer (KEYWORD, GATE, MEASURE, QUBIT_ID, COMMA) and `QubitCraftError` with line numbers |
| parser.py | Syntax and semantic checks (argument shapes, declare-before-use, duplicate qubits, CX with distinct qubits); builds the AST |
| optimizer.py | Self-inverse cancellation (H, X, Y, Z, CX) using per-qubit stacks, so nested pairs cancel; MEASURE blocks cancellation; logs reasons; verifies with `qiskit.quantum_info.Operator` |
| mapper.py | Builds Qiskit circuits, linear/ring coupling maps, `transpile(..., optimization_level=0)` for routing only, reports layout and SWAPs |
| compiler.py | Pipeline plus statistics |
| app.py | Flask: `GET /api/health`, `POST /api/compile`, `POST /api/generate`, `POST /api/tokenize-c`; also serves the frontend |
| c_lexer.py | C tokenizer (`tokenize_c`): keywords, identifiers, int/float constants, char/string literals, operators, separators, preprocessor directives, comments, UNKNOWN |
| ir.py | Shared intermediate representation (ordered ops on numbered qubits, explicit classical bit per MEASURE) |
| codegen.py | Pipeline: source -> lexer -> parser -> (optimizer) -> (mapper) -> IR -> four generators; limitations text |
| generators/ | `c_gen`, `cpp_gen`, `java_gen`, `python_gen`: each turns the same IR into a real program |

## Windows PowerShell (run from the QubitCraft folder)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1      # if blocked: Set-ExecutionPolicy -Scope Process Bypass
pip install -r requirements.txt
python tests\test_qubitcraft.py   # original unit tests
python tests\test_c_lexer.py      # C tokenizer tests
python tests\test_codegen.py      # code-generator tests (compiles and runs the generated programs)
python backend\app.py             # start backend on http://127.0.0.1:5000
```
In a second PowerShell window: `start http://127.0.0.1:5000` (page served by Flask). Opening `frontend\index.html` directly also works: it calls `http://127.0.0.1:5000` and CORS is enabled.

## Multi-language code generation
Enter QubitCraft code once, choose a stage (original / optimized / hardware-mapped) and click **Generate All Languages**.
C, C++, Java and Python (Qiskit) appear side by side (or as tabs), each with syntax highlighting, **Copy code** and **Download**.
Invalid input shows the normal lexical/syntax error with its line number and no code is generated.

`POST /api/generate` body: `code` (required), `stage` (`original`|`optimized`|`mapped`), `topology`, `num_physical`, `shots` (1..1000000), `seed` (0..4294967295).
Response: `ir`, `outputs.{c,cpp,java,python}` (`code`, `filename`, `build`, `run`, `notes`), `limitations`.

What the generated programs are
- **C, C++, Java**: self-contained dense statevector simulators (no libraries). Qubit 0 is the least-significant bit, MEASURE is a projective
  measurement with state collapse, the k-th MEASURE writes classical bit k. They use the same SplitMix64 generator, so C, C++ and Java print
  *identical* output for the same seed.
- **Python**: a real `qiskit.QuantumCircuit`, run with Qiskit's `BasicSimulator` (or `Statevector` if there is no MEASURE).
- Output format (all four): counts (`<bits> <count>`) over `shots` runs, or the final statevector if the circuit has no MEASURE. Bit strings are most-significant-bit first, like Qiskit.
- Run any program as `program [shots] [seed]`.

Limits (stated, never silently approximated): at most 20 qubits and 63 MEASURE operations (dense simulation, one 64-bit classical register);
Python's sampler uses Qiskit's RNG, so its counts match the others in distribution, not shot by shot; the mapped stage uses physical qubit indices
and may reorder independent gates (counts still equal the source program's).

Optional toolchains for compiling the generated C/C++/Java on Windows (the tests skip any compiler that is missing):
`winget install BrechtSanders.WinLibs.POSIX.UCRT` (gcc/g++) and `winget install EclipseAdoptium.Temurin.21.JDK` (javac/java); reopen PowerShell afterwards.

## Language
```
qubit q0        # declare
H q0   X q0   Y q0   Z q0
CX q0, q1       # control, target
MEASURE q0
```
Keywords are case-insensitive; `#` starts a comment.

## Examples and expected behavior
| Program | Expected |
|---|---|
| Bell state | No gates removed; 2 gates; 0 SWAPs on 5-qubit linear |
| `H q0, H q0, X q0, X q0, Y q0` | 4 gates removed, 1 left; reduction 80% |
| `H X X H` | all four cancel (nested) |
| `H q0, MEASURE q0, H q0` | nothing cancelled (measurement is a barrier) |
| `CX q0, q2` on 3-qubit linear | 1 SWAP inserted; final gate count larger, so reduction is negative |
| `H q1` without declaring q1 | syntax error on line 2 |

## Implemented vs limitations
- Implemented: all modules above, real Qiskit transpilation, fully local (no quantum hardware or account).
- Circuits are drawn with Qiskit's text drawer (monospaced), not matplotlib images; the editor is a plain monospace textarea, not syntax-highlighted.
- One optimization rule family (adjacent self-inverse cancellation). Equivalence is checked on the unitary part for up to 10 qubits; measurements are never reordered or removed.
- Qiskit routing (SABRE) is heuristic: SWAP count is not guaranteed minimal. Layout is trivial (logical i to physical i).
- Gates limited to H, X, Y, Z, CX, MEASURE; no parameters, loops or classical control. Up to 20 physical qubits.

## C Program Tokenization
Choose **Source language -> C Program** in the sidebar. The editor loads a sample C program, the Compile button becomes **Generate Tokens**,
and the quantum-only options (topology, qubits, code generation) are hidden; switch back to QubitCraft to restore them. **Clear** empties the editor.
The result table has the columns Token Value, Token Type, Line Number, Column Number (1-based; a tab counts as one column).

`POST /api/tokenize-c` body: `code` (required, max 200000 chars). Response: `tokens` (`value`, `type`, `line`, `col`), `count`, `summary` (count per type),
`errors` (`line`, `col`, `message` for each UNKNOWN token). Empty input returns HTTP 400 with a normal `{error: {...}}` body.

Token types: KEYWORD, IDENTIFIER, INTEGER_CONSTANT (decimal, hex, octal, binary, with u/l suffixes), FLOAT_CONSTANT (`3.14`, `.5`, `1e10`, `1.5f`),
CHARACTER_CONSTANT, STRING_LITERAL (escapes handled), OPERATOR, SEPARATOR, PREPROCESSOR (`#include`, `#define`, ...), HEADER_NAME (`<stdio.h>`, `"my.h"` after `#include`),
COMMENT (`//` and `/* */`, one token each, multi-line comments keep their start position), UNKNOWN (invalid characters such as `@` `$`, malformed numbers like `12abc`,
unterminated strings, chars or comments).
Limits: no macro expansion, trigraphs or digraphs; it is a lexer only (no parsing or type checking).

## C PROGRAM TOKENIZER section (under the generated C code)
The **Generate All Languages** and **Generate Tokens** buttons are adjacent in the Code generation toolbar. After **Generate All Languages**, a **C PROGRAM TOKENIZER** panel appears below the C/C++/Java/Python panels. **Generate Tokens** tokenizes the C code currently
displayed in the C panel (nothing is hard-coded) through `POST /api/tokenize-c` and shows No., Token, Token Type, Line, Column in a scrollable table with the total
and a per-type count. Also: **Clear Tokens**, a search box (matches value, type or line number), and **Copy table** / **Download** as CSV or TXT (all tokens, not only the
filtered ones). Long values such as multi-line comments are abbreviated in the table and TXT (hover for the full text); the CSV keeps them whole.
The tokens are dropped whenever the code is regenerated. This section is separate from the code panels: the generated program, Copy code, Download, Build and Run are untouched.
Files: `frontend/ctokens.js` (new), `frontend/index.html`, `frontend/style.css`; the backend lexer is `backend/c_lexer.py`. Token type names: KEYWORD, IDENTIFIER, INTEGER_CONSTANT,
FLOAT_CONSTANT, STRING_LITERAL, CHARACTER_CONSTANT, OPERATOR, SEPARATOR, PREPROCESSOR, HEADER_NAME, COMMENT, UNKNOWN.
