"""Locked-base, judged-identity and concurrency probes for the ``pre_skill_batch`` gate.

A deployed skill-write gate decides while the affected skills' mutation locks are held, so
an approval always covers the exact base the mutation then changes. These probes check the
properties a consumer of that gate relies on, on the proposed host:

* a writer that already holds its own approval and lands between this call's policy
  decision and this call's locks must not leave the call committing onto a base the
  policy never saw (the writer is modeled as a locked handler write, i.e. what an
  approved ``skill_manage`` call does after its own decision);
* a skill identity that execution uses (the call's top-level ``name`` default) must be
  visible to the policy;
* two policy decisions for different skill writes that overlap in time must both be
  decided, not have the second refused as "policy unavailable".

They reuse the real-dispatch fixtures of ``test_skill_policy_consumer_probe``.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time

from tests.hermes_cli.test_skill_policy_consumer_probe import (  # noqa: F401  (fixture)
    SyntheticConsumer,
    host,
    skill_md,
)


def _skill_md_digest(root):
    path = root / "probe-skill" / "SKILL.md"
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


class RacingConsumer(SyntheticConsumer):
    """Approves; during the first decision an already-approved writer patches the same skill
    under that skill's mutation lock and gets a bounded chance to finish."""

    def __init__(self, root, smt):
        super().__init__(root)
        self.smt = smt
        self.base_at_decision = None
        self.writer = None
        self.writer_result = {}

    def pre_skill_batch(self, *, operations, payload_digest, **kwargs):
        verdict = super().pre_skill_batch(operations=operations, payload_digest=payload_digest, **kwargs)
        if self.writer is None:
            self.base_at_decision = _skill_md_digest(self.root)

            def approved_writer():
                with self.smt._skill_mutation_lock("probe-skill"):
                    self.writer_result.update(self.smt._patch_skill(
                        "probe-skill", "Do the thing.", "Concurrent change."))

            self.writer = threading.Thread(target=approved_writer, daemon=True)
            self.writer.start()
            self.writer.join(timeout=3)
        return verdict


def test_concurrent_writer_cannot_move_the_approved_base(host):
    host.seed()
    host.require_policy()
    consumer = host.install(RacingConsumer(host.root, host.smt))
    base_at_mutation = []

    def observe(**_kwargs):  # per-op lifecycle hook: runs inside the handler, under the lock
        base_at_mutation.append(_skill_md_digest(host.root))

    from hermes_cli.plugins import PluginContext, PluginManifest, get_plugin_manager
    PluginContext(PluginManifest(name="base-observer", source="user"),
                  get_plugin_manager()).register_hook("pre_skill_write_file", observe)

    result = json.loads(host.smt.skill_manage(action="", name="", operations=[
        {"name": "probe-skill", "action": "write_file", "file_path": "references/b.md",
         "file_content": "batch"}]))
    consumer.writer.join(timeout=30)

    assert not consumer.writer.is_alive(), "HARNESS: writer never finished"
    assert consumer.writer_result.get("success"), consumer.writer_result
    if result.get("success"):
        assert base_at_mutation, "HARNESS: per-op observer did not run"
        assert base_at_mutation[0] == consumer.base_at_decision, (
            "batch committed onto a SKILL.md the policy never judged "
            f"(judged {consumer.base_at_decision}, mutated {base_at_mutation[0]})")
    else:
        assert not (host.root / "probe-skill" / "references" / "b.md").exists()


def test_default_name_identity_is_visible_to_the_policy(host):
    host.seed()
    host.require_policy()
    consumer = host.install(SyntheticConsumer(host.root))

    result = json.loads(host.smt.skill_manage(action="", name="probe-skill", operations=[
        {"action": "write_file", "file_path": "references/d.md", "file_content": "d"}]))

    assert consumer.calls, f"policy was never consulted: {result}"
    judged = consumer.calls[0]["operations"]
    assert [op.get("name") for op in judged] == ["probe-skill"], (
        f"execution targets 'probe-skill' but the policy judged {judged}")


class SlowConsumer(SyntheticConsumer):
    """Approves after a fixed think time, like a model-backed judge."""

    def __init__(self, root, delay=1.0):
        super().__init__(root)
        self.delay = delay
        self.windows = []

    def pre_skill_batch(self, **kwargs):
        start = time.monotonic()
        time.sleep(self.delay)
        verdict = super().pre_skill_batch(**kwargs)
        self.windows.append((start, time.monotonic()))
        return verdict


def test_overlapping_decisions_are_both_decided(host):
    host.require_policy()
    consumer = host.install(SlowConsumer(host.root))
    results = {}

    def create(name):
        results[name] = json.loads(host.smt.skill_manage(action="", name="", operations=[
            {"name": name, "action": "create", "content": skill_md(name)}]))

    threads = [threading.Thread(target=create, args=(n,), daemon=True) for n in ("alpha-skill", "beta-skill")]
    for t in threads:
        t.start()
        time.sleep(0.2)
    for t in threads:
        t.join(timeout=30)

    assert all(not t.is_alive() for t in threads), "HARNESS: a create never returned"
    assert all(r.get("success") for r in results.values()), (
        f"an overlapping skill write was refused instead of decided: {results}")
    assert len(consumer.windows) == 2


def test_staged_approval_replays_only_onto_the_base_it_covered(host):
    """Real write-approval staging and ``/skills approve`` replay: the staged record carries
    the approved base, and a replay after another write moved the skill is refused."""
    from unittest.mock import patch

    from approval import write_approval as wa
    from hermes_cli.write_approval_commands import _apply_one

    host.seed()
    host.require_policy("skills:\n  write_approval: true\n")
    consumer = host.install(SyntheticConsumer(host.root))
    ops = [{"name": "probe-skill", "action": "write_file", "file_path": "references/s.md",
            "file_content": "staged"}]
    with patch.object(host.smt, "_run_write_gate", host.native.write_gate), \
            patch.object(host.smt, "_record_success", host.native.record_success):
        first = json.loads(host.smt.skill_manage(action="", name="", operations=ops))
        assert first.get("staged") is True, first
        (rec,) = wa.list_pending(wa.SKILLS)
        assert rec["payload"].get("base_fingerprint"), rec["payload"]

        # Another approved write lands while the record waits for a human.
        with host.smt._skill_mutation_lock("probe-skill"):
            assert host.smt._patch_skill("probe-skill", "Do the thing.", "Moved on.")["success"]

        ok, error, _ = _apply_one(wa.SKILLS, rec, None)
        assert not ok and "base changed" in error, error
        assert not (host.root / "probe-skill" / "references" / "s.md").exists()

        # Re-staged on the current base, the same change replays.
        again = json.loads(host.smt.skill_manage(action="", name="", operations=ops))
        assert again.get("staged") is True, again
        fresh = [r for r in wa.list_pending(wa.SKILLS) if r["id"] != rec["id"]]
        ok, error, _ = _apply_one(wa.SKILLS, fresh[-1], None)
        assert ok, error
    assert (host.root / "probe-skill" / "references" / "s.md").read_text(encoding="utf-8") == "staged"
    assert len(consumer.calls) == 2  # one decision per staging; replay never re-asks
