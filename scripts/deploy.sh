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

# Private temp folder for files that carry the email or a rendered policy.
WORKDIR=""
trap '[ -z "$WORKDIR" ] || rm -rf "$WORKDIR"' EXIT

# --- Settings ----------------------------------------------------------------

ALLOWED_KEYS=" GCP_PROJECT_ID GCP_REGION SERVICE_NAME TOKEN_BUCKET ALLOWED_USER_EMAIL APP_BASE_URL EXTRA_KEEP_APIS "

# deploy.env is read as data, never sourced, so a value can't run a command.
# A value from the environment wins over the file.
load_deploy_env() {
  local file="$ROOT/deploy.env" line key value n=0
  [ -f "$file" ] || return 0
  while IFS= read -r line || [ -n "$line" ]; do
    n=$((n + 1))
    # Taken verbatim, a CRLF line ending would reach --project=.
    case "$line" in *$'\r'*)
      die "deploy.env line $n: holds a carriage return; save the file with LF endings" ;;
    esac
    case "$line" in '' | '#'*) continue ;; esac
    # The line itself is never printed: it may hold the owner's email.
    case "$line" in *=*) ;; *) die "deploy.env line $n: not KEY=VALUE" ;; esac
    key="${line%%=*}"
    value="${line#*=}"
    case "$key" in
      '' | *[!A-Z_]*) die "deploy.env line $n: unknown key" ;;
    esac
    case "$ALLOWED_KEYS" in *" $key "*) ;; *) die "deploy.env: unknown key $key" ;; esac
    case "$value" in *'$'* | *'`'* | *';'* | *'('* | *')'*)
      die "deploy.env: $key holds shell syntax; write the plain value" ;;
    esac
    case "$value" in *'"'* | *"'"*)
      die "deploy.env: $key holds quotes; write the plain value" ;;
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
# Blank or malformed is always an error; unset is fine until something
# needs the address (see require_email). The value is never printed.
EMAIL_RE='^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$'
if [ -n "${ALLOWED_USER_EMAIL+set}" ] && ! [[ $ALLOWED_USER_EMAIL =~ $EMAIL_RE ]]; then
  die "ALLOWED_USER_EMAIL is blank or not an email address"
fi
# Each name must match Google's own rules. That also keeps a comma out of
# --set-env-vars, sed syntax out of the alert template, and a leading "-"
# out of gcloud's flags.
require_format() {
  [[ ${!1:-} =~ $2 ]] || die "$1 is not valid: $3"
}
require_format GCP_PROJECT_ID '^[a-z][a-z0-9-]{4,28}[a-z0-9]$' \
  "6-30 lowercase letters, digits or hyphens"
require_format GCP_REGION '^[a-z]+-[a-z]+[0-9]+$' "a region such as us-central1"
require_format SERVICE_NAME '^[a-z]([a-z0-9-]{0,47}[a-z0-9])?$' \
  "lowercase letters, digits or hyphens, starting with a letter"
require_format TOKEN_BUCKET '^[a-z0-9][a-z0-9_.-]{1,61}[a-z0-9]$' \
  "a bucket name: lowercase letters, digits, - _ or ."
require_format APP_BASE_URL '^https://[A-Za-z0-9.-]+(:[0-9]+)?/?$' \
  "the app's https:// origin with no path, such as https://readlater.example.com"
APP_BASE_URL="${APP_BASE_URL%/}"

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
# API_NAME, empty for a blank or comment-only entry. A name must look like a
# hostname, so nothing can reach `services enable` as a flag.
API_RE='^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$'
normalize_api() {
  API_NAME="${1%%#*}"
  API_NAME="${API_NAME//[[:space:]]/}"
  [ -z "$API_NAME" ] || [[ $API_NAME =~ $API_RE ]] || die "not an API name: $1"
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
  local api list
  ENABLED=()
  # Read whole first: a failure inside < <(...) would be lost, and an empty
  # list would look like a project with nothing enabled.
  list="$(g services list --enabled --format="value(config.name)")"
  while IFS= read -r api; do
    [ -n "$api" ] && ENABLED+=("$api")
  done <<<"$list"
}

