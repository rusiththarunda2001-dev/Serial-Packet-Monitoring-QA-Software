"""Shared fixtures for the automated QA tests.

No serial hardware is needed: FakeComm stands in for the serial port and can
answer sent bytes like a device would. Test names carry the QA_TEST_SUITE.md ID.

Run:  .venv\\Scripts\\python.exe -m pytest tests
"""

import os
import sys
import time
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.checksum_rules import CHECKSUM_OPTIONS  # noqa: E402
from core.comm_service import RxEvent, TxEvent  # noqa: E402

OFF = CHECKSUM_OPTIONS[0]          # "# (off, no checksum)"
CRC_MODBUS_L = CHECKSUM_OPTIONS[3]  # MODBUS RTU, low byte first
TICK = "☑"
UNTICK = "☐"


def send_row(name, data, checksum=OFF, periodic=False, mode="HEX", interval=0.0):
    return ("", name, data, periodic, checksum, mode, interval)


def receive_row(name, data, checksum=OFF, action="Comment", answer=-1, comment="",
                active=True, detect="Detect Checksum OK", mode="HEX"):
    return (TICK if active else UNTICK, name, data, checksum, detect, mode,
            action, answer, comment, True, False, False)


class FakeComm:
    """Stands in for the serial port.

    responder(data) may return bytes that the "device" sends back.
    connect_error makes StartCommunication fail like a missing port.
    """

    def __init__(self, put, responder=None, connected=True, connect_error=None):
        self.put = put
        self.responder = responder
        self.connected = connected
        self.connect_error = connect_error
        self.sent = []

    def is_connected(self):
        return self.connected

    def connect(self, _settings):
        if self.connect_error:
            raise RuntimeError(self.connect_error)
        self.connected = True

    def disconnect(self):
        self.connected = False

    def is_monitoring(self):
        return False

    def can_send(self):
        return self.connected

    def pending_sends(self):
        return 0

    def send_bytes(self, data, label=""):
        data = bytes(data)
        self.sent.append(data)
        self.put(TxEvent(data, label))
        reply = self.responder(data) if self.responder else None
        if reply:
            self.put(RxEvent(reply))
        return True

    def get_handshake_state(self):
        return {k: False for k in ("rts", "dtr", "cts", "dsr", "dcd", "ri")}

    def __getattr__(self, _name):
        return lambda *a, **k: None


@pytest.fixture(autouse=True, scope="session")
def _private_settings_folder(tmp_path_factory):
    """Keep the tests away from the real %APPDATA%\\EC Docklight (Gemini key etc.)."""
    old = os.environ.get("APPDATA")
    os.environ["APPDATA"] = str(tmp_path_factory.mktemp("appdata"))
    yield
    if old is None:
        os.environ.pop("APPDATA", None)
    else:
        os.environ["APPDATA"] = old


@pytest.fixture
def dialogs(monkeypatch):
    """Replaces message boxes. Returns a record of what would have been shown.

    dialogs.answer sets the reply of yes/no questions.
    """
    from tkinter import messagebox

    class Record(list):
        answer = True

        def texts(self, kind=None):
            return [text for k, text in self if kind is None or k == kind]

    record = Record()

    def shower(kind):
        def show(*args, **_kwargs):
            record.append((kind, args[1] if len(args) > 1 else ""))
            return "ok"
        return show

    def ask(*args, **_kwargs):
        record.append(("ask", args[1] if len(args) > 1 else ""))
        return record.answer

    monkeypatch.setattr(messagebox, "showerror", shower("error"))
    monkeypatch.setattr(messagebox, "showwarning", shower("warning"))
    monkeypatch.setattr(messagebox, "showinfo", shower("info"))
    monkeypatch.setattr(messagebox, "askyesno", ask)
    monkeypatch.setattr(messagebox, "askyesnocancel", ask)
    return record


def create_tk(factory, attempts=5):
    """Creates a Tk window, retrying a failed start.

    On Windows, starting Tk many times in one process now and then fails with
    "couldn't read file ...tcl" (the file is briefly locked, e.g. by a virus
    scanner). That is a test-environment problem, not an app bug.
    """
    import tkinter as tk

    for attempt in range(attempts):
        try:
            return factory()
        except tk.TclError as exc:
            if attempt == attempts - 1:
                raise
            print("Tk start failed, retrying: {}".format(str(exc).splitlines()[0]))
            time.sleep(0.2)


@pytest.fixture
def app(dialogs):
    """The main window with a fake serial port and an empty project."""
    from ui.home_page import HomePage

    home = create_tk(HomePage)
    home.comm_service = FakeComm(home._evt_q.put)
    home._send_rows = []
    home._receive_rows = []
    home._refresh_send_tree()
    home._refresh_receive_tree()
    home.update()
    yield home
    active = getattr(home, "_active_script", None)
    if active is not None:
        active.stop()
    home._project_dirty = False
    try:
        home.destroy()
    except Exception:
        pass


def set_rows(app, send=(), receive=()):
    app._send_rows = list(send)
    app._receive_rows = list(receive)
    app._refresh_send_tree()
    app._refresh_receive_tree()


def pump(app, seconds=0.2):
    """Lets Tk process queued events for a while."""
    end = time.time() + seconds
    while time.time() < end:
        app.update()
        time.sleep(0.01)


def comm_text(app, mode="ASCII"):
    widget = app._comm_texts[mode]
    return "\n".join(line for line in widget.get("1.0", "end").splitlines() if line.strip())


def run_in_mainloop(app, until, timeout=20.0, settle=0.3):
    """Runs Tk's mainloop until until() is true (then settle seconds more).

    The script engine thread talks to the window with after(), which only works
    while mainloop() is running, so update() loops are not enough here.
    """
    state = {"end": time.time() + timeout, "done_at": None, "timed_out": False}

    def watch():
        now = time.time()
        if state["done_at"] is None and until():
            state["done_at"] = now
        if state["done_at"] is not None and now - state["done_at"] >= settle:
            app.quit()
            return
        if now > state["end"]:
            state["timed_out"] = True
            app.quit()
            return
        app.after(20, watch)

    app.after(20, watch)
    app.mainloop()
    return not state["timed_out"]


def run_script(app, lines, timeout=20.0, mode="ASCII"):
    """Runs a script to the end and returns the communication window text."""
    app.insert_script_lines(list(lines), replace=True)
    app.after(0, app._on_script_play)
    started = time.time()
    finished = run_in_mainloop(
        app,
        lambda: time.time() - started > 0.2 and getattr(app, "_active_script", None) is None,
        timeout=timeout,
    )
    if not finished:
        raise AssertionError("script did not finish:\n" + comm_text(app, mode))
    return comm_text(app, mode)
