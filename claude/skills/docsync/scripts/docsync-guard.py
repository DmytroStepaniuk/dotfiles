#!/usr/bin/env python3
"""docsync guard: prove that a documentation pass changed ONLY comments and module docs.

Usage:
  docsync-guard.py snapshot <repo> <snapdir> [file ...]
      Save the pre-edit state: every dirty file (modified or untracked) plus the files
      given. Run this BEFORE docsync edits anything.
  docsync-guard.py check <repo> <snapdir> [options]
      Compare the current tree against the snapshot (files not in the snapshot are
      compared against HEAD).
  docsync-guard.py check-range <repo> <base> [<head>=HEAD] [options]
      Compare two commits (merge-base of base and head against head). Use it to verify
      an already committed change or a pull request.
  docsync-guard.py selftest
      Run built-in fixtures for every supported type.

Options (check, check-range): --allow-unverified  --allow-root-doc  --ticket-re REGEX
  --doc-glob GLOB       extra paths that are documentation and may change freely, repeatable
                        (a project that keeps knowledge in `knowledge/*.md`: --doc-glob
                        'knowledge/**/*.md'); `**` spans directories
  --index-heading REGEX heading of the root doc's index section (default: ^##\s+Topics\b),
                        for a project whose root doc uses another heading
Exit 0 = only comments / module docs changed. Exit 1 = code changed or a file could not be
verified. Prints what and where.

What counts as "comment only":
  Code files: the file with comments removed is identical to the baseline with comments
  removed. Adding, editing or removing comments passes; touching code fails.
  Directive comments are code: shebangs, `//go:...`, `// +build`, `# type:`, `# noqa`,
  `# frozen_string_literal`, `// @ts-...`, `eslint-disable`, `# shellcheck`, `# syntax=`
  and similar must not change; a change to one fails.
  Docs: a CLAUDE.md or AGENTS.md below the repo root may change freely. The repo-root one is
  an index of topics: only its "## Topics" section may change (list items, each with a
  markdown link whose relative target exists). Everything else in it must stay equal
  (ignoring blank lines) unless --allow-root-doc is given.
  Anything else (other file types, new or deleted source files) fails.

Supported types and how they are compared:
  exact parse   Python (ast), Ruby (Ripper, needs `ruby`), TOML (tomllib), YAML (PyYAML
                when installed, else the line scanner)
  scanner       Java, Kotlin, Scala, C, C++, C#, JavaScript, TypeScript, Go, SQL, shell,
                HCL/Terraform, YAML (fallback). Careful but heuristic: strings, templates,
                regex literals, dollar-quoting. `.jsx`/`.tsx` text nodes can fool it.
  full-line     Dockerfile and Makefile: only whole-line `#` comments count as comments;
                an inline `# ...` is part of the instruction and counts as code.
  UNVERIFIED    shell/HCL heredocs, C++ raw strings, C# verbatim strings, multi-line YAML
                quoted scalars, and every other file type (json, rust, php, swift, ...).
                These fail unless --allow-unverified.
Whitespace-only edits in code are tolerated by the scanner types (indentation is compared
for YAML fallback, Dockerfile and Makefile).

Warnings (do not fail): ticket-like references (e.g. ABC-123) on added lines, a "Change Log"
heading in a doc, a doc over 220 lines, a root doc over 60 lines.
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
    ".java": "java", ".kt": "kt", ".kts": "kt", ".scala": "kt",
    ".c": "c", ".h": "c", ".cc": "c", ".cpp": "c", ".cxx": "c", ".hpp": "c", ".hh": "c",
    ".cs": "cs",
    ".js": "js", ".jsx": "js", ".mjs": "js", ".cjs": "js",
    ".ts": "ts", ".tsx": "ts", ".mts": "ts", ".cts": "ts", ".go": "go",
    ".py": "py", ".rb": "rb", ".rake": "rb",
    ".sql": "sql", ".sh": "sh", ".bash": "sh", ".zsh": "sh", ".ksh": "sh",
    ".yml": "yaml", ".yaml": "yaml", ".toml": "toml",
    ".tf": "hcl", ".hcl": "hcl", ".tfvars": "hcl", ".dockerfile": "dockerfile", ".mk": "make",
}
DOC_NAMES = {"CLAUDE.md", "AGENTS.md"}
DEFAULT_TICKET_RE = r"\b[A-Z][A-Z0-9]{1,9}-\d+\b"
TICKET_IGNORE = re.compile(r"\b(UTF|SHA|ISO|HTTP|TLS|RFC|MD|AES|RSA|X|CVE)-\d+\b")
DOC_MAX_LINES = 220
ROOT_MAX_LINES = 60
TOPICS_RE = re.compile(r"^##\s+Topics\b", re.I)
LINK_RE = re.compile(r"\]\(([^)\s]+)\)")

# Comment text that is semantic: tools and compilers read it. A change to one is a code change.
_KEYWORDS = [
    r"go:", r"\+build", r"@ts-", r"nolint", r"#nosec", r"prettier-ignore", r"eslint", r"istanbul",
    r"c8\s", r"jshint", r"global\s", r"-\*-", r"type:", r"noqa", r"pragma", r"pylint:", r"mypy:",
    r"fmt:", r"isort:", r"nosec", r"frozen_string_literal", r"encoding[:=]", r"coding[:=]",
    r"rubocop:", r"shellcheck", r"vim:", r"yaml-language-server", r"syntax\s*=", r"escape\s*=",
    r"checkov", r"tfsec", r"trivy", r"kics", r"lint:", r"sonar", r"coverage:", r"pyright:",
]
DIRECTIVE_RE = re.compile(r"(?:^\s*#!)|(?:(?:#|//|/\*|--)\s*(?:" + "|".join(_KEYWORDS) + "))", re.I)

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


class Unverifiable(Exception):
    """The file contains a construct the scanner will not guess about."""


def lang_of(path):
    base = os.path.basename(path)
    if base == "Dockerfile" or base.startswith("Dockerfile."):
        return "dockerfile"
    if base in ("Makefile", "GNUmakefile", "makefile"):
        return "make"
    return LANG_BY_EXT.get(os.path.splitext(path)[1].lower())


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
    """C-like scanner: return (code_without_comments, next_index)."""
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
        if c == '"' and lang == "c" and i > 0 and text[i - 1] == "R":
            raise Unverifiable("C++ raw string literal")
        if c == '"' and lang == "cs" and i > 0 and text[i - 1] == "@":
            raise Unverifiable("C# verbatim string")
        if lang in ("java", "kt", "cs") and text.startswith('"""', i):
            j = i + 3
            while j < n and not (text.startswith('"""', j) and text[j - 1] != "\\"):
                j += 1
            out.append(text[i:j + 3]); i = j + 3; prev = '"'; word = ""
            continue
        if c == "'" and lang == "c" and i > 0 and text[i - 1].isalnum():
            out.append(c); i += 1  # C++14 digit separator or literal prefix, not a quote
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


