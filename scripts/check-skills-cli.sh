#!/bin/sh
set -eu

# Smoke a clean install, not the Codex or Claude Code chat that runs this gate.
unset CODEX_THREAD_ID GROK_SESSION_ID GROK_LEADER_SOCKET CLAUDE_CODE_SESSION_ID \
  CLAUDE_CODE_MESSAGING_SOCKET CLAUDE_CODE_MESSAGING_TOKEN

repo_root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
install_root=$(mktemp -d "${TMPDIR:-/tmp}/rotnov skills-cli.XXXXXX")
install_root=$(CDPATH='' cd -- "$install_root" && pwd -P)
# No smoke invocation may discover the owner's shared machine login.
export QUORUM_PROFILE_ROOT="$install_root/machine-profiles"

cleanup() {
  rm -rf -- "$install_root"
}
trap cleanup EXIT HUP INT TERM

if ! command -v uv >/dev/null 2>&1; then
  echo "error: uv is required; install the version declared in pyproject.toml" >&2
  exit 1
fi

uv_bin=$(command -v uv)
(
  cd "$repo_root"
  "$uv_bin" --version >/dev/null
)

(
  cd "$install_root"
  npx --yes "skills@>=1.7.4" add "$repo_root" --list >/dev/null
)

# Verify global copy-install with an isolated home and npm/Git configuration.
# The updater's internal project-local staging command remains unchanged.
"$uv_bin" run --no-project --python 3.12 python - "$repo_root" "$install_root" <<'PY'
from pathlib import Path
import json
import subprocess
import sys

repo, temporary = map(Path, sys.argv[1:])
sys.path.insert(0, str(repo / 'skills/quorum/scripts'))
from quorum_update import child_environment, content_hash
stage = temporary / 'global-install'
stage.mkdir(mode=0o700)
env = child_environment(stage)
env['QUORUM_PROFILE_ROOT'] = str(stage / 'machine-profiles')
command = ['npx', '--yes', 'skills@>=1.7.4', 'add', str(repo), '--skill', 'quorum',
           '-a', 'claude-code', 'codex', '--copy', '-g', '-y']
subprocess.run(command, cwd=stage, env=env, check=True, stdout=subprocess.DEVNULL, timeout=180)
for relative in ('.agents/skills/quorum', '.claude/skills/quorum'):
    installed = Path(env['HOME']) / relative
    assert installed.is_dir() and not installed.is_symlink()
    assert content_hash(installed) == content_hash(repo / 'skills/quorum')
    result = subprocess.run([sys.executable, str(installed / 'scripts/quorum.py'),
                             '--state', str(stage / relative.split('/')[0]), 'status'],
                            cwd=stage, env=env, capture_output=True, check=True, timeout=30)
    assert json.loads(result.stdout)['data']['configured'] is False
print('Pinned isolated global Quorum copy-install: valid')
PY

