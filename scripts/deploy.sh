#!/usr/bin/env bash
# Build or redeploy Gmail Read Later on Cloud Run. Safe to re-run: every step
# reads the project's current state and changes only what is missing.
#
#   scripts/deploy.sh [--dry-run] [--yes]
#
#   --dry-run  print every change the run would make, and make none
#   --yes      disable unlisted Google APIs without asking first
#
# Settings come from the environment, then from deploy.env in the repo root
# (see deploy.env.example). Every gcloud call names the project explicitly;
# the script never changes gcloud's default project.
#
# Written for the bash 3.2 that macOS ships: no associative arrays, and empty
# arrays are expanded with ${a[@]+"${a[@]}"} so `set -u` accepts them.

set -euo pipefail
shopt -s nullglob

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SCRIPT_DIR="$ROOT/scripts"

DRY_RUN=false
ASSUME_YES=false
for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY_RUN=true ;;
    --yes) ASSUME_YES=true ;;
    *)
      echo "Usage: scripts/deploy.sh [--dry-run] [--yes]" >&2
      exit 2
      ;;
  esac
done

die() {
  echo "Error: $*" >&2
  exit 1
}

# --- Settings ----------------------------------------------------------------

ALLOWED_KEYS=" GCP_PROJECT_ID GCP_REGION SERVICE_NAME TOKEN_BUCKET ALLOWED_USER_EMAIL APP_BASE_URL EXTRA_KEEP_APIS "

# deploy.env is read as data, never sourced, so a value can't run a command.
# A value from the environment wins over the file.
load_deploy_env() {
  local file="$ROOT/deploy.env" line key value
  [ -f "$file" ] || return 0
  while IFS= read -r line || [ -n "$line" ]; do
    case "$line" in '' | '#'*) continue ;; esac
    case "$line" in *=*) ;; *) die "deploy.env: not KEY=VALUE: $line" ;; esac
    key="${line%%=*}"
    value="${line#*=}"
    case "$ALLOWED_KEYS" in *" $key "*) ;; *) die "deploy.env: unknown key $key" ;; esac
    case "$value" in *'$'* | *'`'* | *';'* | *'('* | *')'*)
      die "deploy.env: $key holds shell syntax; write the plain value" ;;
    esac
    if [ -z "${!key+set}" ]; then
      printf -v "$key" '%s' "$value"
    fi
  done <"$file"
}

load_deploy_env

[ -n "${GCP_PROJECT_ID:-}" ] || die "GCP_PROJECT_ID is not set (deploy.env or environment)"
GCP_REGION="${GCP_REGION:-us-central1}"
SERVICE_NAME="${SERVICE_NAME:-gmail-read-later}"
TOKEN_BUCKET="${TOKEN_BUCKET:-${GCP_PROJECT_ID}-token}"
case "${APP_BASE_URL:-}" in
  https://*) APP_BASE_URL="${APP_BASE_URL%/}" ;;
  *) die "APP_BASE_URL must be the app's https:// address, such as https://readlater.example.com" ;;
esac

# --- gcloud helpers ----------------------------------------------------------

G=(gcloud "--project=$GCP_PROJECT_ID" --quiet)

# A read. Never changes the project, so it runs in a dry run too.
g() {
  "${G[@]}" "$@"
}

# Print a change before it runs, or instead of it in a dry run. Callers never
# pass a secret or the owner's email as an argument.
trace() {
  if $DRY_RUN; then
    echo "would run: gcloud $*" >&2
  else
    echo "+ gcloud $*" >&2
  fi
}

# A change: traced, then run, except in a dry run.
mutate() {
  trace "$@"
  $DRY_RUN || "${G[@]}" "$@"
}

contains() {
  local needle="$1" item
  shift
  for item in "$@"; do
    [ "$item" = "$needle" ] && return 0
  done
  return 1
}

# --- Google APIs -------------------------------------------------------------