# The required APIs this run had to enable. A dry run has not enabled them,
# so it cannot read anything those APIs serve (see api_ready).
MISSING_APIS=()

sync_apis() {
  local unlisted=() api answer=""
  read_enabled_apis

  for api in "${KEEP_APIS[@]}"; do
    contains "$api" ${ENABLED[@]+"${ENABLED[@]}"} || MISSING_APIS+=("$api")
  done
  if [ ${#MISSING_APIS[@]} -gt 0 ]; then
    echo "==> Enabling ${#MISSING_APIS[@]} required API(s)"
    mutate services enable "${MISSING_APIS[@]}"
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

# --- Identities, token bucket, secrets ---------------------------------------

RUN_SA_NAME=gmail-read-later-run
BUILD_SA_NAME=gmail-read-later-build
RUN_SA="$RUN_SA_NAME@$GCP_PROJECT_ID.iam.gserviceaccount.com"
BUILD_SA="$BUILD_SA_NAME@$GCP_PROJECT_ID.iam.gserviceaccount.com"
RUN_MEMBER="serviceAccount:$RUN_SA"
BUILD_MEMBER="serviceAccount:$BUILD_SA"
SECRET_CLIENT=gmail-oauth-client
SECRET_FLASK=gmail-flask-secret
SECRET_EMAIL=gmail-allowed-email

# Resources this run creates. They have no bindings to read back yet, and in
# a dry run they do not exist at all.
NEW=()

# create <resource> <gcloud args...>: a mutate that records what it creates.
create() {
  NEW+=("$1")
  shift
  mutate "$@"
}

# Succeeds if the resource exists, fails if gcloud says it does not, and
# stops the run on any other error (a permission problem is not "missing").
exists() {
  local err
  if err="$(g "$@" 2>&1 >/dev/null)"; then
    return 0
  fi
  case "$err" in
    *NOT_FOUND* | *"not found"*) return 1 ;;
    *) die "gcloud $*: $err" ;;
  esac
}

# api_ready <name>: false only in a dry run that would first enable the API.
# Everything that API serves is then known not to exist yet.
api_ready() {
  ! $DRY_RUN || ! contains "$1.googleapis.com" ${MISSING_APIS[@]+"${MISSING_APIS[@]}"}
}

require_email() {
  [ -n "${ALLOWED_USER_EMAIL+set}" ] ||
    die "ALLOWED_USER_EMAIL is needed to create $1 (deploy.env or environment)"
}

ensure_service_account() {
  local name="$1" email="$2" display="$3"
  api_ready iam && exists iam service-accounts describe "$email" && return 0
  echo "==> Creating service account $name"
  create "$email" iam service-accounts create "$name" --display-name="$display"
}

ensure_bucket() {
  local hardening ours=""
  if api_ready storage; then
    # Read the list whole first: `| grep -q` stops early, the producer dies
    # of SIGPIPE, and pipefail would report a bucket we own as missing.
    ours="$(g storage buckets list --format="value(name)")"
  fi
  if grep -qxF -- "$TOKEN_BUCKET" <<<"$ours"; then
    hardening="$(g storage buckets describe "gs://$TOKEN_BUCKET" \
      --format="value(uniform_bucket_level_access,public_access_prevention)")"
    case "$hardening" in
      True$'\t'*) ;;
      *) die "bucket $TOKEN_BUCKET does not have uniform bucket-level access" ;;
    esac
    case "$hardening" in
      *$'\t'enforced) ;;
      *) die "bucket $TOKEN_BUCKET does not enforce public access prevention" ;;
    esac
    return 0
  fi
  if api_ready storage && exists storage buckets describe "gs://$TOKEN_BUCKET"; then
    die "bucket $TOKEN_BUCKET belongs to another project; set TOKEN_BUCKET"
  fi
  echo "==> Creating token bucket $TOKEN_BUCKET"
  create "gs://$TOKEN_BUCKET" storage buckets create "gs://$TOKEN_BUCKET" \
    --location="$GCP_REGION" --uniform-bucket-level-access --public-access-prevention
}

