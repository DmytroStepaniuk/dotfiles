# Root doc as a topic index

The repo-root `CLAUDE.md` (or `AGENTS.md`) is loaded into every session, so every line costs
attention on every task. Keep it a map: topics an agent can follow, plus a few lines that must
never be missed.

```markdown
# <Project name>

<One line: what this repo is.>

## Critical

- Never push to `main`; work on a feature branch.
- Run `<command>` before every commit.

## Topics

- **branching** - branch naming, rebase-only flow, release branches ([docs/branching.md](docs/branching.md))
- **technologies** - languages, frameworks and versions in use, and why ([docs/technologies.md](docs/technologies.md))
- **auth** - login, sessions and permissions ([services/auth/CLAUDE.md](services/auth/CLAUDE.md))
- **billing** - invoices and payments ([services/billing/CLAUDE.md](services/billing/CLAUDE.md))
- **glossary** - domain terms ([docs/glossary.md](docs/glossary.md))
```

Entry format: `- **keyword** - one-line meaning ([path](path))`.
- **keyword**: the word an agent would search for, lower case, one or two words. Not a title.
- **meaning**: one line saying what the topic covers, so an agent can decide whether to open it.
- **link**: relative path that exists. An external knowledge base is fine: use its URL.

What belongs in `## Critical` (a few lines at most): a rule whose violation causes real or
irreversible damage, or a command without which work silently goes wrong. Not preferences, not
explanations, not anything the code or a linked doc already says.

Where each kind of knowledge goes:
- tied to one directory or DDD element (package, service, bounded context, aggregate):
  that directory's `CLAUDE.md`; linked from its parent doc, and from the root only when it is a
  top-level area;
- tied to no single piece of code (technologies, branching strategy, release process, glossary,
  architecture decisions): the knowledge base, one file per topic, default `docs/<topic>.md`;
- about one function: a comment on that function.

Limits: the whole root doc at most 60 lines; one line per index entry; no module details, no
technology lists, no strategy prose in the root itself.
