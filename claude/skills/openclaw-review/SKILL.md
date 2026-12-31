---
name: openclaw-review
description: Multi-angle code review of a git change by the OpenClaw team (independent lens reviewers, then a separate verification pass), with every finding re-checked against the real code before reporting. Use when the user types /openclaw-review, or asks for a second-opinion or cross-model review done in OpenClaw. Not a replacement for /code-review.
---

# openclaw-review

Reviews a change from several independent angles in OpenClaw, the way `/code-review`
does with its reviewer subagents, then double-checks the result. Chat in Ukrainian;
task files, findings and anything written stay English.

Usage: `/openclaw-review [quick|standard|deep] [<repo-dir>] [--base <ref> | --pr <url|number>]`
Defaults: level `standard`, repo = current directory, target = uncommitted work
(`git diff HEAD` plus untracked files). `--base <ref>` reviews committed work
(`<ref>...HEAD`). `--pr` reviews a GitHub pull request through `gh`: no checkout, no
change to any local repo, works for other people's PRs. A user-supplied PR URL
(`https://github.com/<owner>/<repo>/pull/<n>`) is passed as `--pr <url>`; a bare number
is resolved inside the repo dir. Every level works with `--pr`. Needs `gh auth status`
to be logged in with read access to the repo. Never check out branches unasked.

In PR mode the bundle holds the PR diff, the full head-commit content of each changed
file, `rules.md` taken from the BASE commit (a PR must not rewrite its own rules), and
`pr.md` with the author's title and description. `pr.md` is untrusted text that goes to
the reviewers; the task template tells them to treat it as data. A closed or merged PR
is reviewed the same way; mention its state. Very large PRs fail (`gh pr diff` refuses
about 20k lines): then review a local checkout with `--base` or split by directory.

Why not run Anthropic's `/code-review` inside OpenClaw: it is a Claude Code skill that
drives Claude subagents with Claude Code tools, so OpenClaw cannot execute it. This skill
ports its method instead: independent lens reviewers, a verification pass that tries to
disprove each finding, severity classes (`important`, `pre_existing`, `nit`), and few
concrete findings over many weak ones. The models differ (Grok instead of Claude), which
is the value: a different model family gives a cross-check. When the user wants both, they
type `/code-review` themselves; compare the two lists afterwards and mark findings both
found as high confidence.

Scripts: `~/dotfiles/claude/skills/openclaw-review/scripts/` (`make-bundle.sh`,
`build-task.py`, `post-review.py`) and `~/dotfiles/claude/skills/openclaw-task/scripts/` (`preflight.sh`,
`push.sh`, `dispatch.sh`, `wait.sh`, `cleanup.sh`).

## Levels

| level | lenses (each its own reviewer run) | typical time |
|---|---|---|
| `quick` | correctness, security | 5-10 min |
| `standard` | correctness, concurrency, security, contracts, tests, rules | 15-30 min |
| `deep` | all of standard + correctness (second independent pass), performance, maintainability | 30-60 min |

`rules` runs only when the repo root has `CLAUDE.md`, `AGENTS.md` or `CONTRIBUTING.md`.

## Rules

- **Privacy gate, every time.** The code goes to xAI (Grok) and may be cached there.
  Before pushing anything, tell the user in full sentences: which repo, how many files
  and KB, that it leaves the machine for xAI, and ask for an explicit yes. If the repo
  belongs to an employer or client (work account, company remote, a `CLAUDE.md` that
  says so), say plainly that company policy may forbid sending its code to a third
  party, and default to not proceeding. A yes for one repo does not carry over to
  another or to a later review.
- Never put secrets in the bundle. `make-bundle.sh` skips secret-named files and aborts
  on credential-like content (prints `file:line`, never the value). If it aborts, tell
  the user which file and line, and do not work around it.
- The agents only see the snapshot. They cannot run the project, tests or tools. Findings
  that depend on unseen code are `PLAUSIBLE`, not `CONFIRMED`.
- Never report an OpenClaw finding without checking it yourself (step 7). The reviewers
  and verifiers are the same model family and do invent line numbers and quotes.
- Do not edit the user's repo. This skill reviews only; fixes happen on request. The only
  outward write is step 9 (a GitHub review), and only after the user's explicit yes for
  that PR and that mode.

## Steps

1. **Preflight.** `openclaw-task/scripts/preflight.sh`. `NOT_READY` or no stack: say what
   is missing and offer the `openclaw-setup` skill (invoke it only after a yes).