# One allowlist entry: drop an inline comment and all whitespace. Sets
# API_NAME, empty for a blank or comment-only entry.
normalize_api() {
  API_NAME="${1%%#*}"
  API_NAME="${API_NAME//[[:space:]]/}"
  case "$API_NAME" in
    *[!a-z0-9.-]*) die "not an API name: $1" ;;
  esac
}

KEEP_APIS=()
while IFS= read -r line || [ -n "$line" ]; do
  normalize_api "$line"
  [ -z "$API_NAME" ] || KEEP_APIS+=("$API_NAME")
done <"$SCRIPT_DIR/required-apis.txt"

IFS=',' read -r -a extra_apis <<<"${EXTRA_KEEP_APIS:-}"
for api in ${extra_apis[@]+"${extra_apis[@]}"}; do
  normalize_api "$api"
  [ -z "$API_NAME" ] || KEEP_APIS+=("$API_NAME")
done

# Fills ENABLED with the project's enabled APIs.
read_enabled_apis() {
  local api
  ENABLED=()
  while IFS= read -r api; do
    [ -n "$api" ] && ENABLED+=("$api")
  done < <(g services list --enabled --format="value(config.name)")
}

sync_apis() {
  local missing=() unlisted=() api answer=""
  read_enabled_apis

  for api in "${KEEP_APIS[@]}"; do
    contains "$api" ${ENABLED[@]+"${ENABLED[@]}"} || missing+=("$api")
  done
  if [ ${#missing[@]} -gt 0 ]; then
    echo "==> Enabling ${#missing[@]} required API(s)"
    mutate services enable "${missing[@]}"
  fi

  for api in ${ENABLED[@]+"${ENABLED[@]}"}; do
    contains "$api" "${KEEP_APIS[@]}" || unlisted+=("$api")
  done
  [ ${#unlisted[@]} -gt 0 ] || return 0

  echo "==> ${#unlisted[@]} enabled API(s) are not in scripts/required-apis.txt:"
  printf '    %s\n' "${unlisted[@]}"
  if ! $DRY_RUN && ! $ASSUME_YES; then
    printf 'Disable them? [y/N] '
    read -r answer || true
    case "$answer" in
      y | Y | yes) ;;
      *)
        echo "    Left enabled."
        return 0
        ;;
    esac
  fi
  disable_apis "${unlisted[@]}"
}

# Disable each API, without --force. Google refuses an API another enabled
# API depends on; that refusal is a skip, retried on the next pass once its
# dependents are gone. Any other refusal stops the run. Each pass re-reads
# the enabled list, because disabling one API can take others with it.
disable_apis() {
  local pending=() skipped=() messages=() api err progress i
  # The default bundle holds many of the others on, so it goes first.
  if contains cloudapis.googleapis.com "$@"; then
    pending=(cloudapis.googleapis.com)
  fi
  for api in "$@"; do
    [ "$api" = cloudapis.googleapis.com ] || pending+=("$api")
  done

  while [ ${#pending[@]} -gt 0 ]; do
    progress=false
    skipped=()
    messages=()
    read_enabled_apis
    for api in "${pending[@]}"; do
      contains "$api" ${ENABLED[@]+"${ENABLED[@]}"} || continue
      trace services disable "$api"
      $DRY_RUN && continue
      # Run directly, not through mutate, to capture gcloud's error text.
      if err="$(g services disable "$api" 2>&1 >/dev/null)"; then
        progress=true
        continue
      fi
      case "$err" in
        *FAILED_PRECONDITION* | *depend*)
          skipped+=("$api")
          messages+=("${err%%$'\n'*}")
          ;;
        *) die "could not disable $api: $err" ;;
      esac
    done
    $progress || break
    pending=(${skipped[@]+"${skipped[@]}"})
  done
  for ((i = 0; i < ${#skipped[@]}; i++)); do
    echo "    Skipped ${skipped[i]}: ${messages[i]}"
  done
}

sync_apis

echo "==> Done"
