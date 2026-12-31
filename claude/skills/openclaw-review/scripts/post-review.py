#!/usr/bin/env python3
"""Render (and optionally publish) a verified OpenClaw review as a GitHub PR review.

Usage:
  post-review.py --bundle <bundle-dir> --findings <kept.json> [--stats <stats.json>]
                 [--out <dir>] [--post pending|submit] [--allow-stale] [--no-dedupe]

  --bundle    bundle made by `make-bundle.sh --pr ...` (needs pr-meta.json, diff.patch)
  --findings  JSON array of findings that SURVIVED host verification (same schema as
              findings.json; optional extra keys: "host_note")
  --stats     optional JSON: {"level","lenses":[...],"candidates","agent_confirmed",
              "kept","dropped":[{"what","why"}],"not_covered":[...]}
  --out       where to write review-body.md and review-payload.json (default: <bundle>/../review-render)
  --post      pending = create a PENDING review only the author of the token sees; they
              edit or delete it in the GitHub UI and press "Submit review" themselves.
              submit  = publish immediately as a COMMENT review.
              Omitted = DRY RUN: render files only, nothing is sent to GitHub.

Never posts APPROVE or REQUEST_CHANGES: an automated second opinion must not gate a merge.
Anchoring is computed from the diff, not trusted from the findings. Findings that cannot be
anchored inline go into the review body. Text from the findings is sanitised (@mentions are
neutralised so nobody gets notified by model output). Re-runs skip findings already posted
(matched by a `ref` hash) and fail closed if the existing comments cannot be read.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys

SEV_ORDER = {"important": 0, "pre_existing": 1, "nit": 2}
SEV_LABEL = {"important": "🔴 Important", "pre_existing": "🟡 Pre-existing", "nit": "⚪ Nit"}
MAX_INLINE = 30


def die(msg, code=1):
    print(msg, file=sys.stderr)
    sys.exit(code)


def gh(args, payload=None):
    p = subprocess.run(["gh"] + args, input=payload, capture_output=True, text=True)
    return p.returncode, p.stdout, p.stderr


def parse_diff(path):
    """Return {file: {new_line_number: hunk_index}} for lines visible on the new side."""
    anchors, cur, hunk, new = {}, None, 0, 0
    with open(path, encoding="utf-8", errors="replace") as f:
        for raw in f:
            line = raw.rstrip("\n")
            if line.startswith("+++ "):
                name = line[4:].split("\t")[0]
                cur = None if name == "/dev/null" else (name[2:] if name.startswith("b/") else name)
                if cur is not None:
                    anchors.setdefault(cur, {})
                continue
            m = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", line)
            if m:
                hunk += 1
                new = int(m.group(1))
                continue
            if cur is None or hunk == 0:
                continue
            if line.startswith("\\"):
                continue
            if line.startswith("-"):
                continue
            if line.startswith("+") or line.startswith(" ") or line == "":
                anchors[cur][new] = hunk
                new += 1
    return anchors


def clean(text):
    """Neutralise @mentions and strip control characters in model-written text."""
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(text))
    return re.sub(r"@(?=[A-Za-z0-9])", "@\u200b", text)


def fence_for(text):
    return "````" if "```" in text else "```"


def finding_ref(f):
    key = "%s|%s|%s" % (f.get("file"), f.get("category", ""), f.get("summary", ""))
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:8]


def validate(f, idx):
    for k in ("file", "line", "severity", "summary", "failure_scenario"):
        if k not in f:
            die("finding #%d is missing '%s'" % (idx, k))
    if f["severity"] not in SEV_ORDER:
        die("finding #%d: bad severity %r" % (idx, f["severity"]))
    if not isinstance(f["line"], int) or f["line"] < 1:
        die("finding #%d: line must be a positive integer" % idx)


def render_inline(f, ref, suggestion_ok):
    verdict = str(f.get("verdict", "")).lower() or "unverified"
    out = ["**%s · %s** — %s" % (SEV_LABEL[f["severity"]], clean(f.get("category", "review")), clean(f["summary"])),
           "", "**Scenario:** " + clean(f["failure_scenario"])]
    if f.get("fix"):
        out += ["", "**Fix:** " + clean(f["fix"])]
    if f.get("host_note"):
        out += ["", "> " + clean(f["host_note"])]
    if suggestion_ok:
        s = f["suggestion"]
        fe = fence_for(s)
        out += ["", "%ssuggestion" % fe, s, fe]
    out += ["", "<sub>OpenClaw review · %s · lenses: %s · ref `%s`</sub>"
            % (verdict, ", ".join(f.get("lenses", [])) or "n/a", ref)]
    return "\n".join(out)


def render_note(f, ref):
    loc = "`%s:%s`" % (f["file"], f["line"])
    line = "- **%s** %s — %s %s" % (SEV_LABEL[f["severity"]], loc, clean(f["summary"]),
                                    "_(%s)_" % clean(f.get("category", "")) if f.get("category") else "")
    line += "\n  - Scenario: " + clean(f["failure_scenario"])
    if f.get("fix"):
        line += "\n  - Fix: " + clean(f["fix"])
    if f.get("suggestion") is not None and isinstance(f.get("suggestion"), str):
        fe = fence_for(f["suggestion"])
        line += "\n  - Replacement for lines %s-%s:\n\n    %s\n    %s\n    %s" % (
            f.get("start_line", f["line"]), f["line"], fe,
            f["suggestion"].replace("\n", "\n    "), fe)
    return line + "\n  <sub>ref `%s`</sub>" % ref


def build_body(meta, counts, notes, stats, skipped_repeat, inline_n):
    head = meta["head"][:7]
    lines = ["## 🔎 OpenClaw review%s" % (" — %s" % stats["level"] if stats.get("level") else ""), "",
             "> Advisory second opinion from an OpenClaw agent team (Grok). Every finding below was "
             "re-checked against the code by a second reviewer (Claude) before posting. "
             "Reviewed snapshot: `%s`. This review never approves or blocks." % head, "",
             "| 🔴 Important | 🟡 Pre-existing | ⚪ Nit |", "|:-:|:-:|:-:|",
             "| %d | %d | %d |" % (counts["important"], counts["pre_existing"], counts["nit"]), ""]
    total = sum(counts.values())
    if total == 0:
        lines += ["No findings survived verification.", ""]
    else:
        lines += ["%d finding(s): %d as inline comment(s)%s." %
                  (total, inline_n, ", %d listed below" % len(notes) if notes else ""), ""]
    if notes:
        lines += ["### Findings not anchored inline", ""] + notes + [""]
    detail = []
    if stats.get("lenses"):
        detail.append("- **Lenses:** " + ", ".join(stats["lenses"]))
    funnel = [(k, stats.get(k)) for k in ("candidates", "agent_confirmed", "kept") if stats.get(k) is not None]
    if funnel:
        detail.append("- **Funnel:** " + " → ".join("%s %s" % (k.replace("_", " "), v) for k, v in funnel))
    for d in stats.get("dropped", []):
        detail.append("- **Dropped:** %s — %s" % (clean(d.get("what", "")), clean(d.get("why", ""))))
    if skipped_repeat:
        detail.append("- **Already posted earlier:** %d finding(s) skipped" % skipped_repeat)
    for n in stats.get("not_covered", []):
        detail.append("- **Not covered:** " + clean(n))
    if not stats.get("not_covered"):
        detail.append("- **Not covered:** nothing was executed; the reviewers saw only this diff and "
                      "the changed files; one model family (Grok) found the issues.")
    lines += ["<details><summary>How this review was produced</summary>", ""] + detail + ["", "</details>", "",
              "<sub>OpenClaw review marker: v1 sha:%s</sub>" % meta["head"]]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bundle", required=True)
    ap.add_argument("--findings", required=True)
    ap.add_argument("--stats")
    ap.add_argument("--out")
    ap.add_argument("--post", choices=["pending", "submit"])
    ap.add_argument("--allow-stale", action="store_true")
    ap.add_argument("--no-dedupe", action="store_true")
    a = ap.parse_args()

    meta_path = os.path.join(a.bundle, "pr-meta.json")
    if not os.path.exists(meta_path):
        die("no pr-meta.json in the bundle: GitHub posting only works for bundles made with --pr")
    meta = json.load(open(meta_path))
    for k in ("owner", "name", "number", "head"):
        if k not in meta:
            die("pr-meta.json lacks '%s'" % k)
    findings = json.load(open(a.findings))
    if not isinstance(findings, list):
        die("--findings must be a JSON array")
    stats = json.load(open(a.stats)) if a.stats else {}
    out = a.out or os.path.join(os.path.dirname(os.path.abspath(a.bundle)), "review-render")
    os.makedirs(out, exist_ok=True)
    repo = "%s/%s" % (meta["owner"], meta["name"])
    num = meta["number"]

    for i, f in enumerate(findings):
        validate(f, i)
    anchors = parse_diff(os.path.join(a.bundle, "diff.patch"))

    # Staleness: findings are tied to meta['head']; warn when the PR has moved on.
    rc, o, _ = gh(["api", "repos/%s/pulls/%s" % (repo, num), "--jq", ".head.sha"])
    live_head = o.strip() if rc == 0 else None
    if live_head and live_head != meta["head"]:
        msg = "PR head moved: reviewed %s, now %s" % (meta["head"][:7], live_head[:7])
        if a.post and not a.allow_stale:
            die(msg + ". Findings may be outdated; re-run the review or pass --allow-stale.")
        print("WARN " + msg)

    # Dedupe against everything already on the PR; fail closed.
    seen = ""
    if not a.no_dedupe:
        for path in ("pulls/%s/comments" % num, "pulls/%s/reviews" % num, "issues/%s/comments" % num):
            rc, o, e = gh(["api", "--paginate", "repos/%s/%s" % (repo, path), "--jq", ".[].body"])
            if rc != 0:
                die("cannot read existing comments (%s): %s\nRefusing to risk duplicates; "
                    "use --no-dedupe to override." % (path, e.strip()[:200]))
            seen += o + "\n"

    findings = sorted(findings, key=lambda f: (SEV_ORDER[f["severity"]], f["file"], f["line"]))
    counts = {"important": 0, "pre_existing": 0, "nit": 0}
    comments, notes, skipped_repeat = [], [], 0
    for f in findings:
        ref = finding_ref(f)
        if "ref `%s`" % ref in seen:
            skipped_repeat += 1
            continue
        counts[f["severity"]] += 1
        amap = anchors.get(f["file"], {})
        start = f.get("start_line") if isinstance(f.get("start_line"), int) else f["line"]
        start = min(start, f["line"])
        rng = range(start, f["line"] + 1)
        anchorable = f["line"] in amap and len(comments) < MAX_INLINE
        sug_ok = (isinstance(f.get("suggestion"), str) and anchorable
                  and all(n in amap for n in rng) and len({amap[n] for n in rng}) == 1)
        if anchorable:
            c = {"path": f["file"], "line": f["line"], "side": "RIGHT",
                 "body": render_inline(f, ref, sug_ok)}
            if sug_ok and start < f["line"]:
                c.update({"start_line": start, "start_side": "RIGHT"})
            comments.append(c)
        else:
            notes.append(render_note(f, ref))

    if not comments and not notes:
        print("NOTHING_TO_POST: no new findings (%d repeat(s) skipped)" % skipped_repeat)
        return

    body = build_body(meta, counts, notes, stats, skipped_repeat, len(comments))
    payload = {"commit_id": meta["head"], "body": body, "comments": comments}
    if a.post == "submit":
        payload["event"] = "COMMENT"
    open(os.path.join(out, "review-body.md"), "w").write(body + "\n")
    json.dump(payload, open(os.path.join(out, "review-payload.json"), "w"), indent=2, ensure_ascii=False)
    print("rendered: inline=%d in_body=%d repeats_skipped=%d out=%s" % (len(comments), len(notes), skipped_repeat, out))

    if not a.post:
        print("DRY_RUN: nothing sent. Re-run with --post pending (or submit) after the user agrees.")
        return

    def send(pl):
        return gh(["api", "repos/%s/pulls/%s/reviews" % (repo, num), "--method", "POST", "--input", "-"],
                  json.dumps(pl))

    rc, o, e = send(payload)
    if rc != 0 and "pending review" in (o + e).lower():
        die("You already have a pending review on this PR. Submit or discard it in the GitHub UI first.")
    if rc != 0:
        # 422 fallback: some comment is not anchorable server-side. Move all to the body, retry once.
        print("WARN inline post failed (%s); retrying with everything in the review body" % (e.strip()[:160]))
        extra = ["- `%s:%s` — %s" % (c["path"], c["line"], c["body"].split("\n")[0]) for c in comments]
        pl = {"commit_id": meta["head"], "body": body + "\n\n### Findings (inline posting failed)\n\n" + "\n".join(extra)}
        if a.post == "submit":
            pl["event"] = "COMMENT"
        rc, o, e = send(pl)
        if rc != 0:
            die("GitHub rejected the review: " + (e or o).strip()[:300])
    try:
        r = json.loads(o)
        print("POSTED state=%s url=%s" % (r.get("state"), r.get("html_url")))
    except Exception:
        print("POSTED (response not JSON)")


if __name__ == "__main__":
    main()
