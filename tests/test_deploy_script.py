"""scripts/deploy.sh, run for real against a strict fake gcloud.

The fake (tests/fake_gcloud/gcloud) keeps a JSON state of the "project" and
logs every call, so these tests assert on what the script asked gcloud to
do, and a second run sees what the first one created.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FAKE_DIR = ROOT / "tests" / "fake_gcloud"
CLIENT_FILE = "client_secret_9-x.apps.googleusercontent.com.json"
EMAIL = "owner@example.test"
MUTATING = {"enable", "disable", "create", "add-iam-policy-binding", "deploy"}

# The APIs Google enabled on the new Personal-mode project before setup.
DEFAULT_APIS = [
    "analyticshub.googleapis.com",
    "apptopology.googleapis.com",
    "bigquery.googleapis.com",
    "bigqueryconnection.googleapis.com",
    "bigquerydatapolicy.googleapis.com",
    "bigquerydatatransfer.googleapis.com",
    "bigquerymigration.googleapis.com",
    "bigqueryreservation.googleapis.com",
    "bigquerystorage.googleapis.com",
    "cloudapis.googleapis.com",
    "cloudtrace.googleapis.com",
    "dataform.googleapis.com",
    "dataplex.googleapis.com",
    "datastore.googleapis.com",
    "logging.googleapis.com",
    "monitoring.googleapis.com",
    "servicemanagement.googleapis.com",
    "serviceusage.googleapis.com",
    "sql-component.googleapis.com",
    "storage-api.googleapis.com",
    "storage-component.googleapis.com",
    "storage.googleapis.com",
    "telemetry.googleapis.com",
]


def required_apis():
    apis = []
    for line in (ROOT / "scripts" / "required-apis.txt").read_text().splitlines():
        token = line.split("#", 1)[0].strip()
        if token:
            apis.append(token)
    return apis


def positional_of(argv):
    """An argv without its --flags."""
    return [a for a in argv if not a.startswith("--")]


@dataclass
class Result:
    code: int
    stdout: str
    stderr: str
    calls: list
    state: dict

    @property
    def output(self):
        return self.stdout + self.stderr

    def argvs(self):
        return [c["argv"] for c in self.calls]

    def calls_starting(self, *prefix):
        return [
            c
            for c in self.calls
            if positional_of(c["argv"])[: len(prefix)] == list(prefix)
        ]


def empty_state():
    return {"enabled": list(DEFAULT_APIS)}


@pytest.fixture
def deploy(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(ROOT / "scripts", repo / "scripts")
    (repo / CLIENT_FILE).write_text('{"web": {}}')
    (tmp_path / "tmp").mkdir()
    state_path = tmp_path / "state.json"
    log_path = tmp_path / "calls.jsonl"
    path = os.pathsep.join(
        [str(FAKE_DIR), str(Path(sys.executable).parent), "/usr/bin", "/bin"]
    )
    assert shutil.which("gcloud", path=path) == str(FAKE_DIR / "gcloud")

    def run(state=None, args=(), env=None, stdin="", deploy_env=None):
        if state is not None:
            state_path.write_text(json.dumps(state))
        log_path.write_text("")
        if deploy_env is not None:
            (repo / "deploy.env").write_text(deploy_env)
        full_env = {
            "PATH": path,
            "HOME": str(tmp_path),
            "CLOUDSDK_CONFIG": str(tmp_path / "gcloud-config"),
            "TMPDIR": str(tmp_path / "tmp"),
            "FAKE_GCLOUD_STATE": str(state_path),
            "FAKE_GCLOUD_LOG": str(log_path),
            "DEPLOY_RETRY_DELAY": "0",
            "GCP_PROJECT_ID": "test-proj",
            "ALLOWED_USER_EMAIL": EMAIL,
            "APP_BASE_URL": "https://read.example.test",
        }
        for key, value in (env or {}).items():
            if value is None:
                full_env.pop(key, None)
            else:
                full_env[key] = value
        proc = subprocess.run(
            ["bash", str(repo / "scripts" / "deploy.sh"), *args],
            input=stdin,
            capture_output=True,
            text=True,
            env=full_env,
            cwd=tmp_path,
        )
        calls = [json.loads(line) for line in log_path.read_text().splitlines()]
        return Result(
            proc.returncode,
            proc.stdout,
            proc.stderr,
            calls,
            json.loads(state_path.read_text()),
        )

    run.repo = repo
    run.path = path
    return run


# --- Task 3: configuration, the API allowlist, dry run -----------------------


def test_every_call_names_the_project_and_is_quiet(deploy):
    # Fails if any call leans on gcloud's global default project or can prompt.
    result = deploy(empty_state(), args=["--yes"])
    assert result.code == 0, result.output
    assert result.calls
    for argv in result.argvs():
        assert "--project=test-proj" in argv, argv
        assert "--quiet" in argv, argv
        assert "config" not in argv, argv


def test_deploy_env_is_data_not_code(deploy, tmp_path):
    # Fails if deploy.env is sourced: the command substitution would run.
    result = deploy(
        empty_state(),
        args=["--yes"],
        env={"GCP_PROJECT_ID": None},
        deploy_env="GCP_PROJECT_ID=$(touch pwned)\n",
    )
    assert result.code != 0
    assert not (tmp_path / "pwned").exists()
    assert result.calls == []


def test_deploy_env_supplies_values(deploy):
    # Fails if deploy.env is ignored.
    result = deploy(
        empty_state(),
        args=["--yes"],
        env={"GCP_PROJECT_ID": None},
        deploy_env="# comment\n\nGCP_PROJECT_ID=from-file\n",
    )
    assert result.code == 0, result.output
    assert result.calls
    assert "--project=from-file" in result.argvs()[0]


@pytest.mark.parametrize(
    "value", ['"from-file"', "'from-file'", "from-file\r"], ids=["dq", "sq", "crlf"]
)
def test_deploy_env_refuses_quotes_and_carriage_returns(deploy, value):
    # Fails if a quoted or CRLF value is taken verbatim: the quote characters
    # or the CR would reach --project= and every derived name.
    result = deploy(
        empty_state(),
        args=["--yes"],
        env={"GCP_PROJECT_ID": None},
        deploy_env=f"GCP_PROJECT_ID={value}\n",
    )
    assert result.code != 0
    assert "plain value" in result.output or "LF endings" in result.output
    assert result.calls == []


def test_env_wins_over_deploy_env(deploy):
    # Fails if the file overwrites a value already in the environment.
    result = deploy(
        empty_state(), args=["--yes"], deploy_env="GCP_PROJECT_ID=from-file\n"
    )
    assert result.code == 0, result.output
    assert result.calls
    assert "--project=test-proj" in result.argvs()[0]


@pytest.mark.parametrize(
    "deploy_env, message",
    [
        ("GCP_PROJECT_ID GCP_REGION=foo\n", "unknown key"),
        ("\r\nGCP_PROJECT_ID=test-proj\n", "carriage return"),
    ],
    ids=["two-keys", "crlf-blank-line"],
)
def test_deploy_env_malformed_keys_are_named(deploy, deploy_env, message):
    # Fails if a key holding a space reaches ${!key} and bash dies with its
    # own error, or if a CRLF blank line is reported as "not KEY=VALUE".
    result = deploy(empty_state(), env={"GCP_PROJECT_ID": None}, deploy_env=deploy_env)
    assert result.code != 0
    assert message in result.output
    assert "indirect expansion" not in result.output
    assert result.calls == []


def test_malformed_deploy_env_line_is_not_echoed(deploy):
    # Fails if a line that is not KEY=VALUE is printed in the error: a stray
    # email address on its own line would reach the terminal.
    result = deploy(empty_state(), deploy_env=f"{EMAIL}\n")
    assert result.code != 0
    assert "line 1" in result.output
    assert EMAIL not in result.output
    assert result.calls == []


@pytest.mark.parametrize(
    "name, value",
    [
        ("APP_BASE_URL", "https://read.example.test,SECURE_COOKIES=false"),
        ("APP_BASE_URL", "https://"),
        ("APP_BASE_URL", "https://read.example.test/path"),
        ("APP_BASE_URL", "https://user@read.example.test"),
        ("GCP_PROJECT_ID", "Bad_Project"),
        ("SERVICE_NAME", "gmail&read"),
        ("SERVICE_NAME", "-x"),
        ("TOKEN_BUCKET", "a,b"),
        ("TOKEN_BUCKET", "-bucket"),
        ("GCP_REGION", "us central1"),
        ("EXTRA_KEEP_APIS", "--async"),
    ],
)
def test_malformed_settings_stop_the_run(deploy, name, value):
    # Fails if a setting that could split --set-env-vars on a comma, inject
    # into the sed that renders the alert policy, or pass as a gcloud flag
    # reaches any gcloud call.
    result = deploy(empty_state(), args=["--yes"], env={name: value})
    assert result.code != 0
    assert name in result.output or "API name" in result.output
    assert result.calls == []


def test_unknown_deploy_env_key_fails(deploy):
    result = deploy(empty_state(), args=["--yes"], deploy_env="PATH=/tmp\n")
    assert result.code != 0
    assert "PATH" in result.output
    assert result.calls == []


def test_missing_project_id_fails(deploy):
    result = deploy(empty_state(), env={"GCP_PROJECT_ID": None})
    assert result.code != 0
    assert "GCP_PROJECT_ID" in result.output
    assert result.calls == []


def test_non_https_base_url_fails(deploy):
    result = deploy(empty_state(), env={"APP_BASE_URL": "http://read.example.test"})
    assert result.code != 0
    assert "APP_BASE_URL" in result.output
    assert result.calls == []


def test_enables_only_missing_apis(deploy):
    # Fails if already-enabled APIs are enabled again, or a missing one is not.
    result = deploy(empty_state(), args=["--yes"])
    assert result.code == 0, result.output
    enabled_args = [
        api
        for c in result.calls_starting("services", "enable")
        for api in positional_of(c["argv"])[2:]
    ]
    missing = set(required_apis()) - set(DEFAULT_APIS)
    assert set(enabled_args) == missing


def test_disables_cloudapis_first(deploy):
    # Fails if the default bundle is not disabled before the APIs it holds on.
    result = deploy(empty_state(), args=["--yes"])
    disables = result.calls_starting("services", "disable")
    assert disables
    assert "cloudapis.googleapis.com" in disables[0]["argv"]


def test_only_required_apis_remain(deploy):
    # Fails if an unneeded API survives or a needed one is disabled.
    result = deploy(empty_state(), args=["--yes"])
    assert result.code == 0, result.output
    assert sorted(result.state["enabled"]) == sorted(required_apis())


def test_never_forces_disable(deploy):
    result = deploy(empty_state(), args=["--yes"])
    for argv in result.argvs():
        assert not any(a.startswith("--force") for a in argv), argv


def test_dependency_refusal_is_skipped(deploy):
    # Fails if a dependency refusal stops the run, or is not reported.
    state = empty_state()
    state["undisableable"] = {
        "bigquerystorage.googleapis.com": "ERROR: FAILED_PRECONDITION: "
        "Service bigquerystorage.googleapis.com is depended on by others."
    }
    result = deploy(state, args=["--yes"])
    assert result.code == 0, result.output
    assert "Skipped bigquerystorage.googleapis.com" in result.output
    assert "FAILED_PRECONDITION" in result.output


def test_other_disable_error_fails(deploy):
    # Fails if a permission error is swallowed as a skip.
    state = empty_state()
    state["undisableable"] = {
        "bigquery.googleapis.com": "ERROR: PERMISSION_DENIED: not allowed"
    }
    result = deploy(state, args=["--yes"])
    assert result.code != 0
    assert "PERMISSION_DENIED" in result.output


def test_disable_needs_confirmation(deploy):
    # Fails if APIs are disabled without the owner saying yes, or if saying
    # no stops the rest of the deploy.
    result = deploy(empty_state(), stdin="n\n")
    assert result.code == 0, result.output
    assert result.calls_starting("services", "disable") == []
    assert "bigquery.googleapis.com" in result.output
    assert len(result.calls_starting("run", "deploy")) == 1


def test_disable_proceeds_on_yes(deploy):
    # Fails if answering y at the prompt does not disable the unlisted APIs.
    result = deploy(empty_state(), stdin="y\n")
    assert result.code == 0, result.output
    assert "bigquery.googleapis.com" not in result.state["enabled"]


@pytest.mark.parametrize("skip", [0, 1], ids=["first-read", "cleanup-read"])
def test_failed_api_list_stops_the_run(deploy, skip):
    # Fails if a failed `services list` is read as "no APIs enabled": the
    # first read would then try to enable every API, and the read inside the
    # cleanup loop would end it early with the APIs still on, exit 0.
    state = empty_state()
    state["fail"] = [
        {
            "argv_prefix": ["services", "list"],
            "skip": skip,
            "stderr": "ERROR: PERMISSION_DENIED",
        }
    ]
    result = deploy(state, args=["--yes"])
    assert result.code != 0
    assert result.calls_starting("run", "deploy") == []
    if skip == 0:
        assert result.calls_starting("services", "enable") == []


def test_failed_monitoring_list_stops_the_run(deploy):
    # Fails if a failed policy list is read as "no policy", which creates a
    # second login alert next to the existing one.
    state = empty_state()
    state["fail"] = [
        {
            "argv_prefix": ["beta", "monitoring", "policies", "list"],
            "stderr": "ERROR: PERMISSION_DENIED",
        }
    ]
    result = deploy(state, args=["--yes"])
    assert result.code != 0
    assert result.calls_starting("beta", "monitoring", "policies", "create") == []


def test_failed_key_generation_creates_no_secret(deploy, tmp_path):
    # Fails if the Flask key is piped straight into gcloud: when openssl
    # fails, gcloud still runs and stores an empty secret that later runs
    # keep, because they never replace an existing secret.
    stub = tmp_path / "stub"
    stub.mkdir()
    openssl = stub / "openssl"
    openssl.write_text("#!/bin/sh\nexit 1\n")
    openssl.chmod(0o755)
    result = deploy(
        empty_state(), args=["--yes"], env={"PATH": f"{stub}{os.pathsep}{deploy.path}"}
    )
    assert result.code != 0
    assert "gmail-flask-secret" not in result.state.get("secrets", {})


def test_dry_run_on_bare_project(deploy):
    # Fails if a dry run reads from Storage or Monitoring before the run
    # would have enabled them, which real gcloud refuses.
    result = deploy({"enabled": ["serviceusage.googleapis.com"]}, args=["--dry-run"])
    assert result.code == 0, result.output
    assert "would run: gcloud storage buckets create" in result.output
    assert "would run: gcloud beta monitoring policies create" in result.output


def test_extra_keep_apis_are_kept(deploy):
    result = deploy(
        empty_state(),
        args=["--yes"],
        env={"EXTRA_KEEP_APIS": " bigquery.googleapis.com , "},
    )
    assert result.code == 0, result.output
    assert "bigquery.googleapis.com" in result.state["enabled"]


def test_inline_comment_in_allowlist(deploy):
    # Fails if an inline comment becomes part of an API name.
    allowlist = deploy.repo / "scripts" / "required-apis.txt"
    allowlist.write_text(
        allowlist.read_text() + "bigquery.googleapis.com  # kept for a test\n"
    )
    result = deploy(empty_state(), args=["--yes"])
    assert result.code == 0, result.output
    assert "bigquery.googleapis.com" in result.state["enabled"]


def test_dry_run_on_empty_project(deploy):
    # Fails if --dry-run changes anything, or stops before printing the plan.
    before = empty_state()
    result = deploy(before, args=["--dry-run"])
    assert result.code == 0, result.output
    assert result.calls
    assert mutating_calls(result) == []
    assert result.state["enabled"] == before["enabled"]
    assert "would run: gcloud services disable" in result.output


# --- Task 4: service accounts, bucket, secrets, IAM --------------------------

RUN_SA = "gmail-read-later-run@test-proj.iam.gserviceaccount.com"
BUILD_SA = "gmail-read-later-build@test-proj.iam.gserviceaccount.com"
SECRETS = ["gmail-oauth-client", "gmail-flask-secret", "gmail-allowed-email"]


def mutating_calls(result):
    return [argv for argv in result.argvs() if MUTATING & set(positional_of(argv))]


def test_creates_service_accounts_when_missing(deploy):
    # Fails if either service account is not created.
    result = deploy(empty_state(), args=["--yes"])
    assert result.code == 0, result.output
    assert sorted(result.state.get("service_accounts", [])) == sorted(
        [RUN_SA, BUILD_SA]
    )


def test_runtime_sa_has_no_project_role(deploy):
    # Fails if the app's own identity is granted anything project-wide.
    result = deploy(empty_state(), args=["--yes"])
    assert result.code == 0, result.output
    members = [m for _, m in result.state.get("project_bindings", [])]
    assert f"serviceAccount:{RUN_SA}" not in members


def test_build_sa_gets_run_builder(deploy):
    # Fails if the build identity cannot build the source deploy.
    result = deploy(empty_state(), args=["--yes"])
    assert result.code == 0, result.output
    assert ["roles/run.builder", f"serviceAccount:{BUILD_SA}"] in result.state.get(
        "project_bindings", []
    )


def test_runtime_sa_bindings(deploy):
    # Fails if the runtime SA cannot read a secret or use the token bucket.
    result = deploy(empty_state(), args=["--yes"])
    assert result.code == 0, result.output
    member = f"serviceAccount:{RUN_SA}"
    assert sorted(result.state.get("secrets", {})) == sorted(SECRETS)
    assert "test-proj-token" in result.state.get("buckets", {})
    for name in SECRETS:
        assert ["roles/secretmanager.secretAccessor", member] in result.state[
            "secrets"
        ][name]["bindings"], name
    bucket = result.state["buckets"]["test-proj-token"]["bindings"]
    assert ["roles/storage.objectAdmin", member] in bucket
    assert ["roles/storage.legacyBucketReader", member] in bucket


def test_creates_private_bucket_when_missing(deploy):
    # Fails if the token bucket is created public-capable or elsewhere.
    result = deploy(empty_state(), args=["--yes"])
    assert result.code == 0, result.output
    assert "test-proj-token" in result.state.get("buckets", {})
    bucket = result.state["buckets"]["test-proj-token"]
    assert bucket == {
        "project": "test-proj",
        "location": "us-central1",
        "ubla": "True",
        "pap": "enforced",
        "bindings": bucket["bindings"],
    }


@pytest.mark.parametrize(
    "bucket, reason",
    [
        ({"project": "other-proj", "ubla": "True", "pap": "enforced"}, "another"),
        ({"project": "test-proj", "ubla": "False", "pap": "enforced"}, "uniform"),
        ({"project": "test-proj", "ubla": "True", "pap": "inherited"}, "public"),
    ],
)
def test_existing_bucket_must_be_ours_and_hardened(deploy, bucket, reason):
    # Fails if the token is stored in a bucket we do not own or that could
    # be made public.
    state = empty_state()
    state["buckets"] = {
        "test-proj-token": {**bucket, "location": "us-central1", "bindings": []}
    }
    result = deploy(state, args=["--yes"])
    assert result.code != 0
    assert reason in result.output.lower()
    assert result.calls_starting("storage", "buckets", "create") == []


def test_bucket_found_in_a_long_list(deploy):
    # Fails if the bucket check pipes `buckets list` into `grep -q`: grep
    # stops at the first match, the producer dies of SIGPIPE, pipefail turns
    # that into "not found", and the run dies saying the bucket is not ours.
    state = empty_state()
    hardened = {"location": "us-central1", "ubla": "True", "pap": "enforced"}
    state["buckets"] = {
        "test-proj-token": {"project": "test-proj", **hardened, "bindings": []}
    }
    for i in range(20000):
        state["buckets"][f"filler-bucket-{i:05d}"] = {
            "project": "test-proj",
            **hardened,
            "bindings": [],
        }
    result = deploy(state, args=["--yes"])
    assert result.code == 0, result.output
    assert "another project" not in result.output


def test_creates_missing_secrets_via_stdin(deploy):
    # Fails if a secret value goes on argv, or carries a trailing newline.
    result = deploy(empty_state(), args=["--yes"])
    assert result.code == 0, result.output
    assert sorted(result.state.get("secrets", {})) == sorted(SECRETS)
    secrets = result.state["secrets"]
    assert secrets["gmail-allowed-email"]["data"] == EMAIL
    assert re.fullmatch(r"[0-9a-f]{64}", secrets["gmail-flask-secret"]["data"])
    assert secrets["gmail-oauth-client"]["data"] == '{"web": {}}'
    for call in result.calls_starting("secrets", "create"):
        name = positional_of(call["argv"])[2]
        if name == "gmail-oauth-client":
            assert f"--data-file={deploy.repo / CLIENT_FILE}" in call["argv"]
        else:
            assert "--data-file=-" in call["argv"]
    for argv in result.argvs():
        assert not any(EMAIL in a for a in argv), argv


def test_existing_secrets_are_left_alone(deploy):
    # Fails if a rerun overwrites a secret, which would rotate the Flask key
    # and sign everyone out.
    first = deploy(empty_state(), args=["--yes"])
    assert "gmail-flask-secret" in first.state.get("secrets", {})
    key = first.state["secrets"]["gmail-flask-secret"]["data"]
    second = deploy(args=["--yes"])
    assert second.code == 0, second.output
    assert second.calls_starting("secrets", "create") == []
    assert second.state["secrets"]["gmail-flask-secret"]["data"] == key


def test_email_required_when_creating_its_secret(deploy):
    # Fails if a missing email silently creates a blank gate secret (KI-22).
    result = deploy(empty_state(), args=["--yes"], env={"ALLOWED_USER_EMAIL": None})
    assert result.code != 0
    assert "ALLOWED_USER_EMAIL" in result.output
    assert "gmail-allowed-email" not in result.state.get("secrets", {})


@pytest.mark.parametrize("value", ["", "   ", "no-at-sign", "a@b"])
def test_malformed_email_always_fails(deploy, value):
    # Fails if a blank or malformed email is accepted, even when the secret
    # already exists and nothing would use it.
    deploy(empty_state(), args=["--yes"])
    result = deploy(args=["--yes"], env={"ALLOWED_USER_EMAIL": value})
    assert result.code != 0
    assert "ALLOWED_USER_EMAIL" in result.output


def test_email_not_needed_once_secret_exists(deploy):
    # Fails if a redeploy demands the email when nothing needs creating.
    deploy(empty_state(), args=["--yes"])
    result = deploy(args=["--yes"], env={"ALLOWED_USER_EMAIL": None})
    assert result.code == 0, result.output


@pytest.mark.parametrize("files", [[], [CLIENT_FILE, "client_secret_2-y.json"]])
def test_client_file_errors(deploy, files):
    # Fails if the client secret is created from no file or the wrong one.
    (deploy.repo / CLIENT_FILE).unlink()
    for name in files:
        (deploy.repo / name).write_text('{"web": {}}')
    result = deploy(empty_state(), args=["--yes"])
    assert result.code != 0
    assert "client_secret_*.json" in result.output
    for name in files:
        assert name in result.output
    assert "gmail-oauth-client" not in result.state.get("secrets", {})


@pytest.mark.parametrize("args", [["--yes"], ["--dry-run"]])
def test_output_never_contains_the_email(deploy, args):
    result = deploy(empty_state(), args=args)
    assert result.code == 0, result.output
    assert EMAIL not in result.output


def test_rerun_is_quiet(deploy):
    # Fails if a second run against a built project changes anything.
    first = deploy(empty_state(), args=["--yes"])
    assert first.code == 0, first.output
    second = deploy(args=["--yes"])
    assert second.code == 0, second.output
    assert [positional_of(a)[:2] for a in mutating_calls(second)] == [["run", "deploy"]]


def test_dry_run_plans_every_create(deploy):
    # Fails if a dry run on an empty project stops early or hides a create.
    result = deploy(empty_state(), args=["--dry-run"])
    assert result.code == 0, result.output
    assert mutating_calls(result) == []
    for line in [
        "would run: gcloud iam service-accounts create gmail-read-later-run",
        "would run: gcloud iam service-accounts create gmail-read-later-build",
        "would run: gcloud storage buckets create gs://test-proj-token",
        "would run: gcloud secrets create gmail-flask-secret",
        f"--member=serviceAccount:{RUN_SA}",
        f"--member=serviceAccount:{BUILD_SA}",
    ]:
        assert line in result.output, line


# --- Task 5: upload filter, deploy, login alert -------------------------------

CHANNEL_NAME = "Gmail Read Later login alerts"
POLICY_NAME = "Gmail Read Later — Login Event"


def test_gcloudignore_excludes_secrets():
    # Fails if a source deploy could upload a credential, or the git history
    # (an explicit .gcloudignore drops gcloud's default .git rule).
    path = ROOT / ".gcloudignore"
    assert path.is_file()
    lines = path.read_text().splitlines()
    for pattern in [
        "#!include:.gitignore",
        ".git",
        ".gcloudignore",
        "client_secret_*.json",
        "token*.json",
        "credentials*",
        "deploy.env",
        ".env",
        "deploy.env.*",
        ".env.*",
        "*.old-project.json",
    ]:
        assert pattern in lines, pattern


def git_ignores(tmp_path, path):
    """Whether the repo's .gitignore ignores `path`, judged in a scratch repo,
    so the answer does not depend on what this checkout tracks."""
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    repo = tmp_path / "ignore-check"
    repo.mkdir(exist_ok=True)
    shutil.copy(ROOT / ".gitignore", repo / ".gitignore")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    proc = subprocess.run(["git", "check-ignore", "-q", "--no-index", path], cwd=repo)
    assert proc.returncode in (0, 1)
    return proc.returncode == 0


def test_alert_template_is_tracked(tmp_path):
    # Fails if *.json in .gitignore swallows the alert policy template. A
    # check in this checkout would pass anyway, because git never reports a
    # tracked file as ignored.
    assert not git_ignores(tmp_path, "scripts/login-alert.json")


@pytest.mark.parametrize(
    "path, ignored",
    [
        ("deploy.env.bak", True),
        (".env.local", True),
        ("deploy.env.example", False),
        (".env.example", False),
    ],
)
def test_env_file_variants_are_ignored(tmp_path, path, ignored):
    # Fails if a backup or variant of a settings file can be committed, or if
    # the committed examples are ignored.
    assert git_ignores(tmp_path, path) == ignored


def test_dockerignore_excludes_secret_variants():
    # Fails if the image's build context can take a token backup or a
    # settings-file variant that .gcloudignore already excludes.
    lines = (ROOT / ".dockerignore").read_text().splitlines()
    for pattern in ["token*.json", "*.old-project.json", "deploy.env*", ".env*"]:
        assert pattern in lines, pattern


def test_deploy_flags(deploy):
    # Fails if the service deploys with the wrong identity, scale or config.
    result = deploy(empty_state(), args=["--yes"])
    assert result.code == 0, result.output
    calls = result.calls_starting("run", "deploy")
    assert len(calls) == 1
    argv = calls[0]["argv"]
    assert positional_of(argv)[2] == "gmail-read-later"
    for flag in [
        f"--source={deploy.repo}",
        "--region=us-central1",
        "--allow-unauthenticated",
        "--min=0",
        "--max=1",
        "--memory=512Mi",
        f"--service-account={RUN_SA}",
        f"--build-service-account=projects/test-proj/serviceAccounts/{BUILD_SA}",
        "--set-secrets=/secrets/credentials.json=gmail-oauth-client:latest,"
        "FLASK_SECRET_KEY=gmail-flask-secret:latest,"
        "ALLOWED_USER_EMAIL=gmail-allowed-email:latest",
        "--set-env-vars=SECURE_COOKIES=true,TOKEN_GCS_BUCKET=test-proj-token,"
        "CREDENTIALS_FILE=/secrets/credentials.json,"
        "APP_BASE_URL=https://read.example.test",
    ]:
        assert flag in argv, flag


@pytest.mark.parametrize("failures, code", [(2, 0), (3, 1)])
def test_deploy_retries_then_fails(deploy, failures, code):
    # Fails if a deploy hit by IAM propagation is not retried, or is retried
    # without limit.
    state = empty_state()
    state["fail"] = [
        {"argv_prefix": ["run", "deploy"], "remaining": failures, "stderr": "ERROR"}
    ]
    result = deploy(state, args=["--yes"])
    assert (result.code != 0) == bool(code), result.output
    assert len(result.calls_starting("run", "deploy")) == 3


def test_channel_created_from_file(deploy):
    # Fails if the email reaches argv or output instead of a private file.
    result = deploy(empty_state(), args=["--yes"])
    assert result.code == 0, result.output
    calls = result.calls_starting("beta", "monitoring", "channels", "create")
    assert len(calls) == 1
    content = json.loads(calls[0]["files"]["channel-content-from-file"])
    assert content == {
        "type": "email",
        "displayName": CHANNEL_NAME,
        "labels": {"email_address": EMAIL},
    }
    assert EMAIL not in result.output
    assert list((deploy.repo.parent / "tmp").iterdir()) == []


def test_policy_rendered_and_created(deploy):
    # Fails if the policy keeps a placeholder or watches the wrong log.
    result = deploy(empty_state(), args=["--yes"])
    assert result.code == 0, result.output
    calls = result.calls_starting("beta", "monitoring", "policies", "create")
    assert len(calls) == 1
    text = calls[0]["files"]["policy-from-file"]
    assert "@" not in text
    policy = json.loads(text)
    assert policy["displayName"] == POLICY_NAME
    assert policy["notificationChannels"] == [
        "projects/test-proj/notificationChannels/123"
    ]
    log_filter = policy["conditions"][0]["conditionMatchedLog"]["filter"]
    for part in [
        'resource.type="cloud_run_revision"',
        'resource.labels.service_name="gmail-read-later"',
        'logName="projects/test-proj/logs/run.googleapis.com%2Fstdout"',
        'textPayload:"login-event authenticated_user="',
    ]:
        assert part in log_filter, part


def test_existing_channel_reused_without_email(deploy):
    # Fails if a lost policy cannot be recreated without the email.
    first = deploy(empty_state(), args=["--yes"])
    assert first.code == 0, first.output
    state = first.state
    state["policies"] = []
    result = deploy(state, args=["--yes"], env={"ALLOWED_USER_EMAIL": None})
    assert result.code == 0, result.output
    assert result.calls_starting("beta", "monitoring", "channels", "create") == []
    calls = result.calls_starting("beta", "monitoring", "policies", "create")
    assert len(calls) == 1
    assert "notificationChannels/123" in calls[0]["files"]["policy-from-file"]


@pytest.mark.parametrize(
    "key, display", [("channels", CHANNEL_NAME), ("policies", POLICY_NAME)]
)
def test_ambiguous_channel_or_policy_fails(deploy, key, display):
    # Fails if the script guesses between two resources with one name.
    state = empty_state()
    state[key] = [
        {"name": f"projects/test-proj/x/{n}", "displayName": display} for n in (1, 2)
    ]
    result = deploy(state, args=["--yes"])
    assert result.code != 0
    assert display in result.output


def test_dry_run_plans_deploy_and_alert(deploy):
    # Fails if a dry run deploys, or hides the alert it would create.
    result = deploy(empty_state(), args=["--dry-run"])
    assert result.code == 0, result.output
    assert mutating_calls(result) == []
    assert "would run: gcloud run deploy gmail-read-later" in result.output
    assert "would run: gcloud beta monitoring channels create" in result.output
    assert "<to be created>" in result.output