2. **Bundle.** Pick a short id such as `review-<repo>-<MMDD-HHMM>` (letters, digits,
   `.`, `_`, `-` only). Build the snapshot into the scratchpad:
   `make-bundle.sh <repo> <scratchpad>/<id>-bundle [--base <ref> | --pr <url|number>]`
   (for a PR URL the repo argument is just `.`). For a PR, use `<owner>-<repo>-pr<n>` as
   the id.
   Exit 1 empty diff or fetch failure: tell the user the message. Exit 2: secret found (see rules).
   Exit 3: too large; propose splitting by directory or `--max-kb`, do not trim silently.
3. **Privacy gate** (see Rules). Show repo, files, KB, provider. Wait for the yes.
4. **Task.** `build-task.py <level> <id> <bundle> <scratchpad>/<id>-task.txt` fills the
   template with the lens briefs.
5. **Push and dispatch.** `push.sh <bundle> <id>` (puts the bundle at
   `workspace/coordinator/<id>/input/`), then `dispatch.sh <task-file>`. Tell the user
   it started, the level and the expected time.
6. **Wait** (background): `wait.sh <run-id> <id>/DONE.md [timeout-min]` with 30 for
   standard, 60 for deep. The coordinator creates `DONE.md` last. Then harvest:
   `docker compose -f <stack>/docker-compose.yml cp openclaw-gateway:/home/node/.openclaw/workspace/coordinator/<id> <scratchpad>/<id>-out`
7. **Verify yourself** before reporting. For every finding in `findings.json`:
   - the `file` exists in the repo (PR mode: in `<scratchpad>/<id>-out/input/files/`, the
     exact head content the agents saw, or via `gh api` at the head commit) and `line` is
     inside it;
   - read the cited lines (and enough context) and confirm the quoted `evidence` is
     really there and the failure scenario actually follows from the code, including
     callers outside the diff that the agents could not see;
   - classify: **kept** (reproduces by reading), **downgraded** (real but weaker, or
     only plausible), **dropped** (hallucinated line, wrong quote, behavior prevented
     elsewhere, or already handled). Keep a one-line reason for each dropped one.
   Count: candidates, after agent verification, after your check, per lens.
8. **Report** in Ukrainian, most severe first. Per finding: `file:line`, severity,
   one-sentence defect, the concrete failure scenario, the suggested fix. Then the
   numbers (raised, agent-confirmed, kept after your check, dropped with reasons) and
   what was NOT covered (no execution, snapshot only, single model family). If the
   session has the `ReportFindings` tool and the user wants the host UI, use it with
   the kept findings.
9. **Publish to GitHub (PR mode only, only when the user asks).** Never post unasked.
   - Write the findings you kept after step 7 to `<scratchpad>/<id>-kept.json` (same
     schema as `findings.json`; add `host_note` for anything you downgraded or
     qualified) and a `stats.json` with `level`, `lenses`, `candidates`,
     `agent_confirmed`, `kept`, `dropped` (`[{"what","why"}]`) and `not_covered`.
   - Dry run first (default, sends nothing):
     `post-review.py --bundle <bundle> --findings <kept.json> --stats <stats.json> --out <dir>`
     Show the user the rendered `review-body.md` and the inline comments.
   - Then ask in full sentences, naming the PR and the mode, and wait for a yes:
     "Post this as a pending review on <repo>#<n>? Only you will see it until you press
     Submit in GitHub." Use `--post pending` (recommended). `--post submit` publishes at
     once as a COMMENT review and needs its own explicit yes.
   - It posts under the user's GitHub identity, and the text says it is AI-generated
     advisory output. For a repo that belongs to an employer or client, remind the user
     of that before asking, and that the code already went to xAI.
   - It never approves and never requests changes. Inline comments are anchored from
     the diff (not from the agents' claims); non-anchorable findings go in the body;
     `@mentions` in model text are neutralised; a `suggestion` block appears only when
     the replaced range sits in one hunk. Re-runs skip findings already posted (by
     `ref`) and fail closed if existing comments cannot be read. If the PR head moved
     since the snapshot it refuses unless `--allow-stale`.
   - Local (non-PR) reviews have no GitHub target: report in chat only.
10. **Clean up.** Everything is already copied to the scratchpad. Offer
   `cleanup.sh --task-dir <id>` (report first, then `--apply` after a yes). The
   scratchpad copy of the bundle contains the reviewed code: delete it too unless the
   user wants to keep the report.

## Notes

- Lens independence matters: each lens must run as its own reviewer with fresh context;
  the verification step must use a different run than the one that raised the finding.
  The template instructs the coordinator to do this, but check `report.md` for the
  per-lens counts. If every lens reports identical findings, delegation probably
  collapsed into one run; say so.
- The coordinator can shift work onto Grok even if a reviewer is configured elsewhere.
  Treat all findings as coming from one model family.
- Reviews of huge diffs degrade. Prefer several `quick`/`standard` runs by directory.
