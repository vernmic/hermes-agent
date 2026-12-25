"""R1/R2 regressions (Codex review HERMES-1129): the pre_skill_write judgment must hold
the same skill locks the mutation takes, and a batch must carry its effective skill
identities into the proposal. Each test FAILS on a11886d1b2 and passes after the fix."""
import json
import threading
from contextlib import contextmanager
import pathlib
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
            files = {p.relative_to(d).as_posix(): p.read_text(encoding="utf-8-sig")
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
    monkeypatch.setattr(smt, "_record_success", lambda *a, **k: (lambda: None))
    monkeypatch.setattr("hermes_cli.plugins.has_hook", lambda n: n == "pre_skill_write")
    with _skill_dir(root):
        yield root


ALLOW = [{"action": "allow", "gate": {"disposition": "gate_pass"}}]


WRITER = '''
import os
from tools.skill_manager_tool import skill_manage
open(os.environ['JEV_READY'], 'w', encoding='utf-8').write('ready')
open(os.environ['JEV_GO'], 'w', encoding='utf-8').write('go')
res = skill_manage(action='write_file', name=os.environ['JEV_SKILL'],
                   file_path='references/policy.md', file_content=os.environ['JEV_TEXT'])
open(os.environ['JEV_DONE'], 'w', encoding='utf-8').write(res)
'''


def _start_writer(home, skill, text, go, done):
    """A SEPARATE PROCESS writer: the mutation lock is a cross-process lock, so only
    another process exercises it the way the host's lanes do."""
    import subprocess
    import sys
    import os

    repo = Path(__file__).resolve().parents[2]
    env = dict(os.environ, HERMES_HOME=str(home), PYTHONPATH=str(repo),
               JEV_GO=str(go), JEV_DONE=str(done), JEV_READY=str(go) + ".ready",
               JEV_SKILL=skill, JEV_TEXT=text)
    proc = subprocess.Popen([sys.executable, "-c", WRITER], cwd=str(repo), env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    return proc


def _diag(proc):
    """Why a witness gave up: exit state plus whatever the child printed."""
    try:
        out, err = proc.communicate(timeout=5)
    except Exception:
        out, err = "", ""
    return f"child rc={proc.poll()} stdout={out[-400:]!r} stderr={err[-800:]!r}"


def _wait_for(path, timeout=5.0, proc=None):
    """Wait for a marker; stop early when the child dies instead of burning the whole bound."""
    import time

    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if path.exists():
            return True
        if proc is not None and proc.poll() is not None:
            return path.exists()
        time.sleep(0.02)
    return False


def _wait_ready(go, proc, timeout=90.0):
    """Explicit readiness: the child finished its imports and is about to call skill_manage."""
    ready = pathlib.Path(str(go) + ".ready")
    if not _wait_for(ready, timeout, proc=proc):
        raise AssertionError("writer process never became ready: " + _diag(proc))
    return True


def _finish(proc, done, timeout=90.0):
    """Explicit completion with guaranteed cleanup: wait for the marker, then reap the child."""
    if not _wait_for(done, timeout, proc=proc):
        proc.kill()
        raise AssertionError("writer process never finished: " + _diag(proc))
    proc.wait(timeout=30)
    return proc.returncode


def _reap(proc, timeout=30):
    """Always leave no child behind, whatever the assertion did."""
    if proc.poll() is None:
        try:
            proc.wait(timeout=timeout)
        except Exception:
            proc.kill()
            proc.wait(timeout=10)
    return proc.returncode


def test_flat_judgment_holds_the_mutation_lock(env, monkeypatch):
    """A concurrent PROCESS writer aimed at a SUPPORT file cannot land between the judged
    base and the patched write: the judgment runs under the same per-skill lock."""
    root = env
    skill = root / "sample"
    skill.mkdir()
    (skill / "SKILL.md").write_text(VALID % "sample", encoding="utf-8")
    (skill / "references").mkdir()
    support = skill / "references" / "policy.md"
    support.write_text("old approved context\n", encoding="utf-8")
    preview = _jev_shaped_preview(root)
    judged = {}
    go = root.parent / "writer.go"
    done = root.parent / "writer.done"
    proc = []
    try:

        def hook(name, **kw):
            judged["support"] = preview(kw["proposal"])["sample"]["existing_files"]["references/policy.md"]
            proc.append(_start_writer(root.parent, "sample", "changed unjudged context\n", go, done))
            assert _wait_ready(go, proc[-1]), "writer process never started"
            import time

            end = time.monotonic() + 2.0
            judged["landed"] = False
            while time.monotonic() < end:
                if support.read_text(encoding="utf-8-sig") == "changed unjudged context\n":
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
        assert proc and _finish(proc[0], done) == 0, "writer process never finished after the lock released"
        assert support.read_text(encoding="utf-8-sig") == "changed unjudged context\n"
        assert "new rule" in (skill / "SKILL.md").read_text(encoding="utf-8-sig")
    finally:
        for _p in proc:
            _reap(_p)


def test_batch_judgment_holds_every_target_lock(env, monkeypatch):
    two = env
    for nm in ("alpha", "beta"):
        d = two / nm
        d.mkdir()
        (d / "SKILL.md").write_text(VALID % nm, encoding="utf-8")
        (d / "references").mkdir()
        (d / "references" / "policy.md").write_text("old\n", encoding="utf-8")
    go = two.parent / "writer.go"
    done = two.parent / "writer.done"
    proc = []
    try:
        landed = {}

        def hook(name, **kw):
            proc.append(_start_writer(two.parent, "alpha", "drift\n", go, done))
            assert _wait_ready(go, proc[-1]), "writer process never started"
            import time

            end = time.monotonic() + 2.0
            landed["alpha"] = False
            while time.monotonic() < end:
                if (two / "alpha" / "references" / "policy.md").read_text(encoding="utf-8-sig") == "drift\n":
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
        assert proc and _finish(proc[0], done) == 0, "writer process never finished after the batch released"
        assert "one" in (two / "alpha" / "SKILL.md").read_text(encoding="utf-8-sig")
        assert "two" in (two / "beta" / "SKILL.md").read_text(encoding="utf-8-sig")
    finally:
        for _p in proc:
            _reap(_p)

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
    (d / "SKILL.md").write_text(VALID % "gone", encoding="utf-8")
    preview = _jev_shaped_preview(root)

    def hook(name, **kw):
        preview(kw["proposal"])
        return ALLOW

    monkeypatch.setattr("hermes_cli.plugins.invoke_hook", hook)
    res = json.loads(skill_manage(action="delete", name="gone",
                                  operations=[{"action": "delete"}]))
    assert res.get("success"), res
    assert not d.exists()


@pytest.mark.parametrize("batch", [False, True])
def test_delete_policy_receives_caller_evidence(env, monkeypatch, batch):
    """S1: the flat delete and the sole-delete batch hand the policy the same evidence."""
    skill = env / "sample"
    skill.mkdir()
    (skill / "SKILL.md").write_text(VALID % "sample", encoding="utf-8")
    seen = []

    def hook(name, **kwargs):
        seen.append(kwargs["proposal"])
        return ALLOW

    monkeypatch.setattr("hermes_cli.plugins.invoke_hook", hook)
    evidence = {"lesson": "reviewed delete", "check": "supported"}
    extra = {"operations": [{"action": "delete"}]} if batch else {}
    res = json.loads(skill_manage("delete", "sample", evidence=evidence, **extra))
    assert res.get("success"), res
    assert len(seen) == 1, seen
    assert seen[0].get("evidence") == evidence
