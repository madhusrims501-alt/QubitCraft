import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
from lexer import QubitCraftError
from c_lexer import tokenize_c
from app import app


def toks(src):
    return [(t["value"], t["type"], t["line"], t["col"]) for t in tokenize_c(src)["tokens"]]


def types(src):
    return [(t["value"], t["type"]) for t in tokenize_c(src)["tokens"]]


class TestCLexer(unittest.TestCase):
    def test_basic_program_positions(self):
        got = toks("int main() {\n    int a = 10;\n    return 0;\n}")
        self.assertEqual(got, [
            ("int", "KEYWORD", 1, 1), ("main", "IDENTIFIER", 1, 5), ("(", "SEPARATOR", 1, 9), (")", "SEPARATOR", 1, 10),
            ("{", "SEPARATOR", 1, 12), ("int", "KEYWORD", 2, 5), ("a", "IDENTIFIER", 2, 9), ("=", "OPERATOR", 2, 11),
            ("10", "INTEGER_CONSTANT", 2, 13), (";", "SEPARATOR", 2, 15), ("return", "KEYWORD", 3, 5),
            ("0", "INTEGER_CONSTANT", 3, 12), (";", "SEPARATOR", 3, 13), ("}", "SEPARATOR", 4, 1)])

    def test_loops_and_conditionals(self):
        t = types("for (i = 0; i < n; i++) { if (a == b) x; else y; } while (1) {}")
        for kw in ("for", "if", "else", "while"):
            self.assertIn((kw, "KEYWORD"), t)
        self.assertIn(("++", "OPERATOR"), t)
        self.assertIn(("==", "OPERATOR"), t)

    def test_comments_hide_code(self):
        r = tokenize_c("// int x = 5;\n/* if (a)\n \"s\" */ int y; // end")
        self.assertEqual([(t["value"], t["type"]) for t in r["tokens"] if t["type"] != "COMMENT"],
                         [("int", "KEYWORD"), ("y", "IDENTIFIER"), (";", "SEPARATOR")])
        c = [t for t in r["tokens"] if t["type"] == "COMMENT"]
        self.assertEqual(len(c), 3)
        self.assertEqual((c[1]["line"], c[1]["col"]), (2, 1))
        y = [t for t in r["tokens"] if t["value"] == "int"][0]
        self.assertEqual((y["line"], y["col"]), (3, 9))  # column correct after a multi-line comment

    def test_strings_and_chars(self):
        t = types(r'''char *s = "if (a == b) /* x */ // y"; char c = '\''; char d = 'a'; char *q = "say \"hi\"";''')
        self.assertIn(('"if (a == b) /* x */ // y"', "STRING_LITERAL"), t)
        self.assertIn((r"'\''", "CHARACTER_CONSTANT"), t)
        self.assertIn(("'a'", "CHARACTER_CONSTANT"), t)
        self.assertIn((r'"say \"hi\""', "STRING_LITERAL"), t)
        self.assertNotIn("COMMENT", [x[1] for x in t])
        self.assertNotIn("KEYWORD", [x[1] for x in t if x[0] == "if"])

    def test_operators(self):
        ops = "+ - * / % = == != <= >= < > && || ! ++ -- += -= <<= >>= << >> & | ^ ~ -> ? :".split()
        got = [t["value"] for t in tokenize_c(" ".join(ops))["tokens"]]
        self.assertEqual(got, ops)
        self.assertTrue(all(t["type"] == "OPERATOR" for t in tokenize_c(" ".join(ops))["tokens"]))
        self.assertEqual([v for v, _ in types("a+++b")], ["a", "++", "+", "b"])

    def test_numbers(self):
        self.assertEqual(types("10 0x1F 017 3.14 .5 1e10 2.5e-3 10u 5L 1.5f 0b101"),
                         [(v, "INTEGER_CONSTANT") for v in ("10", "0x1F", "017")] + [("3.14", "FLOAT_CONSTANT"), (".5", "FLOAT_CONSTANT"),
                          ("1e10", "FLOAT_CONSTANT"), ("2.5e-3", "FLOAT_CONSTANT"), ("10u", "INTEGER_CONSTANT"), ("5L", "INTEGER_CONSTANT"),
                          ("1.5f", "FLOAT_CONSTANT"), ("0b101", "INTEGER_CONSTANT")])
        self.assertEqual(types("12abc 089 0x"), [("12abc", "UNKNOWN"), ("089", "UNKNOWN"), ("0x", "UNKNOWN")])

    def test_preprocessor(self):
        t = types('#include <stdio.h>\n#include "my.h"\n#define MAX 100\n  # define X (1+2)')
        self.assertEqual(t[:4], [("#include", "PREPROCESSOR"), ("<stdio.h>", "HEADER_NAME"), ("#include", "PREPROCESSOR"), ('"my.h"', "HEADER_NAME")])
        self.assertEqual(t[4:7], [("#define", "PREPROCESSOR"), ("MAX", "IDENTIFIER"), ("100", "INTEGER_CONSTANT")])
        self.assertEqual(t[7], ("#define", "PREPROCESSOR"))

    def test_separators(self):
        self.assertTrue(all(t == "SEPARATOR" for _, t in types("; , ( ) { } [ ]")))

    def test_invalid_characters(self):
        r = tokenize_c("int a = 5 @ 3;\nint b = $x;")
        bad = [(t["value"], t["line"], t["col"]) for t in r["tokens"] if t["type"] == "UNKNOWN"]
        self.assertEqual(bad, [("@", 1, 11), ("$", 2, 9)])
        self.assertEqual(len(r["errors"]), 2)
        self.assertIn("Invalid character", r["errors"][0]["message"])

    def test_unterminated(self):
        r = tokenize_c('char *s = "abc;\nint x; /* never closed')
        self.assertEqual([e["line"] for e in r["errors"]], [1, 2])
        self.assertIn("int", [t["value"] for t in r["tokens"]])

    def test_empty_input(self):
        for s in ("", "  \n\t "):
            with self.assertRaises(QubitCraftError):
                tokenize_c(s)

    def test_crlf_and_tabs(self):
        self.assertEqual(toks("int\r\n\tx;")[1][2:], (2, 2))

    def test_api(self):
        c = app.test_client()
        r = c.post("/api/tokenize-c", json={"code": "int a;"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["count"], 3)
        self.assertEqual(c.post("/api/tokenize-c", json={"code": "   "}).status_code, 400)
        self.assertEqual(c.post("/api/tokenize-c", json={"code": 5}).status_code, 400)
        self.assertEqual(c.post("/api/compile", json={"code": "qubit q0\nH q0"}).status_code, 200)  # existing route intact

    def test_generated_c_programs(self):
        """Tokenize the real C output of /api/generate: no UNKNOWN tokens, and every token sits at its reported line/column."""
        c = app.test_client()
        for prog in ("qubit q0\nqubit q1\nH q0\nCX q0, q1\nMEASURE q0\nMEASURE q1", "qubit q0\nH q0\nH q0\nX q0"):
            code = c.post("/api/generate", json={"code": prog}).get_json()["outputs"]["c"]["code"]
            r = tokenize_c(code)
            self.assertEqual(r["errors"], [])
            self.assertGreater(r["count"], 200)
            lines = code.split("\n")
            for t in r["tokens"]:
                first = t["value"].split("\n")[0]
                self.assertEqual(lines[t["line"] - 1][t["col"] - 1:t["col"] - 1 + len(first)], first, t)
            kinds = set(r["summary"])
            self.assertTrue({"KEYWORD", "IDENTIFIER", "INTEGER_CONSTANT", "STRING_LITERAL", "OPERATOR", "SEPARATOR", "PREPROCESSOR", "COMMENT"} <= kinds, kinds)


if __name__ == "__main__":
    unittest.main()
