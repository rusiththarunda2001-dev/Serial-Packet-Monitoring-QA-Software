"""SCR - the script engine, run end to end against a fake device."""

import re

import pytest

from conftest import CRC_MODBUS_L, receive_row, run_script, send_row, set_rows
from core.checksum import append_checksum
from core.script_engine import check_script


def lines_with(text, part):
    return [line for line in text.splitlines() if part in line]


@pytest.fixture
def ping_app(app):
    """Ping is answered with PONG. "Off" is an unticked receive sequence."""
    app.comm_service.responder = lambda data: b"PONG" if data == b"PING" else None
    set_rows(app, [send_row("Ping", "50 49 4E 47")],
             [receive_row("Pong", "50 4F 4E 47", comment="pong!"),
              receive_row("Off", "4F 46 46", active=False)])
    return app


# ---------------------------------------------------------------- normal use

def test_SCR_20_21_30_39_41_42_45_receive_counters(ping_app):
    out = run_script(ping_app, [
        'StartCommunication()',
        'SendSequence("Ping", 50, 3)',
        'Pause(300)',
        'GetReceiveCounter("Pong")',
        'if GetReceiveCounter("pong") == 3: Comment("PASS: 3 replies")',
        'ResetReceiveCounter()',
        'GetReceiveCounter("Pong")',
        'SendSequence("Ping", 0, 1)',
        'WaitForSequence("Pong", 1, 1000)',
        'GetReceiveCounter(0)',
        'Comment("count=" + str(GetReceiveCounter("Pong")))',
    ])
    assert len(lines_with(out, "[TX] - PING")) == 4                    # SCR-21 (3) + 1
    assert len(lines_with(out, "[RX] - PONG   pong!")) == 4            # RCV-04 comment
    assert 'Row 4: "Pong" was received 3 time(s) since the script started.' in out   # SCR-39
    assert "PASS: 3 replies" in out                                    # SCR-41 / SCR-30
    assert "Receive counters set to 0." in out                         # SCR-42
    assert 'Row 7: "Pong" was received 0 time(s) since the counters were reset.' in out
    assert 'Row 10: "Pong" was received 1 time(s) since the counters were reset.' in out  # SCR-44 number
    assert "count=1" in out                                            # SCR-45
    assert "Script stopped" not in out


def test_SCR_74_counter_of_unticked_sequence(ping_app):
    out = run_script(ping_app, ['GetReceiveCounter("Off")'])
    assert 'Script stopped at row 1: The receive sequence "Off" is switched off' in out


def test_SCR_22_name_ignores_case_and_spaces(ping_app):
    out = run_script(ping_app, ['StartCommunication()', 'SendSequence(" ping ", 0, 1)'])
    assert lines_with(out, "[TX] - PING")


def test_SCR_23_24_27_wait(ping_app):
    out = run_script(ping_app, [
        'StartCommunication()',
        'SendSequence("Ping", 0, 1)',
        'WaitForSequence("Pong", 1, 500)',
        'WaitForSequence("Pong", 1, 300)',      # SCR-27: the first PONG is not reused
    ])
    assert 'Row 3: "Pong" was not received' not in out                 # SCR-23
    assert 'Row 4: "Pong" was not received within 300 ms. The script continues.' in out  # SCR-24


def test_SCR_29_wait_by_number(ping_app):
    out = run_script(ping_app, ['StartCommunication()', 'SendSequence("Ping", 0, 1)',
                                'WaitForSequence(0, 1, 500)'])
    assert "was not received" not in out and "Script stopped" not in out


def test_SCR_32_clear_screen(ping_app):
    out = run_script(ping_app, ['Comment("first")', 'ClearScreen()', 'Comment("second")'])
    assert "first" not in out and "second" in out


def test_SCR_33_stop_communication(ping_app):
    run_script(ping_app, ['StartCommunication()', 'SendSequence("Ping", 0, 1)', 'StopCommunication()'])
    assert ping_app.comm_service.sent == [b"PING"]
    assert not ping_app.comm_service.is_connected()


def test_SCR_03_empty_script(app, dialogs):
    app.insert_script_lines([], replace=True)
    app._on_script_play()
    assert "The script editor is empty." in dialogs.texts("info")
    assert getattr(app, "_active_script", None) is None


# ---------------------------------------------------------------- errors

