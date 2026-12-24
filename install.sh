#!/usr/bin/env bash
# SSM installer/updater. Requires Git and Docker Compose v2. Runs on the HOST.
set -euo pipefail
repo='https://github.com/n00bgames/ssm.git'
dir="${SSM_INSTALL_DIR:-$HOME/ssm}"
ref='main'
while (($#)); do
  case "$1" in
    --dir) [[ $# -ge 2 ]] || { echo "Missing --dir value" >&2; exit 2; }; dir="$2"; shift 2 ;;
    --ref) [[ $# -ge 2 ]] || { echo "Missing --ref value" >&2; exit 2; }; ref="$2"; shift 2 ;;
    -h|--help) echo "Usage: bash install.sh [--dir PATH] [--ref main|vX.Y.Z]"; exit 0 ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
done
[[ "$ref" == main || "$ref" =~ ^v?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$ ]] || { echo 'Invalid release ref' >&2; exit 2; }
for cmd in git docker; do command -v "$cmd" >/dev/null || { echo "Install $cmd first." >&2; exit 1; }; done
docker info >/dev/null 2>&1 || { echo 'Start Docker first.' >&2; exit 1; }
docker compose version >/dev/null || { echo 'Docker Compose v2 required.' >&2; exit 1; }
if [[ ! -d "$dir/.git" ]]; then
  if [[ -e "$dir" ]]; then echo "Refusing to overwrite existing path $dir" >&2; exit 1; fi
  git clone --no-checkout "$repo" "$dir"
fi
cd "$dir"
[[ "$(git remote get-url origin)" == "$repo" ]] || { echo 'Not the official SSM repository.' >&2; exit 1; }
# A no-checkout clone has tracked deletions until the initial checkout; distinguish it.
previous=''
if [[ -f compose.yaml ]]; then
  [[ -z "$(git status --porcelain --untracked-files=normal)" ]] || { echo 'Repository has local changes. Commit or stash them before updating.' >&2; exit 1; }
  previous="$(git rev-parse HEAD)"
elif [[ -n "$(git ls-files)" ]]; then
  echo 'Existing checkout is incomplete; repair it before continuing.' >&2; exit 1
fi
git fetch --tags origin
if [[ "$ref" == main ]]; then target="$(git rev-parse --verify 'refs/remotes/origin/main^{commit}')"
else target="$(git rev-parse --verify "refs/tags/$ref^{commit}")"; fi
target_version="$(git show "$target:VERSION" | tr -d "\r\n")"
if [[ "$ref" != main && "${ref#v}" != "$target_version" ]]; then echo "Tag and VERSION disagree" >&2; exit 1; fi
git show "$target:compose.yaml" >/dev/null
compose=(docker compose -p ssm)
backup=''
if [[ -n "$previous" && -n "$("${compose[@]}" ps --status running -q seed)" ]]; then
  echo 'Creating consistent SQLite backup inside persistent volume...'
  "${compose[@]}" exec -T seed python -c 'import sqlite3,pathlib,datetime; p=pathlib.Path("/data/backups"); p.mkdir(exist_ok=True); src=sqlite3.connect("/data/seed.sqlite3"); dst=sqlite3.connect(p/("pre-update-"+datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")+".sqlite3")); src.backup(dst); dst.close(); src.close()'
fi
git checkout --detach "$target"
export SSM_REVISION="$target"
echo "Building SSM from $ref ($target)..."
if ! "${compose[@]}" build; then
  [[ -z "$previous" ]] || git checkout --detach "$previous"
  echo 'Build failed; running deployment was not replaced.' >&2; exit 1
fi
if ! "${compose[@]}" up -d --wait --wait-timeout 180; then
  echo 'New container failed health checks.' >&2
  if [[ -n "$previous" ]]; then
    echo 'Attempting to restore previous application source/image (database backup retained).'
    git checkout --detach "$previous"
    export SSM_REVISION="$previous"
    "${compose[@]}" build && "${compose[@]}" up -d --wait --wait-timeout 180 || echo 'Rollback needs manual attention.' >&2
  fi
  exit 1
fi
echo "SSM $(cat VERSION) is running at http://127.0.0.1:28467"
echo 'Imported data persists in the configured Docker volume. Never run down -v to update.'
