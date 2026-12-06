"""scripts/deploy.sh, run for real against a strict fake gcloud.

The fake (tests/fake_gcloud/gcloud) keeps a JSON state of the "project" and
logs every call, so these tests assert on what the script asked gcloud to
do, and a second run sees what the first one created.
"""

import json
import os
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
VERBS = {
    "list",
    "describe",
    "get-iam-policy",
    "enable",
    "disable",
    "create",
    "add-iam-policy-binding",
    "deploy",
}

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

    def positional(self):
        return [positional_of(argv) for argv in self.argvs()]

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


def test_env_wins_over_deploy_env(deploy):
    # Fails if the file overwrites a value already in the environment.
    result = deploy(
        empty_state(), args=["--yes"], deploy_env="GCP_PROJECT_ID=from-file\n"
    )
    assert result.code == 0, result.output
    assert result.calls
    assert "--project=test-proj" in result.argvs()[0]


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
    # Fails if APIs are disabled without the owner saying yes.
    result = deploy(empty_state(), stdin="n\n")
    assert result.calls_starting("services", "disable") == []
    assert "bigquery.googleapis.com" in result.output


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
    verbs = {next(t for t in p if t in VERBS) for p in result.positional()}
    assert verbs <= {"list", "describe", "get-iam-policy"}, verbs
    assert result.state["enabled"] == before["enabled"]
    assert "would run: gcloud services disable" in result.output