ERRORS = [
    ("SCR-50", ['SendSequence("Ping", 100, 1)'], False, "Communication is not started."),
    ("SCR-51", ['StartCommunication()', 'SendSequence("Nope", 0, 1)'], True,
     'row 2: There is no send sequence called "Nope".'),
    ("SCR-52", ['SendSequence("Ping", "abc", 1)'], True, "must be a number of milliseconds"),
    ("SCR-53", ['SendSequence("Ping", 100, 0)'], True, "must be at least 1. You wrote 0."),
    ("SCR-54", ['SendSequence("Ping", -5, 1)'], True, "cannot be below 0. You wrote -5."),
    ("SCR-55", ['SendSequence("Ping")'], True, "SendSequence is missing a value or has too many."),
    ("SCR-56", ['sendsequence("Ping",0,1)'], True,
     '"sendsequence" must be written with the same capital letters: SendSequence'),
    ("SCR-57", ['SendSequense("Ping",0,1)'], True, "Did you mean SendSequence?"),
    ("SCR-58", ['Foo()'], True, '"Foo" is not a known command.'),
    ("SCR-59", ['SendSequence("Ping", 100, 3'], True, "This line is not written correctly."),
    ("SCR-60", ['ClearScreen'], True, "ClearScreen needs brackets at the end"),
    ("SCR-61", ['import os'], True, "Lines starting with import are not allowed"),
    ("SCR-62a", ['open("x.txt")'], True, '"open" is not a known command.'),
    ("SCR-62b", ['__import__("os")'], True, '"__import__" is not a known command.'),
    ("SCR-63", ['WaitForSequence("Pong", 0, 1000)'], True, "must be 1 or more"),
    ("SCR-64", ['WaitForSequence("Pong", -1, -1)'], True, "also needs a wait time"),
    ("SCR-65", ['WaitForSequence("Pong", 1, -5)'], True, "must be 0 or more"),
    ("SCR-66", ['StartCommunication()', 'WaitForSequence("Off", 1, 100)'], True,
     'The receive sequence "Off" is switched off.'),
    ("SCR-67", ['WaitForSequence(99, 1, 100)'], True, "There is no receive sequence number 99."),
    ("SCR-70", ['SetDTR("maybe")'], True, 'SetDTR needs "ON" or "OFF".'),
    ("SCR-72", ['Pause(1.5)'], True, "The time in Pause must be a number of milliseconds"),
    ("SCR-73", ['GetReceiveCounter("Nope")'], True, 'There is no receive sequence called "Nope".'),
    ("SCR-75a", ['GetReceiveCounter()'], True, "GetReceiveCounter is missing a value"),
    ("SCR-75b", ['ResetReceiveCounter(1)'], True, "ResetReceiveCounter is missing a value"),
]


@pytest.mark.parametrize("qa_id,script,connected,message", ERRORS, ids=[e[0] for e in ERRORS])
def test_SCR_errors(ping_app, qa_id, script, connected, message):
    ping_app.comm_service.connected = connected
    out = run_script(ping_app, script)
    stopped = lines_with(out, "Script stopped at row")
    assert stopped, out
    assert message.lower() in stopped[-1].lower(), stopped[-1]
    assert ping_app.comm_service.sent == []


# ---------------------------------------------------------------- RS485 addresses

READ = "? 03 00 00 00 02"


@pytest.fixture
def bus_app(app):
    """Devices 01 and 05 answer a read; any other address stays silent."""
    def device(data):
        if data[1:2] == b"\x03" and data[0] in (1, 5):
            return append_checksum(bytes([data[0], 3, 4, 0, 10, 0, 11]), CRC_MODBUS_L)
        return None
    app.comm_service.responder = device
    set_rows(app, [send_row("Read", READ, checksum=CRC_MODBUS_L), send_row("Plain", "50 49")],
             [receive_row("Reply", "? 03 04", checksum=CRC_MODBUS_L, comment="reply")])
    return app


def test_SCR_48_49_76_77_addressed_polling(bus_app):
    out = run_script(bus_app, [
        'StartCommunication()',
        'SendSequence("Read", 0, 1, "01")',
        'WaitForSequence("Reply", 1, 500)',
        'SendSequence("Read", 0, 1, 2)',            # SCR-76 number as the address
        'WaitForSequence("Reply", 1, 300)',
        'SendSequence("Read", 0, 1, "05")',
        'WaitForSequence("Reply", 1, 500)',
        'GetReceiveCounter("Reply")',
        'SendSequence("Read", 0, 1)',               # SCR-77 missing address
    ], mode="HEX")
    sent = [d.hex(" ").upper() for d in bus_app.comm_service.sent]
    assert sent == ["01 03 00 00 00 02 C4 0B",       # SCR-48 address + CRC filled in
                    "02 03 00 00 00 02 C4 38",
                    "05 03 00 00 00 02 C5 8F"]
    assert 'Row 3: "Reply" was not received' not in out
    assert 'Row 5: "Reply" was not received within 300 ms.' in out       # RCV-26 only one address
    assert 'Row 8: "Reply" was received 2 time(s)' in out                 # SCR-49 / RCV-25 / RCV-27
    assert re.search(r"Script stopped at row 9: .*parameter byte", out)


def test_SCR_79_wrong_address_value_checked():
    problems = check_script('SendSequence("Read", 0, 1, "GG")\nSendSequence("Read", 0, 1, "05")',
                            ["Read"], [])
    assert len(problems) == 1
    assert problems[0].startswith("Row 1:") and "GG is not a HEX byte" in problems[0]


def test_SND_25_26_manual_send_asks_for_address(bus_app, dialogs, monkeypatch):
    from tkinter import simpledialog
    answers = iter(["zz", "0A"])
    monkeypatch.setattr(simpledialog, "askstring", lambda *a, **k: next(answers))
    bus_app.comm_service.connected = True
    bus_app._send_sequence(bus_app.send_tree.get_children()[0])
    assert any("zz is not a HEX byte" in t for t in dialogs.texts("warning"))   # SND-26
    assert bus_app.comm_service.sent[-1].hex(" ").upper() == "0A 03 00 00 00 02 C5 70"