# quote -> (escape char or None, doubled-quote escape)
SPECS = {
    "sql": dict(line=["--"], block=[("/*", "*/")], dollar=True,
                quotes={"'": (None, True), '"': (None, True), "`": (None, True)}),
    "sh": dict(line=["#"], block=[], hash_boundary=True, backslash=True, heredoc=True, shebang=True,
               quotes={"'": (None, False), '"': ("\\", False), "`": ("\\", False)}),
    "hcl": dict(line=["#", "//"], block=[("/*", "*/")], heredoc=True, interp=True, single_line=True,
                quotes={'"': ("\\", False)}),
}
_DOLLAR = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)?\$")
_HEREDOC = re.compile(r"<<-?\s*[\"']?[A-Za-z_]")


def _scan_generic(text, spec, i=0, in_expr=False):
    out, n, depth = [], len(text), 0
    while i < n:
        c = text[i]
        if spec.get("heredoc") and text.startswith("<<", i) and not text.startswith("<<<", i) \
                and _HEREDOC.match(text, i):
            raise Unverifiable("heredoc")
        matched = False
        for o, cl in spec["block"]:
            if text.startswith(o, i):
                j = text.find(cl, i + len(o))
                i = n if j == -1 else j + len(cl)
                out.append(" "); matched = True
                break
        if matched:
            continue
        for m in spec["line"]:
            if not text.startswith(m, i):
                continue
            if spec.get("shebang") and i == 0 and text.startswith("#!"):
                break
            if spec.get("hash_boundary") and m == "#":
                pc = text[i - 1] if i > 0 else " "
                if not (pc.isspace() or pc in ";|&("):
                    break
            j = text.find("\n", i)
            i = n if j == -1 else j
            matched = True
            break
        if matched:
            continue
        if spec.get("dollar") and c == "$" and not (i > 0 and (text[i - 1].isalnum() or text[i - 1] == "_")):
            m = _DOLLAR.match(text, i)
            if m:
                tag = m.group(0)
                j = text.find(tag, m.end())
                j = n if j == -1 else j + len(tag)
                out.append(text[i:j]); i = j
                continue
        if spec.get("backslash") and c == "$" and text[i + 1:i + 2] == "'":
            j = i + 2
            while j < n and text[j] != "'":
                j += 2 if text[j] == "\\" else 1
            out.append(text[i:j + 1]); i = j + 1
            continue
        if spec.get("backslash") and c == "\\":
            out.append(text[i:i + 2]); i += 2
            continue
        if c in spec["quotes"]:
            esc, dbl = spec["quotes"][c]
            j = i + 1
            while j < n:
                if esc and text[j] == esc:
                    j += 2; continue
                if text[j] == c:
                    if dbl and text[j + 1:j + 2] == c:
                        j += 2; continue
                    break
                if spec.get("single_line") and text[j] == "\n":
                    break
                if spec.get("interp") and c == '"' and text.startswith("${", j):
                    _, j = _scan_generic(text, spec, j + 2, True)
                    continue
                j += 1
            out.append(text[i:j + 1]); i = j + 1
            continue
        if in_expr:
            if c == "{":
                depth += 1
            elif c == "}":
                if depth == 0:
                    return "".join(out), i + 1
                depth -= 1
        out.append(c)
        i += 1
    return "".join(out), i


