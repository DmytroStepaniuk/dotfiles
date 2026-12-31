---
name: openclaw-task
description: Delegate a task to the OpenClaw coordinator (multi-agent team in Docker), wait for it, copy the result out, verify it, and clean up so the container does not keep growing. Use when the user types /openclaw-task, asks to give OpenClaw/the coordinator a task, or asks to clean up or shrink the OpenClaw container.
---

# openclaw-task

Run a task through the OpenClaw coordinator end to end: preflight, dispatch, wait,
harvest, verify, clean up. Chat in Ukrainian; task files and results stay English.

Scripts: `~/dotfiles/claude/skills/openclaw-task/scripts/`
(`preflight.sh`, `push.sh`, `dispatch.sh`, `wait.sh`, `cleanup.sh`, shared `_lib.sh`). They find the
stack through the Docker label of the `openclaw-gateway` service; set
`OPENCLAW_STACK_DIR` to override.

Usage: `/openclaw-task <what to do>`, or `/openclaw-task cleanup` for cleanup only.

## Rules

- Anything sent to agents on Grok leaves the machine for xAI. Before dispatching a
  task that includes private, work or client material (code from a work account, a
  vacancy with company details, customer data), name the provider and the material in
  plain words and get a yes. Public or user-authored generic content needs no extra
  ask once the user requested the task.
- Never delete volumes, Ollama models, sessions or Docker objects outside this stack
  without an explicit yes naming what goes. `cleanup.sh` only reports those.
- Cleanup removes only what is already copied out. Check the copy before `--apply`.
- Do not trust the team's own review. The reviewer is also Grok. Measure and spot-check
  the result yourself, and say what was and was not verified.

## Steps

1. **Preflight.** Run `scripts/preflight.sh`.
   - `READY`: continue.
   - `NOT_READY` or no stack: tell the user, in full sentences, what is missing, and
     offer to run the `openclaw-setup` skill. On a yes, invoke it with the Skill tool,
     then return to step 2. Do not build the stack by hand here.
2. **Write the task file** to the scratchpad (or a temp file), in English. A good task:
   - states the deliverable and its exact output folder inside the coordinator
     workspace (for example `my-task/`), and one final file the coordinator creates
     last (for example `my-task/DONE.md`), used as the completion marker;
   - lists hard acceptance rules and asks the team to verify them with a script and
     report real numbers;
   - tells it to delegate: researcher for facts and sources, writer for drafts,
     reviewer for checking; the coordinator merges;
   - names inputs it needs. The container sees only its volumes, not the host
     filesystem: copy needed inputs in first (see Inputs).
3. **Inputs.** `scripts/push.sh <host-dir> <name> [subdir=input]` copies a host
   directory into `workspace/coordinator/<name>/<subdir>/` as a snapshot (no macOS
   `._*` files, refuses to overwrite). The agents never touch the host copy. Put the
   task's outputs under the same `<name>/`.
4. **Dispatch.** `scripts/dispatch.sh <task-file>` prints `run_id=...` and returns at
   once. Tell the user it started and roughly how long (multi-agent runs take
   10-40 min).
5. **Wait.** `scripts/wait.sh <run-id> <marker-file> [timeout-min]` in the background
   (run_in_background), so the user is not blocked. Results: `DONE`, `FAILED` (shows the
   CLI tail), `TIMEOUT`. A CLI error `terminal delivery` with files present is not a
   failure. On `FAILED` or `TIMEOUT`, look at `sessions --all-agents --json`, report
   the facts, and ask before retrying.
6. **Harvest.** Copy the folder to the host project:
   `docker compose -f <stack>/docker-compose.yml cp openclaw-gateway:/home/node/.openclaw/workspace/coordinator/<name> <dest>`
   Confirm the file count and sizes match.
7. **Verify** the deliverable yourself against the task's acceptance rules with a
   script or direct reading (counts, schema, length bias, duplicates, broken links,
   whether code runs). Report real numbers, not the team's claims. If rules are
   violated, send a narrow follow-up task (list only the failing items) instead of
   redoing everything.
8. **Clean up.** Report first, then ask:
   `scripts/cleanup.sh --task-dir <name>` (report only). Show the user the
   candidates and sizes. After a yes: add `--apply`. Typical leftovers: the finished
   task folder in the coordinator workspace, agent downloads in the container `/tmp`
   (SDK tarballs, scratch extracts, run files), old logs. Use `--tmp-hours 0` only
   when no run is active (the script refuses while sessions were active in the last
   2 minutes).
9. **Report** in Ukrainian: where the result is, what was verified and the numbers,
   what was not verified, what cleanup removed, remaining sizes.

## Cleanup only (`/openclaw-task cleanup`)

Run `scripts/cleanup.sh` with no options (report only) and show sizes. The biggest
items are normally: Ollama model volume (about 5.5 GB for `gemma4:e4b`, report only),
container `/tmp`, agent session stores under `~/.openclaw/agents`, the coordinator
workspace. Offer concrete options with numbers and let the user pick. Session
deletion is separate and needs a yes plus a `sessions delete --dry-run` preview first
(`sessions cleanup --enforce` needs the gateway stopped). Docker-wide reclaimable
space belongs to other projects: show it, do not prune it.

## Notes

- Dispatch runs in the background inside the container: `agent --agent coordinator
  --message-file <file> --json`. Output goes to `/tmp/<run-id>.out`.
- The coordinator workspace is `/home/node/.openclaw/workspace/coordinator/`.
- Delegation often shifts writer work to Grok even if the writer is set to Ollama.
- Rebalancing or rewriting by a second pass changes more text than asked. Diff the
  before and after, and check that unchanged answers stayed unchanged.
