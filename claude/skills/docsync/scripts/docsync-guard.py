#!/usr/bin/env python3
"""docsync guard: prove that a documentation pass changed ONLY comments and module docs.

Usage:
  docsync-guard.py snapshot <repo> <snapdir> [file ...]
      Save the pre-edit state: every dirty file (modified or untracked) plus the files
      given. Run this BEFORE docsync edits anything.
  docsync-guard.py check <repo> <snapdir> [--allow-unverified] [--allow-root-doc]
                         [--ticket-re REGEX]
      Compare the current tree against the snapshot (files not in the snapshot are
      compared against HEAD). Exit 0 = only comments / module docs changed.
      Exit 1 = code changed, or a file could not be verified. Prints what and where.
  docsync-guard.py selftest
      Run built-in fixtures for every supported language.

What counts as "comment only":
  Code files: the file with comments (and Python docstrings) removed is identical to the
  baseline with comments removed, line by line, after collapsing whitespace. So adding,
  editing or removing comments passes; reformatting or touching code fails.
  Docs: a CLAUDE.md or AGENTS.md file below the repo root may change freely. The repo-root
  one is an index of topics: only its "## Topics" section may change (list items, each
  with a markdown link whose relative target exists). Everything else in the root doc must
  stay byte-for-byte equal (ignoring blank lines) unless --allow-root-doc is given.
  Anything else (other file types, new or deleted source files) fails.

Supported for code: Java, JavaScript (js/jsx/mjs/cjs), TypeScript (ts/tsx/mts/cts), Go,
Python (exact, via ast), Ruby (exact, via Ripper when `ruby` exists; heuristic otherwise).
Java/JS/TS/Go use a careful but heuristic scanner (strings, templates, regex literals);
.jsx/.tsx text nodes can fool it. Other languages are reported UNVERIFIED and fail unless
--allow-unverified.

Warnings (do not fail): ticket-like references (e.g. ABC-123) on added lines, a
"Change Log" heading in a doc, a doc over 220 lines, a root doc over 60 lines.
"""
import ast
import difflib
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile

LANG_BY_EXT = {
    ".java": "java", ".js": "js", ".jsx": "js", ".mjs": "js", ".cjs": "js",
    ".ts": "ts", ".tsx": "ts", ".mts": "ts", ".cts": "ts", ".go": "go",
    ".py": "py", ".rb": "rb", ".rake": "rb",
}
DOC_NAMES = {"CLAUDE.md", "AGENTS.md"}
DEFAULT_TICKET_RE = r"\b[A-Z][A-Z0-9]{1,9}-\d+\b"
TICKET_IGNORE = re.compile(r"\b(UTF|SHA|ISO|HTTP|TLS|RFC|MD|AES|RSA|X|CVE)-\d+\b")
DOC_MAX_LINES = 220
ROOT_MAX_LINES = 60
TOPICS_RE = re.compile(r"^##\s+Topics\b", re.I)
LINK_RE = re.compile(r"\]\(([^)\s]+)\)")

RUBY_LEX = r"""
require 'ripper'; require 'json'
src = File.read(ARGV[0])
toks = Ripper.lex(src).reject { |(pos, type, tok, _)|
  [:on_comment, :on_embdoc_beg, :on_embdoc, :on_embdoc_end, :on_sp, :on_nl, :on_ignored_nl, :on_ignored_sp].include?(type)
}
lines = Hash.new { |h, k| h[k] = [] }
toks.each { |(pos, type, tok, _)| lines[pos[0]] << tok }
puts JSON.generate(lines.keys.sort.map { |k| lines[k].join(' ') })
"""


# ------------------------------------------------------------------ scanners
def _norm_lines(text):
    out = []
    for ln in text.split("\n"):
        ln = " ".join(ln.split())
        if ln:
            out.append(ln)
    return out


_WORD = re.compile(r"[A-Za-z0-9_$]")
_REGEX_AFTER_WORD = {"return", "typeof", "case", "delete", "void", "throw", "in", "of",
                     "new", "else", "do", "yield", "await"}
_REGEX_AFTER_CHAR = set("(,=:[!&|?{;+-*%<>~^")


