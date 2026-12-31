---
name: docsync
description: Keep documentation in the right home in any repo (Java, Node.js, TypeScript, Go, Python, Ruby). Root CLAUDE.md stays a bare topic index; module docs sit next to the code; non-code topics go to a knowledge base; function detail becomes compact comments. Edits comments and docs only, proven by a guard. Use when the user types /docsync, or asks to document, update docs or comments, or slim a CLAUDE.md.
---

# docsync

After code is touched, put each piece of knowledge in the one place where it belongs, link
it, and prove that no code changed. Chat in Ukrainian; every file this skill writes (docs,
comments) is English.

## Where knowledge lives

| Home | Holds | How agents find it |
|---|---|---|
| **Root `CLAUDE.md`** (or `AGENTS.md`) | A bare index of topics, plus only super-critical text | It is loaded first; each entry is a keyword |
| **Module doc** (`CLAUDE.md` in the directory that owns the concern: package, service, bounded context, aggregate, DDD element) | What the module does, domain context, module-wide rules, data model, key files, dependencies | Linked from the nearest ancestor doc; auto-loaded when working in that directory |
| **Knowledge base** (default: `docs/<topic>.md` in the repo; or an external wiki the user names) | Topics tied to no single piece of code: technologies and standards, branching strategy, release process, glossary, architecture decisions | Linked from the root index |
| **Function comment** | The non-obvious about one function, 1-3 lines | Sits on the function |

**Root doc rules** (see `references/root-index-template.md`):
- A `## Topics` section where every entry is one line: a keyword, a one-line meaning, a link.
  The keyword is the word an agent would search for (`branching`, `auth`, `billing`), not a title.
- Only **super-critical** text outside the index: what causes real damage or an irreversible
  mistake if missed (for example "never push to main", "run X before every commit"). A few
  lines. Anything an agent can discover by reading the code or following a link is not critical.
- Target at most 60 lines in total. No technology lists, no strategy prose, no module details.
- The root links only top-level areas and cross-cutting topics. A deeper module is linked from
  its parent's doc (`Key Files` / `Related Modules`), so the root stays short.

**This model is the default for every run, in every project.** Do not ask which layout to use,
and do not fall back to another one. Deviate only when the user's invocation says so
explicitly (for example "keep the technologies list in the root", or `--kb <other place>`),
and then only for that run. A bare `/docsync` always means: root = index, module docs next to
the code, non-code topics in the knowledge base, function detail in comments.

Usage: `/docsync [--dry-run] [--base <ref>] [--kb <dir|url>] [paths...]` and
`/docsync root [--kb <dir|url>]` (slim an existing root doc, see Root mode).
- no paths: the files changed in the working tree (`git status`), or `<ref>...HEAD` with `--base`;
- `--dry-run`: print the plan (docs to touch, functions to comment, blocks to relocate, index
  entries to add) and change nothing;
- `--kb`: where non-code topics live (default `docs/`).

References (read when needed, not up front): `references/comment-conventions.md`,
`references/module-doc-template.md`, `references/root-index-template.md`. Guard:
`~/dotfiles/claude/skills/docsync/scripts/docsync-guard.py`.

## Hard rules

1. **Comments and docs only. Never change code.** No edits to bodies, signatures, imports,
   formatting, names, tests. If accurate docs seem to need a code change, document the code
   as it stands and tell the user.
2. **Relocate before you delete.** A block leaves a doc only after its content is written in
   its new home (a function comment, a module doc, a knowledge-base file) and linked. Cannot
   place it: it stays. A block that only restates the code is not knowledge: drop it.
3. **No ticket numbers, no change history** in comments or docs (`ABC-123`, `#456`, "fixed",
   "added for", "previously"). State current behavior. History lives in git and the tracker.
4. **No `## Change Log`.** Delete one if present, after relocating any knowledge in it.
5. **Root doc: edit only the `## Topics` index.** Add, update or remove entry lines, each
   with a link whose target exists. Never rewrite its other text, except in Root mode and
   only after the user approves the plan.
6. **Default to no comment.** Comment only a non-obvious rule, gotcha, cross-layer contract,
   ordering or silent-failure hazard, or the domain meaning of a value. Do not narrate
   self-evident code.
7. **Idempotent.** Re-running on the same change adds no new comment, no duplicate index
   entry, no churn.
8. **Do not commit or push.** The caller owns that.

## Steps

1. **Scope.** List changed files (`git status --porcelain`, or `git diff --name-only <ref>...HEAD`).
   Skip generated code, vendored dirs, lockfiles, minified or build output, snapshots, tests
   (comment test code only when asked).
2. **Snapshot first.** Before any edit:
   `python3 -I ~/dotfiles/claude/skills/docsync/scripts/docsync-guard.py snapshot <repo> <scratch>/docsync-snap`
   (the snapshot dir must not exist yet). Later edits are judged against it, so the user's own
   uncommitted code changes do not count against you.
3. **Read** every changed file and the code around it. Note which functions were touched.
   **Check the root doc against the model**: is it over 60 lines, or does it hold prose other
   than a short critical block and the `## Topics` index (technology lists, branching strategy,
   module details)? If yes, do not rewrite it silently: run the Root mode plan (show the
   per-section table, wait for an explicit yes), and continue the module-level work either way.
   A root doc that already conforms needs no mention.
