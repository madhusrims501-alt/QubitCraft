"""Lexical analyzer for C programs: source text -> list of tokens (value, type, line, col).

Token types: KEYWORD, IDENTIFIER, INTEGER_CONSTANT, FLOAT_CONSTANT, CHARACTER_CONSTANT, STRING_LITERAL, OPERATOR,
SEPARATOR, PREPROCESSOR, HEADER_NAME, COMMENT, UNKNOWN. Lines and columns are 1-based; a tab counts as one column.
Comments and string/char contents are consumed as a single token, so nothing inside them is matched as code.
"""
from lexer import QubitCraftError

MAX_CHARS = 200_000

KEYWORDS = {
    "auto", "break", "case", "char", "const", "continue", "default", "do", "double", "else", "enum", "extern",
    "float", "for", "goto", "if", "inline", "int", "long", "register", "restrict", "return", "short", "signed",
    "sizeof", "static", "struct", "switch", "typedef", "union", "unsigned", "void", "volatile", "while",
    "_Bool", "_Complex", "_Imaginary", "_Alignas", "_Alignof", "_Atomic", "_Generic", "_Noreturn",
    "_Static_assert", "_Thread_local",
}
OPS3 = {"<<=", ">>="}
OPS2 = {"==", "!=", "<=", ">=", "&&", "||", "++", "--", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "<<", ">>", "->", "##"}
OPS1 = set("+-*/%=<>!&|^~?:.")
SEPARATORS = set(";,(){}[]")
INT_SUFFIX = {"u", "l", "ul", "lu", "ll", "ull", "llu"}
FLOAT_SUFFIX = {"f", "l"}
ID_START = lambda c: c.isalpha() and c.isascii() or c == "_"
ID_CHAR = lambda c: c.isalnum() and c.isascii() or c == "_"
DIGIT = lambda c: "0" <= c <= "9"


def _scan_number(s, i, n):
    """Return (end, type) for a numeric constant starting at s[i]; type UNKNOWN if malformed."""
    j, is_float = i, False
    if s[j] == "0" and j + 1 < n and s[j + 1] in "xX":
        j += 2
        k = j
        while j < n and s[j] in "0123456789abcdefABCDEF":
            j += 1
        digits_ok = j > k
    elif s[j] == "0" and j + 1 < n and s[j + 1] in "bB":
        j += 2
        k = j
        while j < n and s[j] in "01":
            j += 1
        digits_ok = j > k
    else:
        digits_ok = True
        while j < n and DIGIT(s[j]):
            j += 1
        if j < n and s[j] == ".":
            is_float = True
            j += 1
            while j < n and DIGIT(s[j]):
                j += 1
        if j < n and s[j] in "eE":
            k = j + 1
            if k < n and s[k] in "+-":
                k += 1
            if k < n and DIGIT(s[k]):
                is_float = True
                while k < n and DIGIT(s[k]):
                    k += 1
                j = k
            # otherwise 'e' is left as a bad suffix below
        if not is_float and s[i] == "0" and j - i > 1 and any(c in "89" for c in s[i:j]):
            digits_ok = False  # invalid octal such as 089
    k = j
    while j < n and ID_CHAR(s[j]):
        j += 1
    suffix = s[k:j].lower()
    ok_suffix = suffix == "" or (suffix in FLOAT_SUFFIX if is_float else suffix in INT_SUFFIX)
    if not (digits_ok and ok_suffix):
        return j, "UNKNOWN"
    return j, "FLOAT_CONSTANT" if is_float else "INTEGER_CONSTANT"