def strip_generic(text, lang):
    code, _ = _scan_generic(text, SPECS[lang])
    return _norm_lines(code)


_BLOCK_SCALAR = re.compile(r"(?:^|[\s:\-])[|>][+-]?[1-9]?[+-]?\s*$")


def _yaml_strip_line(line):
    out, q, i, n = [], None, 0, len(line)
    while i < n:
        c = line[i]
        pc = line[i - 1] if i > 0 else " "
        if q:
            out.append(c)
            if q == '"' and c == "\\":
                out.append(line[i + 1:i + 2]); i += 2
                continue
            if c == q:
                if q == "'" and line[i + 1:i + 2] == "'":
                    out.append("'"); i += 2
                    continue
                q = None
        elif c in "\"'" and (pc.isspace() or pc in "[{,"):
            q = c; out.append(c)
        elif c == "#" and pc.isspace():
            break
        else:
            out.append(c)
        i += 1
    if q:
        raise Unverifiable("multi-line quoted YAML scalar")
    return "".join(out).rstrip()


def _yaml_lines(text):
    out, block = [], None
    for raw in text.split("\n"):
        line = raw.rstrip()
        if block is not None:
            if not line.strip():
                out.append("")
                continue
            if len(raw) - len(raw.lstrip(" ")) > block:
                out.append(line)
                continue
            block = None
        s = _yaml_strip_line(line)
        if not s.strip():
            continue
        out.append(s)
        if _BLOCK_SCALAR.search(s):
            block = len(s) - len(s.lstrip(" "))
    while out and out[-1] == "":
        out.pop()
    return out