def _scan(text, i, lang, in_tpl_expr=False):
    """Return (code_without_comments, next_index). Handles strings, templates, regex."""
    out, n, depth = [], len(text), 0
    prev, word, last_word = "", "", ""
    while i < n:
        c = text[i]
        nx = text[i + 1] if i + 1 < n else ""
        if c == "/" and nx == "/":
            j = text.find("\n", i)
            i = n if j == -1 else j
            continue
        if c == "/" and nx == "*":
            j = text.find("*/", i + 2)
            i = n if j == -1 else j + 2
            out.append(" ")
            continue
        if lang == "java" and text.startswith('"""', i):
            j = i + 3
            while j < n and not (text.startswith('"""', j) and text[j - 1] != "\\"):
                j += 1
            out.append(text[i:j + 3]); i = j + 3; prev = '"'; word = ""
            continue
        if c in "\"'":
            j = i + 1
            while j < n:
                if text[j] == "\\":
                    j += 2; continue
                if text[j] == c or text[j] == "\n":
                    break
                j += 1
            out.append(text[i:j + 1]); i = j + 1; prev = c; word = ""
            continue
        if c == "`":
            if lang == "go":
                j = text.find("`", i + 1)
                j = n - 1 if j == -1 else j
                out.append(text[i:j + 1]); i = j + 1; prev = "`"; word = ""
                continue
            buf, j = ["`"], i + 1
            while j < n:
                if text[j] == "\\":
                    buf.append(text[j:j + 2]); j += 2; continue
                if text[j] == "`":
                    buf.append("`"); j += 1; break
                if text[j] == "$" and text[j + 1:j + 2] == "{":
                    inner, j2 = _scan(text, j + 2, lang, True)
                    buf.append("${" + inner + "}"); j = j2; continue
                buf.append(text[j]); j += 1
            out.append("".join(buf)); i = j; prev = "`"; word = ""
            continue
        if c == "/" and lang in ("js", "ts") and (
                prev == "" or prev in _REGEX_AFTER_CHAR or last_word in _REGEX_AFTER_WORD):
            j, in_cls = i + 1, False
            while j < n and text[j] != "\n":
                if text[j] == "\\":
                    j += 2; continue
                if text[j] == "[":
                    in_cls = True
                elif text[j] == "]":
                    in_cls = False
                elif text[j] == "/" and not in_cls:
                    break
                j += 1
            j += 1
            while j < n and text[j].isalpha():
                j += 1
            out.append(text[i:j]); i = j; prev = "/"; word = ""; last_word = ""
            continue
        if in_tpl_expr:
            if c == "{":
                depth += 1
            elif c == "}":
                if depth == 0:
                    return "".join(out), i + 1
                depth -= 1
        if _WORD.match(c):
            word += c
        else:
            if word:
                last_word = word; word = ""
            if not c.isspace():
                last_word = ""
        if not c.isspace():
            prev = c
        out.append(c)
        i += 1
    return "".join(out), i


def strip_clike(text, lang):
    code, _ = _scan(text, 0, lang)
    return _norm_lines(code)


def strip_python(text):
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            b = node.body
            if b and isinstance(b[0], ast.Expr) and isinstance(getattr(b[0], "value", None), ast.Constant) \
                    and isinstance(b[0].value.value, str):
                node.body = b[1:] or [ast.Pass()]
    return _norm_lines(ast.unparse(tree))


def strip_ruby(text):
    with tempfile.NamedTemporaryFile("w", suffix=".rb", delete=False) as f:
        f.write(text)
        path = f.name
    try:
        p = subprocess.run(["ruby", "-e", RUBY_LEX, path], capture_output=True, text=True, timeout=30)
    finally:
        os.unlink(path)
    if p.returncode != 0:
        raise RuntimeError("ruby lexer failed: " + p.stderr.strip()[:200])
    return json.loads(p.stdout)


def strip_ruby_heuristic(text):
    out, lines, in_embdoc = [], text.split("\n"), False
    for ln in lines:
        if ln.startswith("=begin"):
            in_embdoc = True; continue
        if in_embdoc:
            if ln.startswith("=end"):
                in_embdoc = False
            continue
        s, res, q = ln, [], None
        for ch in s:
            if q:
                res.append(ch)
                if ch == q:
                    q = None
                continue
            if ch in "\"'":
                q = ch
            elif ch == "#":
                break
            res.append(ch)
        out.append("".join(res))
    return _norm_lines("\n".join(out))


def stripped(text, lang):
    if lang == "py":
        return strip_python(text)
    if lang == "rb":
        try:
            return strip_ruby(text)
        except (OSError, RuntimeError, subprocess.SubprocessError):
            return strip_ruby_heuristic(text)
    return strip_clike(text, lang)


