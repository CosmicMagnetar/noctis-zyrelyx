#!/bin/sh
# Installs Noctis: the `noctis` command for the terminal, and the Noctis app.
#   curl -fsSL https://noctis-zyrelyx.vercel.app/install.sh | sh
# It uses uv (https://docs.astral.sh/uv), which it installs first when it is missing.
# Remove everything again with: uv tool uninstall noctis-zyrelyx
set -eu

main() {
  from="${NOCTIS_FROM:-git+https://github.com/CosmicMagnetar/noctis-zyrelyx}"
  say() { printf '  %s\n' "$1"; }
  command -v git >/dev/null 2>&1 || { say "Noctis needs git. Install it, then run this again."; exit 1; }
  PATH="$HOME/.local/bin:$PATH"; export PATH
  if ! command -v uv >/dev/null 2>&1; then
    say "Installing uv, which looks after Python programs…"
    curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null
  fi
  say "Installing Noctis…"
  uv tool install --quiet --force "$from"
  uv tool update-shell >/dev/null 2>&1 || true
  noctis="$(uv tool dir --bin)/noctis"
  "$noctis" app --install | sed 's/^/  /'
  printf '\n'
  say "Done. In a new terminal, go to your project and type:  noctis"
  say "Or open the Noctis app, or type:  noctis app"
}

main
