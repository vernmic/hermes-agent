"""R1/R2 regressions (Codex review HERMES-1129): the pre_skill_write judgment must hold
the same skill locks the mutation takes, and a batch must carry its effective skill
identities into the proposal. Each test FAILS on a11886d1b2 and passes after the fix."""
import json
import threading
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import pytest

from tools import skill_manager_tool as smt
from tools.skill_manager_tool import skill_manage

VALID = "---\nname: %s\ndescription: t\n---\n\n# T\n\nold rule\n"


@contextmanager
def _skill_dir(tmp_path):
    with patch("tools.skill_manager_tool._skills_dir", return_value=tmp_path), \
         patch("tools.skills_tool._skills_dir", return_value=tmp_path), \
         patch("agent.skill_utils.get_all_skills_dirs", return_value=[tmp_path]):
        yield


def _jev_shaped_preview(root):
    """The identity rule of jev_gate.write_gate.preview: an op's name, else the proposal's;
    read the package from disk. A proposal without identity raises, as the real one does."""

    def preview(proposal):
        ops = proposal.get("operations") or [proposal]
        out = {}
        for op in ops:
            nm = op.get("name") or proposal.get("name")
            if not nm:
                raise ValueError("Proposal has no skill identity")
            d = root / nm
            if not d.exists():
                cand = root / (op.get("category") or "") / nm
                d = cand if cand.exists() else d
            files = {p.relative_to(d).as_posix(): p.read_text()
                     for p in d.rglob("*") if p.is_file()} if d.exists() else {}
            out.setdefault(nm, {"existing_files": files})
        return out

    return preview


@pytest.fixture
def env(tmp_path, monkeypatch):
    # The skills root is <tmp>/skills so a child process with HERMES_HOME=<tmp> resolves the
    # same directory this process patches (_skills_dir() = $HERMES_HOME/skills).
    root = tmp_path / "skills"
    root.mkdir()
    monkeypatch.setattr("tools.skill_write_policy.required", lambda: False)
    monkeypatch.setattr(smt, "_apply_skill_write_gate", lambda *a, **k: None)
    monkeypatch.setattr(smt, "_background_review_preflight", lambda *a, **k: None)
    monkeypatch.setattr(smt, "_record_success", lambda *a, **k: None)
    monkeypatch.setattr("hermes_cli.plugins.has_hook", lambda n: n == "pre_skill_write")
    with _skill_dir(root):
        yield root


ALLOW = [{"action": "allow", "gate": {"disposition": "gate_pass"}}]


WRITER = '''
import os
from tools.skill_manager_tool import skill_manage
open(os.environ['JEV_GO'], 'w').write('go')
res = skill_manage(action='write_file', name=os.environ['JEV_SKILL'],
                   file_path='references/policy.md', file_content=os.environ['JEV_TEXT'])
open(os.environ['JEV_DONE'], 'w').write(res)
'''


def _start_writer(home, skill, text, go, done):
    """A SEPARATE PROCESS writer: the mutation lock is a cross-process lock, so only
    another process exercises it the way the host's lanes do."""
    import subprocess
    import sys
    import os

    repo = Path(__file__).resolve().parents[2]
    env = dict(os.environ, HERMES_HOME=str(home), PYTHONPATH=str(repo),
               JEV_GO=str(go), JEV_DONE=str(done), JEV_SKILL=skill, JEV_TEXT=text)
    return subprocess.Popen([sys.executable, "-c", WRITER], cwd=str(repo), env=env)


def _wait_for(path, timeout=5.0):
    import time

    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if path.exists():
            return True
        time.sleep(0.02)
    return False


