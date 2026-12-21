from types import SimpleNamespace

import pytest

from ypso_keys import worker


def test_hook_load_precedes_resume_and_kill_precedes_detach(monkeypatch):
    calls = []

    class Script:
        exports_sync = SimpleNamespace(read=lambda config: {"synthetic": True})

        def set_log_handler(self, handler):
            calls.append("logs_suppressed")

        def load(self):
            calls.append("load")

    class Session:
        def create_script(self, source):
            assert "CountDownLatch" in source
            calls.append("create")
            return Script()

        def detach(self):
            calls.append("detach")

    class Device:
        def spawn(self, args):
            calls.append("spawn")
            return 123

        def attach(self, pid):
            calls.append("attach")
            return Session()

        def resume(self, pid):
            calls.append("resume")

        def kill(self, pid):
            calls.append("kill")

    manager = SimpleNamespace(add_remote_device=lambda address: Device())
    monkeypatch.setattr(worker.frida, "get_device_manager", lambda: manager)
    assert worker.extract("127.0.0.1:1234", {"package": "org.example.app"}) == {"synthetic": True}
    assert calls == [
        "spawn",
        "attach",
        "create",
        "logs_suppressed",
        "load",
        "resume",
        "kill",
        "detach",
    ]


def test_worker_error_is_redacted(monkeypatch, capsys):
    import io

    monkeypatch.setattr(worker.sys, "stdin", io.StringIO('{"address":"local","config":{}}'))

    def failure(*args):
        raise RuntimeError("secret key material must not be printed")

    monkeypatch.setattr(worker, "extract", failure)
    with pytest.raises(SystemExit):
        worker.main()
    output = capsys.readouterr()
    assert "secret" not in output.out + output.err
    assert '"ok": false' in output.out


class RawStream:
    def __init__(self, data=b""):
        self.data = data
        self.output = b""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self.data

    def write(self, data):
        self.output += data

    def flush(self):
        pass


def patch_raw_stdio(monkeypatch, stdin_data):
    stdin = RawStream(stdin_data)
    stdout = RawStream()
    opened = []

    def fake_fdopen(fd, mode, *, closefd=True):
        opened.append((fd, mode, closefd))
        return stdin if fd == 0 else stdout

    monkeypatch.setattr(worker.sys, "stdin", None)
    monkeypatch.setattr(worker.sys, "stdout", None)
    monkeypatch.setattr(worker.os, "fdopen", fake_fdopen)
    return stdout, opened


def test_worker_falls_back_to_raw_fds_when_stdio_is_none(monkeypatch):
    stdout, opened = patch_raw_stdio(
        monkeypatch, b'{"address":"local","config":{"package":"org.example.app"}}'
    )
    calls = []
    monkeypatch.setattr(
        worker,
        "extract",
        lambda address, config: calls.append((address, config)) or {"synthetic": True},
    )
    worker.main()
    assert calls == [("local", {"package": "org.example.app"})]
    assert opened == [(0, "rb", False), (1, "wb", False)]
    assert stdout.output == b'{"ok": true, "data": {"synthetic": true}}\n'


def test_worker_error_with_none_stdio_writes_single_line(monkeypatch):
    stdout, opened = patch_raw_stdio(monkeypatch, b"{}")
    with pytest.raises(SystemExit) as raised:
        worker.main()
    assert raised.value.code == 1
    assert opened == [(0, "rb", False), (1, "wb", False)]
    assert stdout.output == b'{"ok": false, "code": "KeyError"}\n'


def test_spawned_process_is_killed_when_attach_fails(monkeypatch):
    calls = []

    class Device:
        def spawn(self, args):
            calls.append("spawn")
            return 123

        def attach(self, pid):
            calls.append("attach")
            raise RuntimeError("attach failed")

        def kill(self, pid):
            calls.append("kill")

    manager = SimpleNamespace(add_remote_device=lambda address: Device())
    monkeypatch.setattr(worker.frida, "get_device_manager", lambda: manager)
    with pytest.raises(RuntimeError):
        worker.extract("127.0.0.1:1234", {"package": "org.example.app"})
    assert calls == ["spawn", "attach", "kill"]


def test_kill_failure_does_not_mask_extraction_error(monkeypatch):
    calls = []

    class Script:
        exports_sync = SimpleNamespace(
            read=lambda config: (_ for _ in ()).throw(RuntimeError("real failure"))
        )

        def set_log_handler(self, handler):
            pass

        def load(self):
            pass

    class Session:
        def create_script(self, source):
            return Script()

        def detach(self):
            calls.append("detach")

    class Device:
        def spawn(self, args):
            return 123

        def attach(self, pid):
            return Session()

        def resume(self, pid):
            pass

        def kill(self, pid):
            calls.append("kill")
            raise LookupError("ProcessNotFoundError")

    manager = SimpleNamespace(add_remote_device=lambda address: Device())
    monkeypatch.setattr(worker.frida, "get_device_manager", lambda: manager)
    with pytest.raises(RuntimeError, match="real failure"):
        worker.extract("127.0.0.1:1234", {"package": "org.example.app"})
    assert calls == ["kill", "detach"]