# Prints the OAuth client file Google downloads, found the way the app finds it.
client_secret_file() {
  local files=("$ROOT"/client_secret_*.json)
  case ${#files[@]} in
    1) echo "${files[0]}" ;;
    0) die "no client_secret_*.json in $ROOT; download the OAuth client there" ;;
    *) die "several client_secret_*.json files in $ROOT, keep one: ${files[*]##*/}" ;;
  esac
}

flask_key() {
  openssl rand -hex 32 | tr -d '\n'
}

# create_secret <name> --file <path>
# create_secret <name> <command...>   the command prints the value
# A value reaches gcloud on stdin or as a file path, never as an argument,
# and a dry run never runs the command.
create_secret() {
  local name="$1" args value
  shift
  args=(secrets create "$name" --replication-policy=automatic)
  echo "==> Creating secret $name"
  if [ "$1" = --file ]; then
    create "$name" "${args[@]}" --data-file="$2"
    return 0
  fi
  trace "${args[@]}" --data-file=-
  NEW+=("$name")
  $DRY_RUN && return 0
  # Made first, not piped: in a pipe gcloud would still run when the command
  # fails, and store an empty secret that later runs never replace.
  value="$("$@")"
  [ -n "$value" ] || die "could not make the value for secret $name"
  printf '%s' "$value" | g "${args[@]}" --data-file=-
}

ensure_secrets() {
  local present="" file
  if api_ready secretmanager; then
    present="$(g secrets list --format="value(name.basename())")"
  fi
  if ! grep -qxF "$SECRET_CLIENT" <<<"$present"; then
    file="$(client_secret_file)"
    create_secret "$SECRET_CLIENT" --file "$file"
  fi
  grep -qxF "$SECRET_FLASK" <<<"$present" || create_secret "$SECRET_FLASK" flask_key
  if ! grep -qxF "$SECRET_EMAIL" <<<"$present"; then
    require_email "secret $SECRET_EMAIL"
    create_secret "$SECRET_EMAIL" printf '%s' "$ALLOWED_USER_EMAIL"
  fi
}

# ensure_binding <projects|secrets|bucket> <resource> <role> <member>
# Grants the role unless the policy already has it, so a rerun stays quiet.
ensure_binding() {
  local kind=() api resource="$2" role="$3" member="$4" extra=() policy
  case "$1" in
    projects) kind=(projects) api=cloudresourcemanager extra=(--condition=None) ;;
    secrets) kind=(secrets) api=secretmanager ;;
    bucket) kind=(storage buckets) api=storage ;;
  esac
  if api_ready "$api" && ! contains "$resource" ${NEW[@]+"${NEW[@]}"}; then
    policy="$(g "${kind[@]}" get-iam-policy "$resource" \
      --flatten="bindings[].members" --format="value(bindings.role,bindings.members)")"
    grep -qxF "$role"$'\t'"$member" <<<"$policy" && return 0
  fi
  mutate "${kind[@]}" add-iam-policy-binding "$resource" \
    --member="$member" --role="$role" ${extra[@]+"${extra[@]}"}
}

ensure_identities_and_storage() {
  local secret
  ensure_service_account "$RUN_SA_NAME" "$RUN_SA" "Gmail Read Later (runtime)"
  ensure_service_account "$BUILD_SA_NAME" "$BUILD_SA" "Gmail Read Later (build)"
  ensure_bucket
  ensure_secrets

  ensure_binding projects "$GCP_PROJECT_ID" roles/run.builder "$BUILD_MEMBER"
  for secret in "$SECRET_CLIENT" "$SECRET_FLASK" "$SECRET_EMAIL"; do
    ensure_binding secrets "$secret" roles/secretmanager.secretAccessor "$RUN_MEMBER"
  done
  # objectAdmin reads and writes the token; legacyBucketReader adds the
  # storage.buckets.get the token store calls first.
  ensure_binding bucket "gs://$TOKEN_BUCKET" roles/storage.objectAdmin "$RUN_MEMBER"
  ensure_binding bucket "gs://$TOKEN_BUCKET" roles/storage.legacyBucketReader "$RUN_MEMBER"
}

# --- Deploy ------------------------------------------------------------------