def test_flat_judgment_holds_the_mutation_lock(env, monkeypatch):
    """A concurrent PROCESS writer aimed at a SUPPORT file cannot land between the judged
    base and the patched write: the judgment runs under the same per-skill lock."""
    root = env
    skill = root / "sample"
    skill.mkdir()
    (skill / "SKILL.md").write_text(VALID % "sample")
    (skill / "references").mkdir()
    support = skill / "references" / "policy.md"
    support.write_text("old approved context\n")
    preview = _jev_shaped_preview(root)
    judged = {}
    go = root.parent / "writer.go"
    done = root.parent / "writer.done"
    proc = []

    def hook(name, **kw):
        judged["support"] = preview(kw["proposal"])["sample"]["existing_files"]["references/policy.md"]
        proc.append(_start_writer(root.parent, "sample", "changed unjudged context\n", go, done))
        assert _wait_for(go), "writer process never started"
        import time

        end = time.monotonic() + 2.0
        judged["landed"] = False
        while time.monotonic() < end:
            if support.read_text() == "changed unjudged context\n":
                judged["landed"] = True
                break
            time.sleep(0.02)
        return ALLOW

    monkeypatch.setattr("hermes_cli.plugins.invoke_hook", hook)
    res = json.loads(skill_manage(action="patch", name="sample", old_string="old rule",
                                  new_string="new rule"))
    assert res.get("success"), res
    assert judged["support"] == "old approved context\n"
    assert not judged["landed"], "the concurrent writer landed while the base was under judgment"
    assert proc and _wait_for(done), "writer process never finished after the lock released"
    assert support.read_text() == "changed unjudged context\n"
    assert "new rule" in (skill / "SKILL.md").read_text()
    proc[0].wait(10)


def test_batch_judgment_holds_every_target_lock(env, monkeypatch):
    two = env
    for nm in ("alpha", "beta"):
        d = two / nm
        d.mkdir()
        (d / "SKILL.md").write_text(VALID % nm)
        (d / "references").mkdir()
        (d / "references" / "policy.md").write_text("old\n")
    go = two.parent / "writer.go"
    done = two.parent / "writer.done"
    proc = []
    landed = {}

    def hook(name, **kw):
        proc.append(_start_writer(two.parent, "alpha", "drift\n", go, done))
        assert _wait_for(go), "writer process never started"
        import time

        end = time.monotonic() + 2.0
        landed["alpha"] = False
        while time.monotonic() < end:
            if (two / "alpha" / "references" / "policy.md").read_text() == "drift\n":
                landed["alpha"] = True
                break
            time.sleep(0.02)
        return ALLOW

    monkeypatch.setattr("hermes_cli.plugins.invoke_hook", hook)
    ops = [
        {"action": "patch", "name": "alpha", "old_string": "old rule", "new_string": "one"},
        {"action": "patch", "name": "beta", "old_string": "old rule", "new_string": "two"},
    ]
    res = json.loads(skill_manage(action="patch", name="alpha", operations=ops))
    assert res.get("success"), res
    assert not landed.get("alpha"), "a target lock was not held during the batch judgment"
    assert proc and _wait_for(done), "writer process never finished after the batch released"
    assert "one" in (two / "alpha" / "SKILL.md").read_text()
    assert "two" in (two / "beta" / "SKILL.md").read_text()
    proc[0].wait(10)

def test_default_name_batch_identity_reaches_the_preview(env, monkeypatch):
    root = env
    preview = _jev_shaped_preview(root)
    seen = []

    def hook(name, **kw):
        seen.append(kw["proposal"])
        preview(kw["proposal"])  # raises without a skill identity
        return ALLOW

    monkeypatch.setattr("hermes_cli.plugins.invoke_hook", hook)
    res = json.loads(skill_manage(action="create", name="batch-default",
                                  operations=[{"action": "create",
                                               "content": VALID % "batch-default"}]))
    assert res.get("success"), res
    assert (root / "batch-default" / "SKILL.md").exists()
    assert seen and seen[0]["operations"][0]["name"] == "batch-default"


def test_sole_delete_batch_carries_its_identity(env, monkeypatch):
    root = env
    d = root / "gone"
    d.mkdir()
    (d / "SKILL.md").write_text(VALID % "gone")
    preview = _jev_shaped_preview(root)

    def hook(name, **kw):
        preview(kw["proposal"])
        return ALLOW

    monkeypatch.setattr("hermes_cli.plugins.invoke_hook", hook)
    res = json.loads(skill_manage(action="delete", name="gone",
                                  operations=[{"action": "delete"}]))
    assert res.get("success"), res
    assert not d.exists()