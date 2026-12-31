# dotfiles

Personal dotfiles of Dmytro Stepaniuk (`github.com/DmytroStepaniuk/dotfiles`).
Public repo — **never commit secrets, tokens, emails of clients, or anything
project-specific here.**

## The pattern

Real config files (`~/.gitconfig`, `~/.vimrc`, `~/.zshrc`) stay on the machine
and act as thin wrappers: each one includes/sources the corresponding file from
this repo. The repo holds only the portable, machine-independent part.

```
~/.gitconfig   --[include]-->  ~/dotfiles/git/.gitconfig
~/.vimrc       --[source]--->  ~/dotfiles/vim/.vimrc.vim
~/.zshrc       --[source]--->  ~/dotfiles/zsh/ltag.sh
~/.zshrc       --[source]--->  ~/dotfiles/zsh/locale.sh
~/.config/nvim --[symlink]-->  ~/dotfiles/nvim/
CLAUDE.md      --[@import]-->  ~/dotfiles/claude/CLAUDE-global.md  (in each account's ~/.claude-accounts/*/CLAUDE.md)
```

What does NOT belong here: project/work config (lives in `~/.zshrc_ext/`,
one file per project, incl. claude.sh with Claude Code account aliases),
secrets (live in macOS Keychain, read via `security find-generic-password`).

## Contents

| Dir | What | Notes |
|-----|------|-------|
| `git/` | Git aliases: `lg` (pretty graph log), `heir` (branches/tags-only tree), `lb` (last 20 visited branches) | |
| `vim/` | Vim config: options + vim-plug plugins (NERDTree, ctrlp, fugitive, auto-pairs, better-whitespace, gruvbox, devicons) | Plugins install with `:PlugInstall`; requires [vim-plug](https://github.com/junegunn/vim-plug) |
| `zsh/` | Shell functions: `ltag` (checkout latest git tag); `locale.sh` (forces `LANG=en_US.UTF-8`) | `locale.sh` fixes git printing Portuguese: iTerm2 derived `pt_BR` from macOS region `en_UA` |
| `nvim/` | Neovim config based on AstroNvim (from AstroNvim/template) | Whole dir symlinked as `~/.config/nvim`; plugins bootstrap via lazy.nvim on first start. Also used by Neovide (GUI client, `brew install --cask neovide`) — see `nvim/README.md` |
| `claude/` | `CLAUDE-global.md` — shared Claude Code user memory (language, font, env); `git.md` — git workflow, read on demand (feature branch rebases onto target, never merges target in; submodule/worktree rules); `hooks/submodule-status.sh` — read-only `SessionStart` hook reporting submodule state; `skills/<name>/SKILL.md` — user skills (`demo`, and the OpenClaw trio `openclaw-setup` / `openclaw-task` / `openclaw-review` with their `scripts/` and `templates/`, and `docsync` — project-agnostic doc/comment sync with a comments-only guard) | `CLAUDE-global.md` imported via `@~/dotfiles/claude/CLAUDE-global.md` at the top of each account's `~/.claude-accounts/*/CLAUDE.md`. That file points at `git.md`; `git.md` is not imported — read it only for a git task or before investigating a repo with `.gitmodules`. The hook is registered per account in `~/.claude-accounts/<account>/settings.json` (`hooks.SessionStart`), not in this repo. Each skill is enabled per account by a symlink `~/.claude-accounts/<account>/skills/<name>` -> `~/dotfiles/claude/skills/<name>` (`ln -sfn`); skills hold no secrets, and the OpenClaw scripts reference each other through `~/dotfiles/claude/skills/...` |

## Installation on a new machine

```bash
git clone git@github.com:DmytroStepaniuk/dotfiles.git ~/dotfiles

# git aliases
printf '\n[include]\n  path = ~/dotfiles/git/.gitconfig\n' >> ~/.gitconfig

# vim (install vim-plug first, then :PlugInstall inside vim)
curl -fLo ~/.vim/autoload/plug.vim --create-dirs \
  https://raw.githubusercontent.com/junegunn/vim-plug/master/plug.vim
printf '\nsource ~/dotfiles/vim/.vimrc.vim\n' >> ~/.vimrc
vim +'PlugInstall --sync' +qall

# zsh helpers
printf '\nsource ~/dotfiles/zsh/ltag.sh\n' >> ~/.zshrc
printf 'source ~/dotfiles/zsh/locale.sh\n' >> ~/.zshrc
```

## Conventions

- Commit messages: short, lowercase, prefixed — `add: ...`, `upd: ...`
- Comments and messages in code: English
- Each dir has its own `README.md` with the one-liner install command
- **Font: JetBrainsMono Nerd Font Mono** in any font setting (vim guifont,
  terminal, editors) — details in `claude/CLAUDE-global.md` → Preferences.

## Maintaining this file

Update CLAUDE.md immediately whenever anything worth reflecting here changes:
new dirs/files, changed install steps, new conventions or preferences.
Don't defer — an outdated CLAUDE.md is worse than none.