learning_install_root=""
for skill_dir in "$repo_root"/skills/*; do
  [ -d "$skill_dir" ] || continue
  skill_name=$(basename "$skill_dir")
  skill_install_root="$install_root/$skill_name"
  mkdir -p "$skill_install_root"

  (
    cd "$skill_install_root"
    npx --yes "skills@>=1.7.4" add "$repo_root" \
      --skill "$skill_name" -a claude-code codex --copy -y >/dev/null
  )

  test -f "$skill_install_root/.claude/skills/$skill_name/SKILL.md"
  test -f "$skill_install_root/.agents/skills/$skill_name/SKILL.md"
  test "$(find "$skill_install_root/.claude/skills" \
    -mindepth 1 -maxdepth 1 -type d | wc -l | tr -d ' ')" -eq 1
  test "$(find "$skill_install_root/.agents/skills" \
    -mindepth 1 -maxdepth 1 -type d | wc -l | tr -d ' ')" -eq 1

  if [ "$skill_name" = "quorum" ]; then
    for client_skill in "$skill_install_root/.claude/skills/quorum" \
      "$skill_install_root/.agents/skills/quorum"; do
      (
        cd "$install_root"
        "$uv_bin" run --no-project --python 3.12 \
          "$client_skill/scripts/quorum.py" --state "$skill_install_root/state" status \
          >"$skill_install_root/quorum-status.json"
        "$uv_bin" run --no-project --python 3.12 python - \
          "$skill_install_root/quorum-status.json" <<'PY'
import json
import pathlib
import sys
result = json.loads(pathlib.Path(sys.argv[1]).read_text())
assert result["ok"] and result["data"]["live_agents"] == "disabled"
assert result["data"]["worker"] == "offline"
PY
        "$uv_bin" run --no-project --python 3.12 \
          "$client_skill/scripts/quorum.py" --state "$skill_install_root/state" listen status \
          >"$skill_install_root/listener-status.json"
        "$uv_bin" run --no-project --python 3.12 python - \
          "$skill_install_root/listener-status.json" <<'PY'
import json
import pathlib
import sys
result = json.loads(pathlib.Path(sys.argv[1]).read_text())
assert result["ok"] and result["data"]["listener"] == "offline"
assert result["data"]["handled"] == 0
PY
        "$uv_bin" run --no-project --python 3.12 \
          "$client_skill/scripts/quorum.py" --state "$skill_install_root/state" \
          session --session-id 11111111-1111-4111-8111-111111111111 status \
          >"$skill_install_root/session-status.json"
        "$uv_bin" run --no-project --python 3.12 python - \
          "$skill_install_root/session-status.json" <<'PY'
import json
import pathlib
import sys
result = json.loads(pathlib.Path(sys.argv[1]).read_text())
assert result["ok"] and result["data"]["listener"] == "offline"
assert result["data"]["mode"] == "native_codex_session"
PY
        if "$uv_bin" run --no-project --python 3.12 \
          "$client_skill/scripts/quorum.py" --state "$skill_install_root/state" \
          join amplifier --role backend >"$skill_install_root/quorum-failure.json"; then
          echo "error: unconfigured quorum join unexpectedly succeeded" >&2
          exit 1
        fi
        "$uv_bin" run --no-project --python 3.12 python - \
          "$skill_install_root/quorum-failure.json" <<'PY'
import json
import pathlib
import sys
result = json.loads(pathlib.Path(sys.argv[1]).read_text())
assert result == {"ok": False, "code": "service_not_configured", "data": {}}
PY
        "$uv_bin" run --no-project --python 3.12 python - \
          "$client_skill" "$skill_install_root/state" <<'PY'
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(sys.argv[1]) / "scripts"))
from quorum_auth import CredentialStore
from quorum_invitations import create_id_invitation
from quorum_api import ServiceConfig
import uuid

assert (pathlib.Path(sys.argv[1]) / "references/invite.md").is_file()
assert (pathlib.Path(sys.argv[1]) / "references/join.md").is_file()
class IdApi:
    def call(self, operation, payload, request_id=None):
        if operation == "quorum_lookup": return {"quorum_id": "synthetic-quorum"}
        if operation == "quorum_check_owner": return True
        assert operation == "invite_create_id"
        return {"invite_id": str(uuid.UUID(int=1)), "expires_at": "synthetic-expiry"}
invitation = create_id_invitation(IdApi(), ServiceConfig("https://example.invalid", "sb_publishable_synthetic"),
                                  "team", "123", "synthetic-request")
assert invitation["invite_id"] in invitation["session_prompt"]
assert "rotnov/skills" in invitation["session_prompt"]
assert "references/join.md" in invitation["session_prompt"]
assert "token" not in invitation

root = pathlib.Path(sys.argv[2]) / "credentials"
store = CredentialStore(root=root)
session = {"access_token": "synthetic-access", "refresh_token": "synthetic-refresh"}
store.save("https://example.invalid", session)
assert CredentialStore(root=root).load("https://example.invalid") == session
assert CredentialStore(root=root).load("https://other.invalid") is None
store.delete("https://example.invalid")
assert store.load("https://example.invalid") is None
store.save("https://example.invalid", session)
next(root.iterdir()).write_text("{broken")
try:
    store.load("https://example.invalid")
except ValueError as error:
    assert str(error) == "credential_store_unavailable"
else:
    raise AssertionError("corrupt installed credential store was accepted")
store.delete("https://example.invalid")
PY
        "$uv_bin" run --no-project --python 3.12 python - \
          "$client_skill" "$repo_root" "$skill_install_root/update-cache" <<'PY'
from pathlib import Path
import subprocess
import sys

installed, source, cache = map(Path, sys.argv[1:])
sys.path.insert(0, str(installed / 'scripts'))
from quorum_update import content_hash, refresh

before = content_hash(installed)
def local_source_run(command, **kwargs):
    if command[1:4] == ['--yes', 'skills@>=1.7.4', 'add']:
        assert command[4] == 'rotnov/skills'
        # Only the source locator is redirected to the candidate under review.
        # The pinned official CLI and uv staging/validation run unchanged.
        command = [*command[:4], str(source), *command[5:]]
        kwargs['env']['NPM_CONFIG_CACHE'] = str(Path.home() / '.npm')
    return subprocess.run(command, **kwargs)

engine = 'claude' if '.claude' in installed.parts else 'codex'
result = refresh(installed, cache, engine, run=local_source_run)
selected = Path(result['skill_dir'])
assert selected.is_file() is False and selected.is_dir()
assert selected.is_relative_to(cache.resolve())
assert content_hash(selected) == before == content_hash(installed)
assert result['status'] == 'current'
assert not (selected / '.venv').exists()
assert not (selected / 'credentials').exists()
PY
      )
    done
  fi

  if [ "$skill_name" = "learning" ]; then
    learning_install_root=$skill_install_root
  fi
done

test -n "$learning_install_root"

claude_harvest="$learning_install_root/.claude/skills/learning/scripts/harvest.py"
codex_harvest="$learning_install_root/.agents/skills/learning/scripts/harvest.py"
test -f "$claude_harvest"
test -f "$codex_harvest"
test ! -e "$learning_install_root/.claude/skills/learning/scripts/recording.py"

smoke_home="$install_root/harvest home"
smoke_state="$install_root/harvest state"
mkdir -p "$smoke_home"

for harvest in "$claude_harvest" "$codex_harvest"; do
  LEARNING_HOME="$smoke_home" LEARNING_STATE_DIR="$smoke_state" \
    "$uv_bin" run --no-project --python 3.12 "$harvest" status |
    grep -q '"run_in_progress": false'
  LEARNING_HOME="$smoke_home" LEARNING_STATE_DIR="$smoke_state" \
    "$uv_bin" run --no-project --python 3.12 "$harvest" discover |
    grep -q '"sessions": \[\]'
  test ! -e "$(dirname "$harvest")/__pycache__"
done

echo "Pinned skills.sh CLI discovery, cross-client installation, and harvest helper: valid"
