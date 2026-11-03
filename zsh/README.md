# ZSH

## Installation and usage

```bash
echo -ne "\nsource ~/dotfiles/zsh/ltag.sh\n" >> ~/.zshrc
echo -ne "source ~/dotfiles/zsh/locale.sh\n" >> ~/.zshrc
```

## Contents

- `ltag.sh` — `ltag`: checkout the latest git tag (by version sort)
- `locale.sh` — forces `LANG=en_US.UTF-8` so git/CLI messages stay in English (iTerm2 can otherwise derive e.g. `pt_BR` from an unusual macOS region like `en_UA`)
