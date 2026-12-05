#!/usr/bin/env bash
# Usage: ./install.sh [skills-dir ...]
set -euo pipefail
PACK=$(cd "$(dirname "$0")" && pwd)
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { echo "aldente needs Python 3.11+"; exit 1; }
DIRS=("$@")
if [ "${#DIRS[@]}" -eq 0 ]; then
  DIRS=("$HOME/.agents/skills" "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills")
fi
for d in "${DIRS[@]}"; do
  mkdir -p "$d"
  for s in "$PACK"/skills/*/; do
    n=$(basename "$s"); t="$d/$n"
    if [ -e "$t" ] && [ ! -L "$t" ]; then echo "skip $t (exists, not a symlink)"; continue; fi
    ln -sfn "${s%/}" "$t"; echo "linked $t"
  done
done
mkdir -p "$HOME/.local/bin"
printf '#!/usr/bin/env bash\nexec python3 "%s/scripts/aldente" "$@"\n' "$PACK" > "$HOME/.local/bin/aldente"
chmod +x "$HOME/.local/bin/aldente"; echo "wrote ~/.local/bin/aldente"
command -v aldente >/dev/null || echo "add ~/.local/bin to PATH"
if ! python3 "$PACK/scripts/selfcheck.py" --installed "${DIRS[@]}"; then echo "selfcheck failed: the pack is broken, see above"; exit 1; fi
echo 'Run aldente context in a project to read its context and the core skill.'
echo 'For Claude Code hooks, run aldente init --hooks.'
