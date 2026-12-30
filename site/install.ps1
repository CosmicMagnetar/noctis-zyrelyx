# Installs Noctis: the `noctis` command, which also opens the app (noctis app).
#   irm https://noctis-zyrelyx.vercel.app/install.ps1 | iex
# It uses uv (https://docs.astral.sh/uv), which it installs first when it is missing.
$ErrorActionPreference = "Stop"
if (-not (Get-Command git -ErrorAction SilentlyContinue)) { Write-Host "Noctis needs git. Install it, then run this again."; return }
$env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { irm https://astral.sh/uv/install.ps1 | iex }
uv tool install --quiet --force "git+https://github.com/CosmicMagnetar/noctis-zyrelyx"
uv tool update-shell
Write-Host "Done. In a new terminal, go to your project and type: noctis   (or: noctis app)"
