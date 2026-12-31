#!/usr/bin/env python3
"""Fill the review task template for a given level.

Usage: build-task.py <level: quick|standard|deep> <workspace-dir-name> <bundle-dir> <out-file>

<workspace-dir-name> is the folder inside the coordinator workspace that will hold
`input/` (the bundle) and all outputs. <bundle-dir> is the host bundle, used only to
decide whether the `rules` lens applies (rules.md non-empty).
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(HERE, "..", "templates", "review-task.md")

LENSES = {
    "correctness": "Logic errors: wrong conditions, off-by-one, null/nil/undefined handling, error paths that swallow or mishandle errors, empty/max/unicode/time-zone edge cases, wrong ordering or state, misuse of an API or library, behavior that differs from what the code or its comments claim.",
    "correctness-2": "Same brief as `correctness`, but work independently and start from the bottom of the diff upward. Do not assume the first reviewer looked at anything.",
    "concurrency": "Data races, deadlocks, goroutine/promise/task leaks, unclosed resources (files, connections, response bodies), missing cancellation or timeouts, transaction boundaries, retries that are not idempotent, shared mutable state, ordering assumptions across async calls.",
    "security": "Injection (SQL, shell, template, header), missing or wrong authn/authz checks, secrets or PII in code or logs, unsafe deserialization, SSRF, path traversal, crypto misuse, unvalidated input crossing a trust boundary, risky dependency or permission changes.",
    "contracts": "Breaking changes to public APIs, schemas, migrations, config or env vars, event or message formats; callers or consumers that are NOT updated in this diff; serialization or versioning mismatches; backward-compat of data already stored.",
    "tests": "Changed behavior with no test; tests that cannot fail (assert nothing, mock the thing under test); flaky constructs (sleep, real clock, shared state, ordering); missing edge cases for the new branches; tests that pass for the wrong reason.",
    "rules": "Violations of the repository rules in `input/rules.md`. Quote the exact rule text for each finding. If a rule is ambiguous for this change, do not report it.",
    "performance": "N+1 queries or calls, unbounded growth (memory, queue, cache), accidental quadratic work, allocations or I/O in hot paths, missing index implied by a new query in the diff, blocking calls on async paths, large payloads.",
    "maintainability": "ONLY when it causes concrete harm: code that duplicates an existing helper visible in the input, dead or unreachable code introduced by this change, misleading names or comments that contradict behavior. Severity is nit unless it hides a bug.",
}

LEVELS = {
    "quick": ["correctness", "security"],
    "standard": ["correctness", "concurrency", "security", "contracts", "tests", "rules"],
    "deep": ["correctness", "correctness-2", "concurrency", "security", "contracts",
             "tests", "rules", "performance", "maintainability"],
}


def main():
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    level, wsdir, bundle, out = sys.argv[1:]
    if level not in LEVELS:
        sys.exit("level must be one of: " + ", ".join(LEVELS))
    if not re.fullmatch(r"[A-Za-z0-9._-]+", wsdir):
        sys.exit("unsafe workspace dir name")

    lens_ids = list(LEVELS[level])
    rules = os.path.join(bundle, "rules.md")
    if "rules" in lens_ids and (not os.path.exists(rules) or os.path.getsize(rules) == 0):
        lens_ids.remove("rules")

    with open(TEMPLATE, encoding="utf-8") as f:
        text = f.read()
    lens_list = "\n".join("- `%s`" % i for i in lens_ids)
    briefs = "\n\n".join("`%s`: %s" % (i, LENSES[i]) for i in lens_ids)
    text = (text.replace("__DIR__", wsdir)
                .replace("__LEVEL__", level)
                .replace("__LENSES__", lens_list)
                .replace("__LENS_BRIEFS__", briefs))
    with open(out, "w", encoding="utf-8") as f:
        f.write(text)
    print("lenses=" + ",".join(lens_ids))


if __name__ == "__main__":
    main()