def strip_yaml(text):
    try:
        import yaml  # PyYAML, optional
    except ImportError:
        return _yaml_lines(text)
    try:
        return [json.dumps(d, sort_keys=True, default=str) for d in yaml.safe_load_all(text)]
    except yaml.YAMLError:
        return _yaml_lines(text)  # custom tags (e.g. CloudFormation) and such


def strip_toml(text):
    try:
        import tomllib
    except ImportError:
        raise Unverifiable("tomllib needs Python 3.11+")
    return [json.dumps(tomllib.loads(text), sort_keys=True, default=str)]


def strip_fullline(text, lang):
    """Dockerfile / Makefile: only whole-line # comments are comments."""
    out = []
    for ln in text.split("\n"):
        if lang == "dockerfile":
            t = ln.strip()
            is_comment = t.startswith("#") and not re.match(r"#\s*(syntax|escape|check)\s*=", t, re.I)
        else:  # make: a tab-indented line is a recipe, so it is code
            t = ln.strip()
            is_comment = bool(re.match(r"^ *#", ln))
        if is_comment or not t:
            continue
        out.append(ln.rstrip())
    return out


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
    out, in_embdoc = [], False
    for ln in text.split("\n"):
        if ln.startswith("=begin"):
            in_embdoc = True; continue
        if in_embdoc:
            if ln.startswith("=end"):
                in_embdoc = False
            continue
        res, q = [], None
        for ch in ln:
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
    if lang == "yaml":
        return strip_yaml(text)
    if lang == "toml":
        return strip_toml(text)
    if lang in ("dockerfile", "make"):
        return strip_fullline(text, lang)
    if lang in SPECS:
        return strip_generic(text, lang)
    return strip_clike(text, lang)


def directive_changed(base, cur):
    """Changed lines that look like directive comments (semantic, so they count as code)."""
    a, b = (base or "").splitlines(), (cur or "").splitlines()
    sa, sb = set(a), set(b)
    hits = [l for l in a if l not in sb and DIRECTIVE_RE.search(l)]
    hits += [l for l in b if l not in sa and DIRECTIVE_RE.search(l)]
    if (a[:1] != b[:1]) and any((x or "").startswith("#!") for x in (a[:1] + b[:1])):
        hits.append("shebang")
    return hits


# ------------------------------------------------------------------ root index
def glob_to_re(glob):
    out, i = [], 0
    while i < len(glob):
        c = glob[i]
        if glob.startswith("**/", i):
            out.append("(?:.*/)?"); i += 3; continue
        if glob.startswith("**", i):
            out.append(".*"); i += 2; continue
        out.append("[^/]*" if c == "*" else "[^/]" if c == "?" else re.escape(c))
        i += 1
    return re.compile("^" + "".join(out) + "$")


def _split_topics(text, heading_re=None):
    heading_re = heading_re or TOPICS_RE
    lines = text.split("\n")
    start, end = None, len(lines)
    for i, l in enumerate(lines):
        if start is None:
            if heading_re.match(l):
                start = i
        elif re.match(r"^#{1,2}\s", l):
            end = i
            break
    if start is None:
        return lines, []
    return lines[:start] + lines[end:], lines[start + 1:end]


def diff_preview(old, new, limit=6):
    d = [l for l in difflib.unified_diff(old, new, "baseline", "current", n=0, lineterm="")
         if not l.startswith(("---", "+++", "@@"))]
    return d[:limit]


def check_root_doc(old, new, doc_dir, heading_re=None):
    """Problems with a repo-root doc edit: only the Topics index may change."""
    problems = []
    keep = lambda ls: [l.rstrip() for l in ls if l.strip()]  # noqa: E731
    o_out, _ = _split_topics(old or "", heading_re)
    n_out, n_in = _split_topics(new or "", heading_re)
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