def tokenize_c(src):
    """Tokenize C source. Returns {"tokens": [...], "errors": [...], "summary": {...}}."""
    if not isinstance(src, str) or not src.strip():
        raise QubitCraftError("lexical", "Input is empty. Enter some C code or load the sample program.")
    if len(src) > MAX_CHARS:
        raise QubitCraftError("lexical", f"Input is too long (limit {MAX_CHARS} characters).")
    s = src.replace("\r\n", "\n").replace("\r", "\n")
    n, i, line, ls = len(s), 0, 1, 0  # ls = index where the current line starts
    tokens, errors = [], []
    at_line_start, in_directive = True, None

    def add(value, typ, start, ln, col, msg=None):
        tokens.append({"value": value, "type": typ, "line": ln, "col": col})
        if typ == "UNKNOWN":
            errors.append({"line": ln, "col": col, "message": msg or f"Invalid or unsupported token '{value}'."})

    while i < n:
        c = s[i]
        if c == "\n":
            line, ls, i = line + 1, i + 1, i + 1
            at_line_start, in_directive = True, None
            continue
        if c in " \t\f\v":
            i += 1
            continue
        if c == "\\" and i + 1 < n and s[i + 1] == "\n":  # line continuation
            line, ls, i = line + 1, i + 2, i + 2
            continue
        col, ln = i - ls + 1, line
        # comments
        if s.startswith("//", i):
            j = s.find("\n", i)
            j = n if j < 0 else j
            add(s[i:j].rstrip(), "COMMENT", i, ln, col)
            i = j
            continue
        if s.startswith("/*", i):
            j = s.find("*/", i + 2)
            if j < 0:
                add(s[i:], "UNKNOWN", i, ln, col, "Unterminated /* comment (missing */).")
                text, i = s[i:], n
            else:
                text, i = s[i:j + 2], j + 2
                add(text, "COMMENT", i, ln, col)
            nl = text.count("\n")
            if nl:
                line += nl
                ls = i - (len(text) - text.rfind("\n") - 1)
            continue
        # preprocessor directive
        if c == "#" and at_line_start:
            j = i + 1
            while j < n and s[j] in " \t":
                j += 1
            k = j
            while j < n and ID_CHAR(s[j]):
                j += 1
            name = s[k:j]
            if name:
                add("#" + name, "PREPROCESSOR", i, ln, col)  # text between # and the name is dropped from the value
                in_directive = name
            else:
                add("#", "PREPROCESSOR", i, ln, col)
                in_directive = ""
            at_line_start = False
            i = j
            continue
        at_line_start = False
        # header names after #include
        if c in '<"' and tokens and tokens[-1]["type"] == "PREPROCESSOR" and tokens[-1]["value"] == "#include" and tokens[-1]["line"] == ln:
            close = ">" if c == "<" else '"'
            j = s.find(close, i + 1)
            e = s.find("\n", i)
            e = n if e < 0 else e
            if 0 < j < e:
                add(s[i:j + 1], "HEADER_NAME", i, ln, col)
                i = j + 1
                continue
        # identifiers / keywords (and string/char prefixes)
        if ID_START(c):
            j = i
            while j < n and ID_CHAR(s[j]):
                j += 1
            word = s[i:j]
            if word in ("L", "u", "U", "u8") and j < n and s[j] in "\"'":
                i2 = j  # encoding prefix glued to a literal: lex the literal, keep the prefix in the value
                prefix = word
            else:
                add(word, "KEYWORD" if word in KEYWORDS else "IDENTIFIER", i, ln, col)
                i = j
                continue
        else:
            i2, prefix = i, ""
        c = s[i2]
        # string / char literals
        if c in "\"'":
            j = i2 + 1
            closed = False
            while j < n and s[j] != "\n":
                if s[j] == "\\" and j + 1 < n and s[j + 1] != "\n":
                    j += 2
                    continue
                if s[j] == c:
                    closed = True
                    break
                j += 1
            kind = "STRING_LITERAL" if c == '"' else "CHARACTER_CONSTANT"
            if not closed:
                add(s[i:j], "UNKNOWN", i, ln, col, f"Unterminated {'string' if c == chr(34) else 'character'} literal.")
                i = j
                continue
            body = s[i2 + 1:j]
            if kind == "CHARACTER_CONSTANT" and (body == "" ):
                add(s[i:j + 1], "UNKNOWN", i, ln, col, "Empty character constant.")
            else:
                add(s[i:j + 1], kind, i, ln, col)
            i = j + 1
            continue
        # numbers (also .5)
        if DIGIT(c) or (c == "." and i + 1 < n and DIGIT(s[i + 1])):
            j, typ = _scan_number(s, i, n)
            add(s[i:j], typ, i, ln, col, f"Malformed numeric constant '{s[i:j]}'.")
            i = j
            continue
        # operators / separators
        if s.startswith("...", i):
            add("...", "SEPARATOR", i, ln, col)
            i += 3
        elif s[i:i + 3] in OPS3:
            add(s[i:i + 3], "OPERATOR", i, ln, col)
            i += 3
        elif s[i:i + 2] in OPS2:
            add(s[i:i + 2], "OPERATOR", i, ln, col)
            i += 2
        elif c in OPS1:
            add(c, "OPERATOR", i, ln, col)
            i += 1
        elif c in SEPARATORS:
            add(c, "SEPARATOR", i, ln, col)
            i += 1
        else:
            shown = c if c.isprintable() else repr(c)
            add(c, "UNKNOWN", i, ln, col, f"Invalid character '{shown}'.")
            i += 1
    summary = {}
    for t in tokens:
        summary[t["type"]] = summary.get(t["type"], 0) + 1
    return {"tokens": tokens, "errors": errors, "summary": summary, "count": len(tokens)}