# ------------------------------------------------------------------ root index
def _split_topics(text):
    lines = text.split("\n")
    start, end = None, len(lines)
    for i, l in enumerate(lines):
        if start is None:
            if TOPICS_RE.match(l):
                start = i
        elif re.match(r"^#{1,2}\s", l):
            end = i
            break
    if start is None:
        return lines, []
    return lines[:start] + lines[end:], lines[start + 1:end]


def check_root_doc(old, new, doc_dir):
    """Problems with a repo-root doc edit: only the Topics index may change."""
    problems = []
    keep = lambda ls: [l.rstrip() for l in ls if l.strip()]  # noqa: E731
    o_out, _ = _split_topics(old or "")
    n_out, n_in = _split_topics(new or "")
    if keep(o_out) != keep(n_out):
        prev = "; ".join(diff_preview(keep(o_out), keep(n_out), 3))
        problems.append("text outside the '## Topics' index changed: " + prev[:200])
    for l in n_in:
        t = l.strip()
        if not t:
            continue
        if not t.startswith(("-", "*")):
            problems.append("index line is not a list item: " + t[:80])
            continue
        links = LINK_RE.findall(t)
        if not links:
            problems.append("index entry has no link: " + t[:80])
        for target in links:
            if re.match(r"^[a-z][a-z0-9+.-]*:", target, re.I) or target.startswith("#"):
                continue
            rel = target.split("#")[0]
            if rel and not os.path.exists(os.path.join(doc_dir, rel)):
                problems.append("index link target does not exist: " + target)
    return problems


# ------------------------------------------------------------------ git helpers
def git(repo, *args, check=True):
    p = subprocess.run(["git", "-C", repo] + list(args), capture_output=True)
    if check and p.returncode != 0:
        raise RuntimeError("git %s failed: %s" % (" ".join(args), p.stderr.decode(errors="replace").strip()))
    return p.stdout


def dirty_files(repo):
    raw = git(repo, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    out, parts, k = [], raw.split(b"\0"), 0
    while k < len(parts):
        e = parts[k]; k += 1
        if not e:
            continue
        status, path = e[:2].decode(), e[3:].decode()
        if status[0] in "RC":
            k += 1  # skip the "from" path
        out.append(path)
    return sorted(set(out))


def head_content(repo, path):
    p = subprocess.run(["git", "-C", repo, "show", "HEAD:" + path], capture_output=True)
    return p.stdout.decode("utf-8", "replace") if p.returncode == 0 else None


def read_text(path):
    try:
        with open(path, "rb") as f:
            return f.read().decode("utf-8", "replace")
    except (FileNotFoundError, IsADirectoryError):
        return None


# ------------------------------------------------------------------ commands
def cmd_snapshot(repo, snap, extra):
    repo = os.path.abspath(repo)
    git(repo, "rev-parse", "--git-dir")
    if os.path.exists(snap):
        sys.exit("snapshot dir exists, refusing to reuse: " + snap)
    paths = sorted(set(dirty_files(repo)) | {p for p in extra})
    manifest = {}
    for p in paths:
        txt = read_text(os.path.join(repo, p))
        if txt is None:
            manifest[p] = None
            continue
        dest = os.path.join(snap, "files", p)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "w", encoding="utf-8") as f:
            f.write(txt)
        manifest[p] = hashlib.sha1(txt.encode()).hexdigest()
    os.makedirs(snap, exist_ok=True)
    json.dump(manifest, open(os.path.join(snap, "manifest.json"), "w"), indent=1)
    print("snapshot ok: %d file(s) saved in %s" % (len(manifest), snap))


def diff_preview(old, new, limit=6):
    d = [l for l in difflib.unified_diff(old, new, "baseline", "current", n=0, lineterm="")
         if not l.startswith(("---", "+++", "@@"))]
    return d[:limit]


