"""dashboard.serve_built serves the built web UI instead of rebuilding.

Default off. When the key is true, ``hermes dashboard`` takes the same path as
``--skip-build``: a supervisor that restarts the process after a crash serves
the existing dist. Headless ``serve`` and a caller-managed HERMES_WEB_DIST
are unchanged.
"""

import os
from pathlib import Path
from types import SimpleNamespace


def _args(**over):
    base = {"skip_build": False}
    base.update(over)
    return SimpleNamespace(**base)


def _dist(tmp_path: Path, *, index: bool) -> Path:
    project = tmp_path / "proj"
    dist = project / "hermes_cli" / "web_dist"
    dist.mkdir(parents=True)
    if index:
        (dist / "index.html").write_text("<html></html>", encoding="utf-8")
    return project


def _patch_build(
    monkeypatch, project: Path, builds: list, *, write_index: bool = False,
):
    monkeypatch.delenv("HERMES_WEB_DIST", raising=False)
    monkeypatch.setattr("hermes_cli.main.PROJECT_ROOT", project)

    def fake_build(web_dir, *, fatal=False):
        builds.append((web_dir, fatal))
        if write_index:
            dist = project / "hermes_cli" / "web_dist"
            dist.mkdir(parents=True, exist_ok=True)
            (dist / "index.html").write_text("<html></html>", encoding="utf-8")
        return True

    monkeypatch.setattr("hermes_cli.main_web_build._build_web_ui", fake_build)


def _write_dashboard_config(serve_built: str) -> None:
    home = Path(os.environ["HERMES_HOME"])
    (home / "config.yaml").write_text(
        f"dashboard:\n  serve_built: {serve_built}\n",
        encoding="utf-8",
    )
    from hermes_cli.config import _LOAD_CONFIG_CACHE

    _LOAD_CONFIG_CACHE.clear()


def test_absent_key_still_builds(monkeypatch, tmp_path):
    """No config key keeps today's rebuild-on-start."""
    from hermes_cli.main_dashboard import _resolve_dashboard_web_dist

    project = _dist(tmp_path, index=True)
    builds: list = []
    _patch_build(monkeypatch, project, builds)

    _resolve_dashboard_web_dist(_args(), False)

    assert len(builds) == 1
    assert builds[0][0] == project / "web"


def test_serve_built_skips_rebuild_when_dist_exists(monkeypatch, tmp_path, capsys):
    """A real config.yaml true value serves the existing dist and does not rebuild."""
    from hermes_cli.main_dashboard import _resolve_dashboard_web_dist

    _write_dashboard_config("true")
    project = _dist(tmp_path, index=True)
    builds: list = []
    _patch_build(monkeypatch, project, builds)
    args = _args()

    _resolve_dashboard_web_dist(args, False)

    assert builds == []
    assert args.skip_build is True
    assert "Skipping web UI build" in capsys.readouterr().out


def test_serve_built_missing_dist_attempts_one_recovery_build(
    monkeypatch, tmp_path, capsys,
):
    """A missing dist under the opt-in still gets the one recovery build."""
    from hermes_cli.main_dashboard import _resolve_dashboard_web_dist

    _write_dashboard_config("true")
    project = _dist(tmp_path, index=False)
    builds: list = []
    _patch_build(monkeypatch, project, builds, write_index=True)

    _resolve_dashboard_web_dist(_args(), False)

    assert len(builds) == 1
    assert "Recovery build" in capsys.readouterr().out


def test_false_and_non_bool_stay_off(monkeypatch, tmp_path):
    """false and a non-boolean value do not skip the build."""
    from hermes_cli.main_dashboard import _resolve_dashboard_web_dist

    project = _dist(tmp_path, index=True)
    for raw in ("false", '"yes"', "1"):
        _write_dashboard_config(raw)
        builds: list = []
        _patch_build(monkeypatch, project, builds)
        args = _args()
        _resolve_dashboard_web_dist(args, False)
        assert builds, raw
        assert args.skip_build is False


def test_headless_serve_ignores_serve_built(monkeypatch, tmp_path):
    """hermes serve never builds the SPA, and the key does not change that."""
    from hermes_cli.main_dashboard import _resolve_dashboard_web_dist

    _write_dashboard_config("true")
    project = _dist(tmp_path, index=False)
    builds: list = []
    _patch_build(monkeypatch, project, builds)
    monkeypatch.delenv("HERMES_SERVE_HEADLESS", raising=False)
    args = _args()

    _resolve_dashboard_web_dist(args, True)

    assert builds == []
    assert args.skip_build is False
    assert os.environ.get("HERMES_SERVE_HEADLESS") == "1"


def test_explicit_skip_build_does_not_need_the_config(monkeypatch, tmp_path, capsys):
    """--skip-build still serves an existing dist when the key is false."""
    from hermes_cli.main_dashboard import _resolve_dashboard_web_dist

    _write_dashboard_config("false")
    project = _dist(tmp_path, index=True)
    builds: list = []
    _patch_build(monkeypatch, project, builds)

    _resolve_dashboard_web_dist(_args(skip_build=True), False)

    assert builds == []
    assert "Skipping web UI build" in capsys.readouterr().out


def test_caller_managed_dist_is_not_rewritten_as_skip_build(
    monkeypatch, tmp_path, capsys,
):
    """HERMES_WEB_DIST keeps its own check when serve_built is on."""
    from hermes_cli.main_dashboard import _resolve_dashboard_web_dist

    _write_dashboard_config("true")
    managed = tmp_path / "managed"
    managed.mkdir()
    (managed / "index.html").write_text("<html></html>", encoding="utf-8")
    monkeypatch.setenv("HERMES_WEB_DIST", str(managed))
    builds: list = []
    monkeypatch.setattr(
        "hermes_cli.main_web_build._build_web_ui",
        lambda *a, **k: builds.append(a) or True,
    )
    args = _args()

    _resolve_dashboard_web_dist(args, False)

    assert builds == []
    assert args.skip_build is False
    out = capsys.readouterr().out
    assert "HERMES_WEB_DIST" in out
    assert "Skipping web UI build" not in out
