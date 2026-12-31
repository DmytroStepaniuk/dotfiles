---
name: docsync
description: Keep module docs (a slim CLAUDE.md next to the code) and function comments in sync with code changes, in any repo; Java, Node.js, TypeScript, Go, Python, Ruby. Moves function-level detail from docs into comments, edits comments only, and proves it with a guard. Use when the user types /docsync, or asks to document, update docs or comments after a change.
---

# docsync

After code is touched, update the documentation in its two homes and prove that no code
changed:

1. **Module doc**: a lean `CLAUDE.md` in the directory of the code. It orients a reader in
   under two minutes (target 150-200 lines, hard warning at 220): what the module does,
   domain context, module-wide rules, data model, key files, dependencies.
2. **Function comment**: what the code cannot say for itself, in 1-3 lines, in the
   language's real doc-comment convention.

The unit of documentation is the module, not the ticket. Chat in Ukrainian; every file
this skill writes (docs, comments) is English.

Usage: `/docsync [--dry-run] [--base <ref>] [paths...]`
- no paths: the files changed in the working tree (`git status`), or `<ref>...HEAD` with `--base`;
- `--dry-run`: print the plan (docs to touch, functions to comment, blocks to relocate) and
  change nothing.

References (read when needed, not up front):
- `references/comment-conventions.md`: per-language comment rules, lint hazards.
- `references/module-doc-template.md`: the lean doc template.
- Guard: `~/dotfiles/claude/skills/docsync/scripts/docsync-guard.py`.

## Hard rules

1. **Comments and module docs only. Never change code.** No edits to bodies, signatures,
   imports, formatting, names, tests. If accurate docs seem to need a code change, document
   the code as it stands and tell the user.
2. **Relocate before you delete.** A block leaves the doc only after its kernel is written as
   a comment on the function it describes. Cannot locate the function: the block stays. A
   block that only restates the code is not knowledge: drop it, no comment.
3. **No ticket numbers, no change history** in comments or docs (`ABC-123`, `#456`, "fixed",
   "added for", "previously"). State current behavior. History lives in git and the tracker.
4. **No `## Change Log`.** Delete one if present, after relocating any knowledge in it.
5. **Never edit the repo-root `CLAUDE.md` / `AGENTS.md`**: that is project setup. Module docs
   live below the root. Changed files directly at the root: put the doc in the nearest
   sensible subdirectory only if one exists, otherwise ask.
6. **Default to no comment.** Comment only a non-obvious rule, gotcha, cross-layer contract,
   ordering or silent-failure hazard, or the domain meaning of a value. Do not narrate
   self-evident code: that moves the bloat from the doc into the source.
7. **Idempotent.** Re-running on the same change adds no new comment and no churn.
8. **Do not commit or push.** The caller owns that.

## Steps

1. **Scope.** List changed files (`git status --porcelain`, or `git diff --name-only <ref>...HEAD`).
   Skip: generated code, vendored dirs, lockfiles, minified or build output, snapshots, and
   tests (comment test code only when asked). Skip unsupported types for comments.
2. **Snapshot first.** Before any edit:
   `python3 -I ~/dotfiles/claude/skills/docsync/scripts/docsync-guard.py snapshot <repo> <scratch>/docsync-snap`
   (the scratch directory comes from the session; the snapshot must not exist yet). Your later
   edits are judged against it, so the user's own uncommitted code changes do not count against you.
3. **Read** every changed file and the code around it. Note which functions were touched.
4. **Pick the target directory**: the most specific directory containing all changed files;
   files in sibling directories go to their common parent; unrelated areas get one doc each.
   An existing doc: read it in full first, then update in place. Use `CLAUDE.md`; if the
   directory already has an `AGENTS.md` and no `CLAUDE.md`, use that.
5. **Comment functions** (read `references/comment-conventions.md` for the language).
   Consider (a) every function in the changed files, and (b) every function whose detail you
   relocate out of the doc in step 6. Apply rule 6. Use the language's real doc convention so
   tools can parse it. Before adding tags, check the project's lint config (ESLint `jsdoc`
   or `valid-jsdoc`, Checkstyle/doclint, golint/staticcheck, pydocstyle, RuboCop): where a
   rule demands complete tags, tag fully or write a plain comment, never a half-tagged block.
   Match an existing style in the file or project before introducing another.
6. **Slim and reconcile the doc.** Read the whole target doc, section by section:
   a. For every block of function-level detail (a method walkthrough, algorithm, per-function
      edge cases): locate the function (grep the module), distill the block to its
      non-obvious kernel as a compact comment on that function, then delete the block.
      Not located: leave the block.
   b. Delete the Change Log and every ticket reference (keep the sentence, drop the number).
   c. Fold in what this change adds: a data-model row, a key-files entry, a module-wide rule,
      a dependency. Use `references/module-doc-template.md` for a new doc.
   d. Set `Last Updated` to today. Relative paths only, never absolute or machine-local ones.
7. **Guard.** `python3 -I .../docsync-guard.py check <repo> <scratch>/docsync-snap`
   - `GUARD PASSED`: continue.
   - `FAIL ... CODE CHANGED`: revert your edit to that file's code (keep only the comment),
     run the guard again. Never explain the failure away.
   - `FAIL ... UNVERIFIED`: a file type the guard cannot parse changed. Revert it, or run
     with `--allow-unverified` only after telling the user which files are unchecked.
   - Read the `WARN` lines (ticket-like references, leftover Change Log, doc over 220 lines)
     and fix them.
8. **Report** in Ukrainian. This is the completion gate; answer with evidence:
   - Did you add or verify a comment on every function in the changed files? (which, and
     which you deliberately skipped as self-evident)
   - Did you read the entire target doc and relocate every locatable function-level block?
     List each as `doc block -> file:function`, and any block left because its function was
     not found.
   - Is the Change Log gone and are ticket numbers gone from everything touched?
   - Doc size `before -> after` lines, and the guard result. If the guard was not run or
     failed, say so; the task is not finished.

## Notes

- Large modules: work directory by directory; one doc per directory.
- Guard coverage: Java, JavaScript, TypeScript, Go use a careful heuristic scanner (strings,
  templates, regex literals; `.jsx`/`.tsx` text nodes can fool it). Python is exact (AST).
  Ruby is exact when `ruby` is installed, heuristic otherwise. Whitespace-only edits in code
  are tolerated by the guard but are still forbidden by rule 1.
- The guard proves "no code change", not that the comments are true. Re-read each comment
  against the code it describes.
- Self-test of the guard: `python3 -I ~/dotfiles/claude/skills/docsync/scripts/docsync-guard.py selftest`.