def cmd_check(repo, snap, allow_unverified, allow_root_doc, ticket_re):
    repo = os.path.abspath(repo)
    manifest = json.load(open(os.path.join(snap, "manifest.json")))
    tre = re.compile(ticket_re)
    paths = sorted(set(manifest) | set(dirty_files(repo)))
    violations, warnings, doc_stats, checked = [], [], [], 0
    for p in paths:
        cur = read_text(os.path.join(repo, p))
        if p in manifest:
            base = read_text(os.path.join(snap, "files", p)) if manifest[p] is not None else None
        else:
            base = head_content(repo, p)
        if base == cur:
            continue
        name, ext = os.path.basename(p), os.path.splitext(p)[1].lower()
        is_root = os.path.dirname(p) == ""
        if name in DOC_NAMES:
            if is_root and not allow_root_doc:
                for prob in check_root_doc(base, cur, repo):
                    violations.append("%s: %s" % (p, prob))
            if is_root and cur is not None and len(cur.splitlines()) > ROOT_MAX_LINES:
                warnings.append("%s: root doc is %d lines, keep it an index (target <= %d)"
                                % (p, len(cur.splitlines()), ROOT_MAX_LINES))
            n_old = len((base or "").splitlines()); n_new = len((cur or "").splitlines())
            doc_stats.append("%s: %d -> %d lines" % (p, n_old, n_new))
            if cur is not None and re.search(r"^#{1,6}\s*Change\s*Log\b", cur, re.I | re.M):
                warnings.append("%s: still has a Change Log section" % p)
            if cur is not None and not is_root and n_new > DOC_MAX_LINES:
                warnings.append("%s: %d lines, over the %d-line target" % (p, n_new, DOC_MAX_LINES))
            added = set((cur or "").splitlines()) - set((base or "").splitlines())
            for ln in sorted(added):
                if tre.search(TICKET_IGNORE.sub("", ln)):
                    warnings.append("%s: ticket-like reference on added line: %s" % (p, ln.strip()[:80]))
            continue
        lang = LANG_BY_EXT.get(ext)
        if lang is None:
            if allow_unverified:
                warnings.append("%s: UNVERIFIED (no parser for %s), allowed" % (p, ext or "this type"))
            else:
                violations.append("%s: UNVERIFIED, changed file type '%s' is not a supported code or doc file" % (p, ext))
            continue
        if base is None or cur is None:
            violations.append("%s: source file %s" % (p, "created" if base is None else "deleted"))
            continue
        checked += 1
        try:
            a, b = stripped(base, lang), stripped(cur, lang)
        except SyntaxError as e:
            violations.append("%s: cannot parse (%s)" % (p, str(e)[:100]))
            continue
        except Exception as e:  # noqa: BLE001
            violations.append("%s: checker error: %s" % (p, str(e)[:120]))
            continue
        if a != b:
            prev = "; ".join(diff_preview(a, b))
            violations.append("%s: CODE CHANGED (not only comments): %s" % (p, prev[:300]))
            continue
        for ln in sorted(set(cur.splitlines()) - set(base.splitlines())):
            if tre.search(TICKET_IGNORE.sub("", ln)):
                warnings.append("%s: ticket-like reference on added line: %s" % (p, ln.strip()[:80]))
    for s in doc_stats:
        print("DOC   " + s)
    for w in warnings:
        print("WARN  " + w)
    if violations:
        for v in violations:
            print("FAIL  " + v)
        print("GUARD FAILED: %d violation(s); %d code file(s) compared" % (len(violations), checked))
        return 1
    print("GUARD PASSED: %d code file(s) compared, comments and module docs only" % checked)
    return 0


