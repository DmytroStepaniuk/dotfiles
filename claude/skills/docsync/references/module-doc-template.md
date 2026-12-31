# Lean module doc template

Use for a new `CLAUDE.md` in the directory of the code it describes. Keep it orientation-only:
a reader should be oriented in under two minutes (target 150-200 lines). Function mechanics
belong in comments on the functions, not here.

```markdown
# <Module or directory name>

**Repo**: <repository name>
**Last Updated**: YYYY-MM-DD

---

## What This Module Does

<Plain language: the job this module does, who or what depends on it, and why it exists.
A few sentences.>

## Domain Context

<Terms a newcomer needs, defined for this codebase:
- Term: definition>

## Key Rules

<Only rules that span the whole module: "if X then Y" that no single function owns.
A rule that belongs to one function goes on that function as a comment.>

## Data Model

<Key tables, types or fields and what they mean in plain terms.>

## Key Files

<A short index, one line each. A pointer, not a walkthrough.>
- `path/to/file` - what it is responsible for

## Related Modules / Dependencies

<Other modules, services or repos this integrates with, and the contract between them.>
```

Optional: a small ASCII data-flow diagram when it helps module-level orientation.

Rules for the doc:
- Relative paths only, never absolute or machine-local ones.
- No change log, no ticket numbers, no bug-fix narrative: it records the current state.
- Project-specific domain vocabulary comes from the project's own root `CLAUDE.md` (read it for
  context; docsync edits only its `## Topics` index, never its other text).
- Link this doc from the nearest ancestor doc: the parent module doc's `Key Files` or
  `Related Modules`, or the root `## Topics` index for a top-level area. An unlinked doc is
  invisible to agents.
- Topics tied to no single piece of code (technology choices, branching strategy, release
  process, glossary) do not belong here: put them in the knowledge base and link them.
- Do not add sections to hold function walkthroughs. If the doc grows past about 200 lines,
  relocate function-level detail into comments or split the module.