def show(repo, rev, path):
    p = subprocess.run(["git", "-C", repo, "show", "%s:%s" % (rev, path)], capture_output=True)
    return p.stdout.decode("utf-8", "replace") if p.returncode == 0 else None


def read_text(path):
    try:
        with open(path, "rb") as f:
            return f.read().decode("utf-8", "replace")
    except (FileNotFoundError, IsADirectoryError):
        return None


# ------------------------------------------------------------------ evaluation
def evaluate(repo, items, allow_unverified, allow_root_doc, ticket_re, doc_globs, index_heading, header):
    """items: iterable of (path, baseline_text_or_None, current_text_or_None)."""
    tre = re.compile(ticket_re)
    globs = [glob_to_re(g) for g in doc_globs]
    heading_re = re.compile(index_heading, re.I) if index_heading else None
    violations, warnings, doc_stats, checked = [], [], [], 0

    def ticket_warn(p, base, cur):
        for ln in sorted(set((cur or "").splitlines()) - set((base or "").splitlines())):
            if tre.search(TICKET_IGNORE.sub("", ln)):
                warnings.append("%s: ticket-like reference on added line: %s" % (p, ln.strip()[:80]))

    for p, base, cur in items:
        if base == cur:
            continue
        name = os.path.basename(p)
        is_root = os.path.dirname(p) == "" and name in DOC_NAMES
        if name in DOC_NAMES or any(g.match(p) for g in globs):
            if is_root and not allow_root_doc:
                for prob in check_root_doc(base, cur, repo, heading_re):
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
            ticket_warn(p, base, cur)
            continue
        lang = lang_of(p)
        if lang is None:
            if allow_unverified:
                warnings.append("%s: UNVERIFIED (no parser for this type), allowed" % p)
            else:
                violations.append("%s: UNVERIFIED, file type is not supported (%s)"
                                  % (p, os.path.splitext(p)[1] or name))
            continue
        if base is None or cur is None:
            violations.append("%s: source file %s" % (p, "created" if base is None else "deleted"))
            continue
        checked += 1
        try:
            a, b = stripped(base, lang), stripped(cur, lang)
        except Unverifiable as e:
            if allow_unverified:
                warnings.append("%s: UNVERIFIED (%s), allowed" % (p, e))
            else:
                violations.append("%s: UNVERIFIED (%s)" % (p, e))
            continue
        except SyntaxError as e:
            violations.append("%s: cannot parse (%s)" % (p, str(e)[:100]))
            continue
        except Exception as e:  # noqa: BLE001
            violations.append("%s: checker error: %s" % (p, str(e)[:120]))
            continue
        if a != b:
            violations.append("%s: CODE CHANGED (not only comments): %s"
                              % (p, "; ".join(diff_preview(a, b))[:300]))
            continue
        hits = directive_changed(base, cur)
        if hits:
            violations.append("%s: DIRECTIVE COMMENT CHANGED (it is semantic): %s" % (p, "; ".join(hits)[:200]))
            continue
        ticket_warn(p, base, cur)
    print(header)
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


def cmd_check(repo, snap, opts):
    repo = os.path.abspath(repo)
    manifest = json.load(open(os.path.join(snap, "manifest.json")))

    def items():
        for p in sorted(set(manifest) | set(dirty_files(repo))):
            cur = read_text(os.path.join(repo, p))
            if p in manifest:
                base = read_text(os.path.join(snap, "files", p)) if manifest[p] is not None else None
            else:
                base = show(repo, "HEAD", p)
            yield p, base, cur

    return evaluate(repo, items(), *opts, header="check: working tree vs snapshot")


