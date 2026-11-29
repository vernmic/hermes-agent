"""Native Windows tar for SSH bulk upload to MSYS/Git Bash remotes: auto-detected at connect, opt-out."""

from types import SimpleNamespace

import pytest

from tools.environments import ssh as ssh_env
from tools.environments.ssh import SSHEnvironment

HOME = "/c/Users/tester"
BASE = f"{HOME}/.hermes"
POSIX_EXTRACT = f"tar xf - --no-overwrite-dir -C {BASE}"
NATIVE_PREFIX = '"$(cygpath -u "$SYSTEMROOT")/System32/tar.exe" -xf - '
COMBINED_PROBE = "echo $HOME; uname -s 2>/dev/null || :"


@pytest.fixture
def connect(monkeypatch):
    """Build an SSHEnvironment whose connect-time probe answers with ``stdout``; returns (env, calls)."""
    monkeypatch.setattr(ssh_env.shutil, "which", lambda _name: "/usr/bin/ssh")
    monkeypatch.setattr(ssh_env.SSHEnvironment, "_establish_connection", lambda self: None)
    monkeypatch.setattr(ssh_env.SSHEnvironment, "init_session", lambda self: None)
    monkeypatch.delenv("HERMES_SSH_WINDOWS_NATIVE_TAR", raising=False)

    def build(stdout="", returncode=0, exc=None):
        calls = []

        def fake_run_ssh(self, cmd, timeout=None, **_):
            calls.append(cmd)
            if exc is not None:
                raise exc
            return SimpleNamespace(returncode=returncode, stdout=stdout, stderr="")

        monkeypatch.setattr(ssh_env.SSHEnvironment, "_run_ssh", fake_run_ssh)
        env = SSHEnvironment(host="example.com", user="tester", sync_files=False)
        return env, calls

    return build


@pytest.mark.parametrize("uname", ["MINGW64_NT-10.0-19045", "MSYS_NT-10.0", "CYGWIN_NT-10.0"])
def test_msys_remote_switches_to_native_tar_in_one_probe(connect, uname):
    env, calls = connect(f"{HOME}\n{uname}\n")
    assert env._remote_home == HOME and env._remote_home_detected
    cmd = env._remote_extract_command(BASE)
    assert cmd.startswith(NATIVE_PREFIX)
    assert f'-C "$(cygpath -w {BASE})"' in cmd
    assert "--no-overwrite-dir" not in cmd
    assert calls == [COMBINED_PROBE]  # home and OS from the same round trip; nothing extra at upload


@pytest.mark.parametrize("uname", ["Linux", "Darwin", "FreeBSD"])
def test_posix_remote_keeps_the_original_extract(connect, uname):
    env, calls = connect(f"/home/tester\n{uname}\n")
    assert env._remote_home == "/home/tester"
    assert env._remote_extract_command("/home/tester/.hermes") == \
        "tar xf - --no-overwrite-dir -C /home/tester/.hermes"
    assert calls == [COMBINED_PROBE]


def test_remote_without_uname_output_is_not_msys(connect):
    env, _ = connect(f"{HOME}\n")
    assert env._remote_home == HOME
    assert env._remote_extract_command(BASE) == POSIX_EXTRACT


@pytest.mark.parametrize("value", ["auto", "1", "true", "on", "yes", "AUTO"])
def test_explicit_on_values_behave_like_the_default(connect, monkeypatch, value):
    monkeypatch.setenv("HERMES_SSH_WINDOWS_NATIVE_TAR", value)
    env, calls = connect(f"{HOME}\nMINGW64_NT-10.0\n")
    assert env._remote_extract_command(BASE).startswith(NATIVE_PREFIX)
    assert calls == [COMBINED_PROBE]


@pytest.mark.parametrize("value", ["0", "false", "off", "no", " OFF "])
def test_opt_out_restores_the_original_probe_and_extract(connect, monkeypatch, value):
    monkeypatch.setenv("HERMES_SSH_WINDOWS_NATIVE_TAR", value)
    env, calls = connect(f"{HOME}\n")
    assert calls == ["echo $HOME"]
    assert env._remote_home == HOME
    assert env._remote_extract_command(BASE) == POSIX_EXTRACT


def test_opt_out_after_connect_still_wins_at_upload(connect, monkeypatch):
    env, _ = connect(f"{HOME}\nMINGW64_NT-10.0\n")
    monkeypatch.setenv("HERMES_SSH_WINDOWS_NATIVE_TAR", "0")
    assert env._remote_extract_command(BASE) == POSIX_EXTRACT


@pytest.mark.parametrize("kwargs", [{"exc": RuntimeError("connection lost")}, {"returncode": 255}])
def test_probe_failure_guesses_home_and_keeps_the_original_extract(connect, kwargs):
    env, calls = connect(f"{HOME}\nMINGW64_NT-10.0\n", **kwargs)
    assert env._remote_home == "/home/tester" and not env._remote_home_detected
    assert env._remote_extract_command("/home/tester/.hermes") == \
        "tar xf - --no-overwrite-dir -C /home/tester/.hermes"
    assert calls == [COMBINED_PROBE]


def test_empty_home_line_falls_back_even_when_uname_answers(connect):
    env, _ = connect("\nLinux\n")
    assert env._remote_home == "/home/tester" and not env._remote_home_detected


def test_base_with_spaces_is_quoted_for_both_shells(connect):
    env, _ = connect("/c/Users/Some One\nMINGW64_NT-10.0\n")
    cmd = env._remote_extract_command("/c/Users/Some One/.hermes")
    assert "-C \"$(cygpath -w '/c/Users/Some One/.hermes')\"" in cmd
