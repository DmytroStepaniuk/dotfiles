---
name: openclaw-setup
description: Install and configure a persistent OpenClaw stack in Docker (gateway, optional Ollama, coordinator/researcher/writer/reviewer team on Grok). Use when the user types /openclaw-setup, asks to set up OpenClaw, or when openclaw-task / openclaw-review preflight reports the stack missing or incomplete.
---

# openclaw-setup

Builds, from templates, the OpenClaw Docker stack the user already runs: gateway
+ Ollama in compose, all state in named volumes, and a 4-agent team (coordinator,
researcher, writer, reviewer). Idempotent: it checks first and only builds what is
missing. Chat in Ukrainian; everything written to files stays English.

Templates: `~/dotfiles/claude/skills/openclaw-setup/templates/` (`docker-compose.yml`,
`docker-compose.host-ollama.yml`, `env.example`, `setup.sh`). Helper scripts live in
`~/dotfiles/claude/skills/openclaw-task/scripts/` (`preflight.sh` and others).

## Rules

- Never print, log or paste the gateway token or any provider key in chat. The token
  goes to `.env` (mode 600) and the clipboard. Provider logins are typed by the user
  into the interactive prompt, never through chat.
- `models status` prints a masked key fragment. Never show its raw output; use
  `preflight.sh`, which only reports presence.
- Never run `docker compose down -v`, `docker volume rm`, `docker system prune` or
  `docker volume prune`. The machine has many unrelated volumes.
- Never overwrite an existing `docker-compose.yml`, `.env` or `openclaw.json`. If a
  stack exists, only add what is missing.
- Pulling a model (6 GB) or an image can exceed the 10 min tool limit: run it in the
  background and wait with a loop.

## Steps

1. **Detect.** Run `~/dotfiles/claude/skills/openclaw-task/scripts/preflight.sh`.
   - `READY`: report that nothing is needed and stop.
   - `MISSING` lines: continue and fix only those.
   - `no compose project`: this is a fresh install, continue from step 2.
2. **Host checks.** `docker info` works, `docker compose version` is at least 2.24
   (the host-Ollama override uses `!reset`/`!override`), at least 15 GB free
   (`df -g ~`), port 18789 free (`lsof -nP -iTCP:18789 -sTCP:LISTEN`). Fix or stop
   with a clear message.
3. **Choose a directory** for a fresh install. Default `~/prj/openclaw`. Ask only if
   that path already holds something else.
4. **Choose the Ollama mode.** Ask in full sentences when it is not obvious:
   - macOS: Docker Desktop has no GPU, so Ollama in a container is CPU-only and too
     slow for OpenClaw's ~10k-token system prompt (first turn timed out after 4.5 min
     with `gemma4:e4b`). Recommend host Ollama (`brew install ollama`, `ollama serve`,
     `ollama pull <model>`) with the `docker-compose.host-ollama.yml` override, and
     set `COMPOSE_FILE=docker-compose.yml:docker-compose.host-ollama.yml` in `.env`.
   - Linux with NVIDIA: container Ollama; uncomment the `deploy` GPU block.
   - Do not install Homebrew packages or start host services without the user's yes.
   - Model: default `gemma4:e4b` (small, tool-capable). It is not the best local
     model, only the one that fits CPU. Any other model must be checked with
     `ollama show <model>` for `tools` capability and context of at least 16K.
5. **Write files** (fresh install only): copy templates into the directory as
   `docker-compose.yml`, `docker-compose.host-ollama.yml` (only in host mode),
   `.env.example` (from `env.example`), `setup.sh`; set `OLLAMA_MODEL` in
   `.env.example`. Create a `.gitignore` containing `.env`. Do not create a README
   unless asked.
6. **Start.** `./setup.sh` in the background, then poll `docker compose ps` until the
   gateway is `healthy` (image and model pulls take minutes). If the init container
   fails, read `docker compose logs openclaw-init` and fix the cause; do not delete
   volumes.
7. **Provider login (Grok).** If preflight says the xai profile is missing, the user
   must log in themselves. Tell them to run in the prompt (the `!` prefix runs it in
   this session):
   `! cd <stack-dir> && docker compose run --rm openclaw-cli models auth login --provider xai`
   They choose OAuth or API key in the prompt. Confirm `--help` of that command first
   if the flags changed. Then re-run preflight. Do not continue to step 8 without it.
8. **Team.** Skip if all four agents already exist. Otherwise:
   - Stop the gateway: `docker compose stop openclaw-gateway`.
   - `docker compose run --rm --no-deps --entrypoint node openclaw-gateway dist/index.js agents team create --non-interactive --json`
   - Start the gateway again and wait until healthy.
   - Models: all agents inherit the default `xai/grok-4.7`. The previously chosen
     layout puts the writer on Ollama. Only do that when Ollama has a GPU path (host
     mode); in container-CPU mode keep the writer on Grok and say why. To set it:
     `config set --batch-json '[{"path":"agents.entries.writer.model","value":{"primary":"ollama/<model>"}}]'`
     and add the model to the allowlist
     (`agents.defaults.models."ollama/<model>" = {}`). Check with `config get` and
     `config validate` (`oc` = `docker compose exec -T openclaw-gateway node dist/index.js`).
   - The coordinator becomes `agents.defaults.systemAgent.agentId`.
9. **Verify.** Run `preflight.sh` (must print `READY`), then a smoke task through the
   `openclaw-task` scripts: ask the coordinator to create `smoke/hello.txt` containing
   `ok` without delegating, confirm the file, then remove it with
   `cleanup.sh --apply --task-dir smoke --tmp-hours 9999 --log-days 9999`.
10. **Report** in Ukrainian: stack directory, Control UI URL
    (`http://127.0.0.1:18789/`), that the token is in the clipboard and `.env`, models
    per agent, which Ollama mode is in use, and anything skipped. If the stack runs
    only on Grok, mention that the Ollama volume (about 5.5 GB) is idle weight and
    offer to remove the service, but do not remove it unasked.

## Known behaviors

- A delegated run's CLI often ends with `accepted continuation children could not
  transfer terminal delivery` after ~8 min while the gateway keeps working. That is
  cosmetic; judge completion by files and session activity (`openclaw-task` does).
- The coordinator may route writer work to Grok even when the writer is set to a slow
  Ollama model.
- `agents team create` needs the gateway stopped.
- Privacy: anything given to agents on Grok goes to xAI. Say so when the task
  involves a user's private code or data.