def cmd_range(repo, base, head, opts):
    repo = os.path.abspath(repo)
    mb = git(repo, "merge-base", base, head).decode().strip()
    names = [n for n in git(repo, "diff", "--name-only", "--no-renames", "-z", mb, head)
             .decode("utf-8", "replace").split("\0") if n]

    def items():
        for p in names:
            yield p, show(repo, mb, p), show(repo, head, p)

    return evaluate(repo, items(), *opts,
                    header="check-range: %s..%s (merge-base %s), %d file(s)" % (base, head, mb[:7], len(names)))


# ------------------------------------------------------------------ selftest
UNV = "unv"
CASES = [
    # (lang, old, new, expected: True=comments only, False=code changed, UNV=unverifiable)
    ("java", "class A {\n  int f(int x) { return x + 1; }\n}\n",
     "class A {\n  /** Adds one. */\n  int f(int x) { return x + 1; }\n}\n", True),
    ("java", "class A {\n  String s = \"// not a comment\";\n}\n",
     "class A {\n  // note\n  String s = \"// not a comment\";\n}\n", True),
    ("java", "class A {\n  String s = \"// x\";\n}\n", "class A {\n  String s = \"// y\";\n}\n", False),
    ("java", "class A { int f() { return 1; } }\n", "class A { int f() { return 2; } }\n", False),
    ("java", 'class A { String t = """\n a // b\n"""; }\n', 'class A { /* c */ String t = """\n a // b\n"""; }\n', True),
    ("kt", "fun f() = 1\n", "/** One. */\nfun f() = 1 // trailing\n", True),
    ("kt", "fun f() = 1\n", "fun f() = 2\n", False),
    ("c", "int f(void) { return 1; }\n", "/* one */\nint f(void) { return 1; } // x\n", True),
    ("c", "int f(void) { return 1; }\n", "int f(void) { return 2; }\n", False),
    ("c", 'auto s = R"(a // b)";\n', '// c\nauto s = R"(a // b)";\n', UNV),
    ("c", "int n = 1'000;\n", "// c\nint n = 1'000;\n", True),
    ("cs", "class A { int F() => 1; }\n", "/// <summary>One.</summary>\nclass A { int F() => 1; }\n", True),
    ("cs", 'var s = @"a // b";\n', '// c\nvar s = @"a // b";\n', UNV),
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
    ("rb", "def f(x)\n  x + 1\nend\n", "# Adds one.\ndef f(x)\n  x + 1 # inline\nend\n", True),
    ("rb", "def f(x)\n  x + 1\nend\n", "def f(x)\n  x + 2\nend\n", False),
    ("rb", "def f\n  '# not a comment'\nend\n", "# doc\ndef f\n  '# not a comment'\nend\n", True),
    ("sql", "select 1;\n", "-- one\nselect 1; /* x */\n", True),
    ("sql", "select '--x';\n", "-- c\nselect '--x';\n", True),
    ("sql", "select '--x';\n", "select '--y';\n", False),
    ("sql", "select $$a -- b$$;\n", "-- n\nselect $$a -- b$$;\n", True),
    ("sql", "select 'it''s -- x';\n", "-- c\nselect 'it''s -- x';\n", True),
    ("sql", "select 1;\n", "select 2;\n", False),
    ("sh", "echo $#\nx=${#v}\n", "# c\necho $# # t\nx=${#v}\n", True),
    ("sh", 'echo "a # b" \'#\' \\#\n', '# c\necho "a # b" \'#\' \\#\n', True),
    ("sh", 'echo "a # b"\n', 'echo "a # c"\n', False),
    ("sh", "#!/bin/sh\necho 1\n", "#!/bin/sh\n# c\necho 1\n", True),
    ("sh", "cat <<EOF\nx\nEOF\n", "# c\ncat <<EOF\nx\nEOF\n", UNV),
    ("yaml", "a:\n  b: 1\n", "# c\na:\n  b: 1 # t\n", True),
    ("yaml", "a:\n  b: 1\n", "a:\n  b: 2\n", False),
    ("yaml", "run: |\n  echo # lit\nx: 1\n", "# c\nrun: |\n  echo # lit\nx: 1 # t\n", True),
    ("yaml", "run: |\n  echo # lit\n", "run: |\n  echo # changed\n", False),
    ("yaml", "a: 'it''s # x'\n", "# c\na: 'it''s # x'\n", True),
    ("toml", "a = 1\n", "# c\na = 1 # t\n", True),
    ("toml", "a = 1\n", "a = 2\n", False),
    ("dockerfile", "FROM x\nRUN a # b\n", "# c\nFROM x\nRUN a # b\n", True),
    ("dockerfile", "FROM x\nRUN a # b\n", "FROM x\nRUN a # c\n", False),
    ("dockerfile", "# syntax=docker/dockerfile:1\nFROM x\n", "# syntax=docker/dockerfile:2\nFROM x\n", False),
    ("make", "all:\n\techo hi\n", "# c\nall:\n\techo hi\n", True),
    ("make", "all:\n\techo hi\n", "all:\n\t# note\n\techo hi\n", False),
    ("hcl", 'resource "a" "b" {\n  x = "${foo("#")}"\n}\n', '# c\nresource "a" "b" {\n  // n\n  x = "${foo("#")}"\n}\n', True),
    ("hcl", 'resource "a" "b" {\n  x = "1"\n}\n', 'resource "a" "b" {\n  x = "2"\n}\n', False),
    ("hcl", 'x = <<EOT\nhi\nEOT\n', '# c\nx = <<EOT\nhi\nEOT\n', UNV),
]
DIRECTIVE_CASES = [
    ("package p\nfunc F() {}\n", "package p\n//go:noinline\nfunc F() {}\n", True),
    ("def f(): pass\n", "def f(): pass  # noqa\n", True),
    ("def f(): pass\n", "def f(): pass  # plain note\n", False),
    ("x = foo()\n", "x = foo()  # type: ignore[arg-type]\n", True),
    ("x = 1\n", "# type: ignore\nx = 1\n", True),
    ("#!/bin/sh\necho 1\n", "#!/bin/bash\necho 1\n", True),
    ("# frozen_string_literal: true\nx = 1\n", "# frozen_string_literal: false\nx = 1\n", True),
    ("x = 1\n", "# ordinary note\nx = 1\n", False),
    ("a()\n", "// @ts-ignore\na()\n", True),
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


def cmd_selftest():
    bad = 0
    for k, (lang, old, new, ok) in enumerate(CASES, 1):
        try:
            got = stripped(old, lang) == stripped(new, lang)
            stripped(new, lang)
        except Unverifiable:
            got = UNV
        except Exception as e:  # noqa: BLE001
            got = "ERR " + str(e)[:60]
        good = got == ok
        bad += 0 if good else 1
        print("%s case %2d %-10s expect %-5s got %s" % ("ok  " if good else "FAIL", k, lang, ok, got))
    for k, (lang, old, new, ok) in enumerate([c for c in CASES if c[0] == "yaml"], 1):
        try:
            got = _yaml_lines(old) == _yaml_lines(new)
        except Unverifiable:
            got = UNV
        good = got == ok
        bad += 0 if good else 1
        print("%s yaml-scanner %d expect %-5s got %s" % ("ok  " if good else "FAIL", k, ok, got))
    for k, (old, new, ok) in enumerate(DIRECTIVE_CASES, 1):
        got = bool(directive_changed(old, new))
        good = got is ok
        bad += 0 if good else 1
        print("%s directive %d expect %-5s got %s" % ("ok  " if good else "FAIL", k, ok, got))
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "docs"))
    for n in ("auth.md", "billing.md"):
        open(os.path.join(d, "docs", n), "w").write("x")
    for name, old, new, ok in ROOT_CASES:
        probs = check_root_doc(old, new, d)
        good = (not probs) is ok
        bad += 0 if good else 1
        print("%s root  %-30s expect %-5s got %s" % ("ok  " if good else "FAIL", name, ok, not probs))
    import contextlib
    import io

    def run_eval(items, **kw):
        o = dict(allow_unverified=False, allow_root_doc=False, ticket_re=DEFAULT_TICKET_RE,
                 doc_globs=[], index_heading=None)
        o.update(kw)
        with contextlib.redirect_stdout(io.StringIO()):
            return evaluate(d, items, header="selftest", **o)

    extra = [
        ("glob matches knowledge/a.md", bool(glob_to_re("knowledge/**/*.md").match("knowledge/a.md")), True),
        ("glob matches nested", bool(glob_to_re("knowledge/**/*.md").match("knowledge/x/y.md")), True),
        ("glob rejects other dir", bool(glob_to_re("knowledge/**/*.md").match("src/knowledge.md")), False),
        ("doc-glob lets knowledge/*.md change",
         run_eval([("knowledge/db.md", "a", "b")], doc_globs=["knowledge/**/*.md"]) == 0, True),
        ("without doc-glob an .md is unverified",
         run_eval([("knowledge/db.md", "a", "b")]) == 0, False),
        ("custom index heading accepted",
         run_eval([("CLAUDE.md", "# P\n\n## Index\n", "# P\n\n## Index\n- **a** - x ([a](https://e.com))\n")],
                  index_heading=r"^##\s+Index\b") == 0, True),
        ("custom index heading: prose still protected",
         run_eval([("CLAUDE.md", "# P\n\nA\n\n## Index\n", "# P\n\nB\n\n## Index\n")],
                  index_heading=r"^##\s+Index\b") == 0, False),
    ]
    for name, got, ok in extra:
        good = got is ok
        bad += 0 if good else 1
        print("%s config %-40s expect %-5s got %s" % ("ok  " if good else "FAIL", name, ok, got))
    total = (len(CASES) + len([c for c in CASES if c[0] == 'yaml']) + len(DIRECTIVE_CASES)
             + len(ROOT_CASES) + len(extra))
    try:
        import yaml  # noqa: F401
        print("note: PyYAML present, YAML compared by parsed data")
    except ImportError:
        print("note: PyYAML absent, YAML compared by the line scanner")
    print("selftest: %d case(s), %d failure(s)" % (total, bad))
    return 1 if bad else 0


