import runpy
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from btc_os import demo_runner
from btc_os.demo_login import check, dialog
from btc_os.okx_demo import DemoCredentials

ROOT = Path(__file__).resolve().parents[1]
VALUES = ("dummy-api-key", "dummy-secret", "dummy passphrase!%$")


@pytest.mark.parametrize("index", range(3))
@pytest.mark.parametrize("bad", ["", " a", "text\n", "a\tb"])
def test_login_rejects_bad_field(index, bad):
    fields = list(VALUES)
    fields[index] = bad
    assert check(fields)[0] == index
    assert check(VALUES) is None
    assert check(["a", "a", "b"])[0] == 1


@pytest.mark.skipif(sys.platform != "win32", reason="Native Windows Tk smoke")
@pytest.mark.parametrize("accept", [False, True])
def test_native_dialog(monkeypatch, accept):
    import tkinter as tk
    from tkinter import ttk

    original = tk.Tk
    window = original()
    monkeypatch.setattr(tk, "Tk", lambda: window)
    monkeypatch.setattr(window, "clipboard_get", lambda: VALUES[0])
    errors = []

    def drive():
        try:
            widgets = window.winfo_children()[0].winfo_children()
            entries = [w for w in widgets if isinstance(w, ttk.Entry)]
            buttons = [w for w in widgets if isinstance(w, ttk.Button)]
            reveal = next(w for w in widgets if isinstance(w, ttk.Checkbutton))
            assert len(entries) == 3
            buttons[-1].invoke()
            assert window.winfo_exists()
            assert all(e.cget("show") == "*" for e in entries)
            buttons[0].invoke()
            assert entries[0].get() == VALUES[0]
            for i in [1, 2]:
                entries[i].insert(0, VALUES[i])
            reveal.invoke()
            assert all(not e.cget("show") for e in entries)
            reveal.invoke()
            assert all(e.cget("show") == "*" for e in entries)
            buttons[-1 if accept else -2].invoke()
        except BaseException as exc:
            errors.append(exc)
            window.destroy()

    window.after(50, drive)
    window.after(5000, window.destroy)
    result = dialog(closing=not accept)
    assert not errors
    assert (result is not None) == accept
    if result:
        assert result.secret.get_secret_value() == VALUES[1]


@pytest.mark.parametrize("existing", [True, False])
@pytest.mark.parametrize("cancel", [True, False])
def test_login_switch(monkeypatch, tmp_path, existing, cancel, capsys):
    monkeypatch.setattr(sys, "argv", ["runner", "--okx-demo", "--gui"])
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr(demo_runner, "ROOT", tmp_path)
    monkeypatch.setattr(
        demo_runner,
        "Settings",
        lambda: SimpleNamespace(
            feed_mode="okx",
            intel_enabled=True,
            intel_ollama_enabled=True,
            paper_strategy="multifactor",
            port=8765,
            database_url=SimpleNamespace(get_secret_value=lambda: "paper"),
        ),
    )
    if existing:
        (tmp_path / "demo-db.key").write_text("local-db")
        (tmp_path / "demo.stop").touch()
    provision = Mock(return_value="local-db")
    monkeypatch.setattr(demo_runner, "provision", provision)
    login = Mock(
        return_value=None
        if cancel
        else DemoCredentials(key=VALUES[0], secret=VALUES[1], passphrase=VALUES[2])
    )
    monkeypatch.setattr(demo_runner, "dialog", login)
    password = Mock(return_value="db-password")
    monkeypatch.setattr(demo_runner.getpass, "getpass", password)
    launch = AsyncMock()
    monkeypatch.setattr(demo_runner, "launch", launch)
    assert demo_runner.main() == (2 if cancel else 0)
    assert password.call_count == provision.call_count == int(not existing)
    login.assert_called_once_with(closing=existing)
    assert launch.await_count == int(not cancel)
    if not cancel:
        assert launch.await_args.args[2].key.get_secret_value() == VALUES[0]
    output = capsys.readouterr()
    assert all(v not in output.out + output.err for v in (*VALUES, "db-password", "local-db"))


def test_offline_checks(tmp_path, monkeypatch):
    checks = runpy.run_path(str(ROOT / "scripts/readiness.py"))
    dashboard = checks["dashboard"]
    assert not dashboard(tmp_path)
    dist = tmp_path / "frontend/dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text('<script src="/assets/app.js"></script>')
    assert not dashboard(tmp_path)
    (dist / "assets/app.js").touch()
    assert dashboard(tmp_path)
    (tmp_path / ".git").mkdir()
    (tmp_path / ".runtime").mkdir()
    assert not dashboard(tmp_path)
    assert dashboard(tmp_path, True)
    assert dashboard(tmp_path)
    (tmp_path / "frontend/index.html").write_text("changed")
    assert not dashboard(tmp_path)
    installed = checks["installed"]
    assert installed(ROOT)
    monkeypatch.setitem(installed.__globals__, "version", lambda name: "0.0.0")
    assert not installed(ROOT)