DEPLOY_ATTEMPTS=3
DEPLOY_RETRY_DELAY="${DEPLOY_RETRY_DELAY:-30}"

# Retried because on a fresh project the new IAM grants can take a minute to
# reach Cloud Build and Cloud Run.
deploy_service() {
  local attempt=1
  local secrets="/secrets/credentials.json=$SECRET_CLIENT:latest,FLASK_SECRET_KEY=$SECRET_FLASK:latest,ALLOWED_USER_EMAIL=$SECRET_EMAIL:latest"
  local env_vars="SECURE_COOKIES=true,TOKEN_GCS_BUCKET=$TOKEN_BUCKET,CREDENTIALS_FILE=/secrets/credentials.json,APP_BASE_URL=$APP_BASE_URL"
  echo "==> Deploying $SERVICE_NAME"
  until mutate run deploy "$SERVICE_NAME" --source="$ROOT" --region="$GCP_REGION" \
    --allow-unauthenticated --min=0 --max=1 --memory=512Mi \
    --service-account="$RUN_SA" \
    --build-service-account="projects/$GCP_PROJECT_ID/serviceAccounts/$BUILD_SA" \
    --set-secrets="$secrets" --set-env-vars="$env_vars"; do
    [ "$attempt" -lt "$DEPLOY_ATTEMPTS" ] || die "deploy failed $DEPLOY_ATTEMPTS times"
    attempt=$((attempt + 1))
    echo "    Deploy failed; retrying in ${DEPLOY_RETRY_DELAY}s"
    sleep "$DEPLOY_RETRY_DELAY"
  done
}

# --- Login alert -------------------------------------------------------------

CHANNEL_NAME="Gmail Read Later login alerts"
POLICY_NAME="Gmail Read Later — Login Event"

# find_one <channels|policies> <display name>: prints the one resource with
# that name, nothing if there is none, and stops the run if there are more.
find_one() {
  local kind="$1" display="$2" list
  # Read first, so a gcloud error is not reported as a duplicate name. This
  # runs in a command substitution, where bash turns set -e off, so a failed
  # read must return by hand or it would look like "none found".
  list="$(g beta monitoring "$kind" list --format="value(name,displayName)")" ||
    exit 1
  awk -F'\t' -v d="$display" '$2 == d { n++; name = $1 }
    END { if (n > 1) exit 3; if (n) print name }' <<<"$list" ||
    die "several monitoring $kind are named \"$display\"; delete the extras"
}

# The channel's email and the rendered policy go in a private folder that
# the EXIT trap removes.
ensure_alert() {
  local channel="" policy=""
  if api_ready monitoring; then
    policy="$(find_one policies "$POLICY_NAME")"
    [ -z "$policy" ] || return 0
    channel="$(find_one channels "$CHANNEL_NAME")"
  fi
  WORKDIR="$(mktemp -d)"
  if [ -z "$channel" ]; then
    require_email "the alert channel"
    printf '{"type": "email", "displayName": "%s", "labels": {"email_address": "%s"}}\n' \
      "$CHANNEL_NAME" "$ALLOWED_USER_EMAIL" >"$WORKDIR/channel.json"
    echo "==> Creating alert channel \"$CHANNEL_NAME\""
    if $DRY_RUN; then
      trace beta monitoring channels create --channel-content-from-file="$WORKDIR/channel.json"
      channel="<to be created>"
    else
      channel="$(mutate beta monitoring channels create \
        --channel-content-from-file="$WORKDIR/channel.json" --format="value(name)")"
      [ -n "$channel" ] || die "gcloud created the alert channel but returned no name"
    fi
  fi
  sed -e "s|@PROJECT_ID@|$GCP_PROJECT_ID|g" -e "s|@SERVICE_NAME@|$SERVICE_NAME|g" \
    -e "s|@CHANNEL@|$channel|g" "$SCRIPT_DIR/login-alert.json" >"$WORKDIR/policy.json"
  echo "==> Creating alert policy \"$POLICY_NAME\" (channel $channel)"
  mutate beta monitoring policies create --policy-from-file="$WORKDIR/policy.json"
}

sync_apis
ensure_identities_and_storage
deploy_service
ensure_alert

echo "==> Done"
