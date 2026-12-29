"""Flask API: GET /api/health, POST /api/compile, POST /api/generate. Also serves the frontend at /."""
import os
import qiskit
from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
from lexer import QubitCraftError
from compiler import compile_program
from c_lexer import tokenize_c, MAX_CHARS
from codegen import generate_code, MAX_SHOTS, MAX_SEED

FRONT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "frontend")
app = Flask(__name__, static_folder=None)
CORS(app)


def bad(msg):
    return jsonify({"error": {"phase": "request", "line": None, "message": msg}}), 400


@app.get("/")
def index():
    return send_from_directory(FRONT, "index.html")


@app.get("/<path:f>")
def assets(f):
    return send_from_directory(FRONT, f)


@app.get("/api/health")
def health():
    return jsonify({"status": "ok", "qiskit": qiskit.__version__})


@app.post("/api/compile")
def compile_api():
    d = request.get_json(silent=True)
    if not isinstance(d, dict) or not isinstance(d.get("code"), str):
        return bad("Send JSON with a string field 'code'.")
    topo, n = d.get("topology", "linear"), d.get("num_physical", 5)
    if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= 20:
        return bad("'num_physical' must be an integer from 1 to 20.")
    try:
        return jsonify(compile_program(d["code"], topo, n))
    except QubitCraftError as e:
        return jsonify({"error": e.to_dict()}), 400


@app.post("/api/tokenize-c")
def tokenize_c_api():
    """C source -> tokens (value, type, line, col) plus a list of invalid-token errors. Body: code."""
    d = request.get_json(silent=True)
    if not isinstance(d, dict) or not isinstance(d.get("code"), str):
        return bad("Send JSON with a string field 'code'.")
    if len(d["code"]) > MAX_CHARS:
        return bad(f"C source is too long (limit {MAX_CHARS} characters).")
    try:
        return jsonify(tokenize_c(d["code"]))
    except QubitCraftError as e:
        return jsonify({"error": e.to_dict()}), 400


def _int(d, key, default, lo, hi):
    v = d.get(key, default)
    return v if isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi else None


@app.post("/api/generate")
def generate_api():
    """QubitCraft source -> shared IR -> C, C++, Java and Python code. Body: code, [stage], [topology], [num_physical],
    [shots], [seed]. stage is original (default), optimized or mapped."""
    d = request.get_json(silent=True)
    if not isinstance(d, dict) or not isinstance(d.get("code"), str):
        return bad("Send JSON with a string field 'code'.")
    n, shots, seed = _int(d, "num_physical", 5, 1, 20), _int(d, "shots", 1024, 1, MAX_SHOTS), _int(d, "seed", 42, 0, MAX_SEED)
    if n is None:
        return bad("'num_physical' must be an integer from 1 to 20.")
    if shots is None:
        return bad(f"'shots' must be an integer from 1 to {MAX_SHOTS}.")
    if seed is None:
        return bad(f"'seed' must be an integer from 0 to {MAX_SEED}.")
    try:
        return jsonify(generate_code(d["code"], d.get("stage", "original"), d.get("topology", "linear"), n, shots, seed))
    except QubitCraftError as e:
        return jsonify({"error": e.to_dict()}), 400


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