# ------------------------------------------------------------------ selftest
CASES = [
    # (lang, old, new, should_pass)
    ("java", "class A {\n  int f(int x) { return x + 1; }\n}\n",
     "class A {\n  /** Adds one. */\n  int f(int x) { return x + 1; }\n}\n", True),
    ("java", "class A {\n  String s = \"// not a comment\";\n}\n",
     "class A {\n  // note\n  String s = \"// not a comment\";\n}\n", True),
    ("java", "class A {\n  String s = \"// x\";\n}\n", "class A {\n  String s = \"// y\";\n}\n", False),
    ("java", "class A { int f() { return 1; } }\n", "class A { int f() { return 2; } }\n", False),
    ("java", 'class A { String t = """\n a // b\n"""; }\n', 'class A { /* c */ String t = """\n a // b\n"""; }\n', True),
    ("js", "function f(x) {\n  return x / 2;\n}\n",
     "/**\n * Halves x.\n */\nfunction f(x) {\n  return x / 2;\n}\n", True),
    ("js", "const r = /a\\/\\/b/g;\nconst t = `a${b // c\n}`;\n",
     "// re\nconst r = /a\\/\\/b/g;\nconst t = `a${b // c\n}`;\n", True),
    ("js", "const r = /ab/;\n", "const r = /ac/;\n", False),
    ("ts", "export const f = (a: number): number => a * 2;\n",
     "/** Doubles a. */\nexport const f = (a: number): number => a * 2;\n", True),
    ("ts", "export const f = (a: number): number => a * 2;\n",
     "export const f = (a: number): number => a * 3;\n", False),
    ("go", "package p\n\nfunc F() string { return `a // b` }\n",
     "package p\n\n// F returns text.\nfunc F() string { return `a // b` }\n", True),
    ("go", "package p\n\nfunc F() int { return 1 }\n", "package p\n\nfunc F() int { return 2 }\n", False),
    ("py", "def f(x):\n    return x + 1\n", 'def f(x):\n    """Add one."""\n    return x + 1\n', True),
    ("py", 'def f(x):\n    """Old."""\n    return x + 1\n', 'def f(x):\n    """New text."""\n    # why\n    return x + 1\n', True),
    ("py", "def f(x):\n    return x + 1\n", "def f(x):\n    return x + 2\n", False),
    ("py", "def f(x):\n    s = 'a'\n    return s\n", "def f(x):\n    s = \"\"\"a\"\"\"\n    return s\n", True),
    ("rb", "def f(x)\n  x + 1\nend\n", "# Adds one.\ndef f(x)\n  x + 1 # inline\nend\n", True),
    ("rb", "def f(x)\n  x + 1\nend\n", "def f(x)\n  x + 2\nend\n", False),
    ("rb", "def f\n  '# not a comment'\nend\n", "# doc\ndef f\n  '# not a comment'\nend\n", True),
]


ROOT_BASE = "# Proj\n\nNever push to main.\n\n## Topics\n- **auth** - login flow ([docs/auth.md](docs/auth.md))\n"
ROOT_CASES = [
    ("add valid entry", ROOT_BASE,
     ROOT_BASE + "- **billing** - invoices ([docs/billing.md](docs/billing.md))\n", True),
    ("remove entry", ROOT_BASE, ROOT_BASE.split("- **auth**")[0], True),
    ("prose outside index changed", ROOT_BASE, ROOT_BASE.replace("Never push", "Always push"), False),
    ("entry without link", ROOT_BASE, ROOT_BASE + "- **x** - no link here\n", False),
    ("broken link", ROOT_BASE, ROOT_BASE + "- **x** - gone ([docs/nope.md](docs/nope.md))\n", False),
    ("external link ok", ROOT_BASE, ROOT_BASE + "- **wiki** - team KB ([kb](https://example.com/kb))\n", True),
    ("section created", "# Proj\n\nNever push to main.\n", ROOT_BASE, True),
]


def cmd_selftest_root():
    bad = 0
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "docs"))
    for n in ("auth.md", "billing.md"):
        open(os.path.join(d, "docs", n), "w").write("x")
    for name, old, new, ok in ROOT_CASES:
        probs = check_root_doc(old, new, d)
        good = (not probs) is ok
        bad += 0 if good else 1
        print("%s root  %-30s expect %-5s got %s" % ("ok  " if good else "FAIL", name,
                                                    "pass" if ok else "fail", "pass" if not probs else "fail"))
    return bad


def cmd_selftest():
    bad = 0
    for k, (lang, old, new, ok) in enumerate(CASES, 1):
        try:
            same = stripped(old, lang) == stripped(new, lang)
        except Exception as e:  # noqa: BLE001
            same = None
            print("ERROR case %d (%s): %s" % (k, lang, e))
        good = same is ok
        bad += 0 if good else 1
        print("%s case %2d %-4s expect %-5s got %s" % ("ok  " if good else "FAIL", k, lang,
                                                         "pass" if ok else "fail", same))
    bad += cmd_selftest_root()
    print("selftest: %d case(s), %d failure(s)" % (len(CASES) + len(ROOT_CASES), bad))
    return 1 if bad else 0


def main():
    a = sys.argv[1:]
    if not a or a[0] in ("-h", "--help"):
        print(__doc__); return 0
    if a[0] == "selftest":
        return cmd_selftest()
    if a[0] == "snapshot" and len(a) >= 3:
        cmd_snapshot(a[1], a[2], a[3:]); return 0
    if a[0] == "check" and len(a) >= 3:
        rest = a[3:]
        tre = DEFAULT_TICKET_RE
        if "--ticket-re" in rest:
            tre = rest[rest.index("--ticket-re") + 1]
        return cmd_check(a[1], a[2], "--allow-unverified" in rest, "--allow-root-doc" in rest, tre)
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