def _parse(args):
    """Split args into positionals and options; returns (positionals, opts tuple for evaluate)."""
    pos, tre, heading, globs, flags, k = [], DEFAULT_TICKET_RE, None, [], set(), 0
    while k < len(args):
        a = args[k]
        if a in ("--ticket-re", "--index-heading", "--doc-glob"):
            if k + 1 >= len(args):
                sys.exit("%s needs a value" % a)
            v = args[k + 1]; k += 2
            if a == "--ticket-re":
                tre = v
            elif a == "--index-heading":
                heading = v
            else:
                globs.append(v)
            continue
        if a.startswith("--"):
            flags.add(a)
        else:
            pos.append(a)
        k += 1
    return pos, ("--allow-unverified" in flags, "--allow-root-doc" in flags, tre, globs, heading)


def main():
    a = sys.argv[1:]
    if not a or a[0] in ("-h", "--help"):
        print(__doc__); return 0
    if a[0] == "selftest":
        return cmd_selftest()
    if a[0] == "snapshot" and len(a) >= 3:
        cmd_snapshot(a[1], a[2], a[3:]); return 0
    if a[0] == "check" and len(a) >= 3:
        pos, opts = _parse(a[1:])
        return cmd_check(pos[0], pos[1], opts)
    if a[0] == "check-range" and len(a) >= 3:
        pos, opts = _parse(a[1:])
        return cmd_range(pos[0], pos[1], pos[2] if len(pos) > 2 else "HEAD", opts)
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
