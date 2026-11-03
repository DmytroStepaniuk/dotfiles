#!/bin/bash

# Force English CLI messages (git, etc.).
# Without this, iTerm2's "Set locale environment variables automatically" can
# resolve an unusual macOS region (e.g. en_UA, which has no locale files) to
# an unrelated language such as pt_BR.
export LANG=en_US.UTF-8
