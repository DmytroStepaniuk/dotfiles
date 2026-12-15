# Git

Read this before a git task (branch, rebase, merge, conflict, commit, push, submodule, worktree) and before any investigation in a repo that has `.gitmodules`.

## Feature branches

A feature branch is the branch that holds the solution.

To update a feature branch with its target, rebase the feature branch onto the target. Never merge the target into the feature branch (`git merge <target>`), including to resolve conflicts.

```bash
git fetch origin
git rebase <target>
```

Conflict during that rebase: resolve it on the feature branch, then `git rebase --continue`. Do not abort the rebase in order to merge the target in.

Rebase rewrites the feature branch. If that branch is already on the remote, update it with `git push --force-with-lease` only after the user confirms.

If rebase is unsafe — others have based work on this branch, or the user said not to rewrite history — stop and ask. Do not merge the target in as a fallback.

Merging the feature branch into the target (the pull request) is a separate step. This rule does not change how the target accepts the feature branch.

## Submodules and worktrees

Worktrees do not inherit initialized submodules: a fresh worktree has empty submodule directories. `SessionStart` hook (`~/dotfiles/claude/hooks/submodule-status.sh`) reports state at session start; never initializes anything.

**Step 0 — before ANY investigation** in a repo with `.gitmodules` (including read-only work: reading files, grep, `git log`, answering code questions), ensure the submodules the task needs are initialized. Empty submodule directories mean "not initialized", never "no code there". Do not conclude a file, symbol, or branch is missing until this check ran.

- Init only what the task needs, by explicit path: `git submodule update --init <path>`. Never run `update --init` without a path, never init everything "just in case". If unclear which submodules are needed, ask.
- Bare `update --init` on already-initialized submodules resets them to the superproject's recorded SHA, detaching HEAD from the branch.
- Init puts the submodule on the recorded SHA, not necessarily the branch the task needs. After init, check the branch: follow the project's CLAUDE.md / `.claude/rules` if they define submodule branch rules; if none, leave the recorded SHA and tell the user. Never guess the branch.
- Init in the current worktree; never reach into a sibling checkout to work around empty submodules.