4. **Pick the module doc directory**: the most specific directory containing all changed files;
   sibling directories go to their common parent; unrelated areas get one doc each. An existing
   doc: read it in full first, then update in place. Use `CLAUDE.md`; if the directory has an
   `AGENTS.md` and no `CLAUDE.md`, use that.
5. **Comment functions** (read `references/comment-conventions.md` for the language). Consider
   (a) every function in the changed files and (b) every function whose detail you relocate in
   step 6. Apply rule 6. Check the project's lint config before adding tags (ESLint `jsdoc` or
   `valid-jsdoc`, Checkstyle/doclint, pydocstyle, RuboCop): where tags are mandatory, tag fully
   or write a plain comment. Match the file's existing style first.
6. **Slim and place the doc content.** Read the whole target doc, section by section. For each
   block decide its home:
   - about one function: distill to a compact comment on that function, delete the block;
   - module-wide and code-bound: stays in this module doc (lean template);
   - not tied to this code (a technology choice, branching strategy, release process, glossary):
     move to the knowledge base as one file per topic (`<kb>/<topic>.md`, default `docs/`),
     delete the block here, leave a link; never leave such a topic in a module doc or the root;
   - belongs to a different module: move it to that module's doc and link;
   - function or topic home not found: leave the block.
   Then delete the Change Log and ticket references, fold in what this change adds, set
   `Last Updated`, and use relative paths only.
7. **Link it.** Every new or moved doc gets exactly one inbound link from the nearest ancestor:
   the parent module doc's `Key Files`/`Related Modules`, or, for a top-level area or a
   cross-cutting topic, a new entry in the root `## Topics` index
   (`- **keyword** - one-line meaning ([path](path))`). Never add prose to the root.
8. **Guard.** `python3 -I .../docsync-guard.py check <repo> <scratch>/docsync-snap`
   - `GUARD PASSED`: continue.
   - `FAIL ... CODE CHANGED`: revert that file's code (keep only the comment) and re-run.
     Never explain the failure away.
   - `FAIL ... text outside the '## Topics' index changed`: undo the root edit that is not an
     index line.
   - `FAIL ... index link target does not exist`: create the doc or fix the link.
   - `FAIL ... UNVERIFIED`: a file type the guard cannot parse changed. Revert it, or use
     `--allow-unverified` only after telling the user which files are unchecked.
   - Read the `WARN` lines (ticket-like references, leftover Change Log, doc over 220 lines,
     root over 60 lines) and fix them.
9. **Report** in Ukrainian. Completion gate, answer with evidence:
   - Did you add or verify a comment on every function in the changed files? (which, and which
     you deliberately skipped as self-evident)
   - Did you read the entire target doc and place every block? List each as
     `doc block -> new home (file:function, module doc, or knowledge-base file)`, and any block
     left because its home was not found.
   - Is the Change Log gone and are ticket numbers gone from everything touched?
   - Which index entries did you add or change in the root doc, and does every link resolve?
   - Doc sizes `before -> after` (module doc and root) and the guard result. If the guard was
     not run or failed, say so; the task is not finished.

## Root mode (`/docsync root`)

Slim an existing root doc into an index. This rewrites the user's top-level file, so:
1. Read the whole root doc and every doc it already links. Snapshot it (step 2).
2. Classify each section as **keep** (super-critical, a few lines), **move to a module doc**,
   **move to the knowledge base**, or **drop** (stale, duplicate, or discoverable from code).
   Show the user this plan as a table with sizes and the destination of every section, and
   wait for an explicit yes. Do not edit before that.
3. Execute: write each moved block to its new home first, then replace it in the root with one
   `## Topics` entry. Keep the critical text under its own heading.
4. Run the guard with `--allow-root-doc` (the root is rewritten on purpose), then report the
   before and after sizes and the full mapping `section -> destination`. Nothing is deleted
   without a destination, and a section whose destination is unclear stays.

## Notes

- Large modules: work directory by directory; one doc per directory.
- Guard coverage. Exact parse: Python (AST), Ruby (Ripper, needs `ruby`), TOML (`tomllib`),
  YAML (PyYAML when installed). Careful but heuristic scanner: Java, Kotlin, Scala, C, C++, C#,
  JavaScript, TypeScript, Go, SQL, shell, HCL/Terraform, and YAML without PyYAML (`.jsx`/`.tsx`
  text nodes can fool it). Dockerfile and Makefile: only whole-line `#` comments count; an
  inline `# ...` is code. Reported UNVERIFIED (fails unless `--allow-unverified`): heredocs,
  C++ raw strings, C# verbatim strings, multi-line YAML quoted scalars, and every other file
  type (JSON, Rust, PHP, Swift, ...). Directive comments (shebang, `//go:...`, `# type:`,
  `# noqa`, `# frozen_string_literal`, `// @ts-...`, `eslint-disable`, `# shellcheck`,
  `# syntax=`) are semantic: changing one fails the guard. Whitespace-only edits in code are
  tolerated by the scanner types but are still forbidden by rule 1.
- Already committed changes (a PR, or a docs commit): `python3 -I .../docsync-guard.py
  check-range <repo> <base> [<head>]` compares the merge-base with the head. The working-tree
  `check` sees nothing once everything is committed.
- The guard proves "no code change" and "root edits are index-only", not that docs are true.
  Re-read each comment and doc against the code it describes.
- Self-test: `python3 -I ~/dotfiles/claude/skills/docsync/scripts/docsync-guard.py selftest`.
