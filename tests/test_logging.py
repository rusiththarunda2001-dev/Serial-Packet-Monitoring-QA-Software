"""LOG - Createlog and StartLogging / StopLogging from a script."""

import pytest

from conftest import receive_row, run_script, send_row, set_rows


@pytest.fixture
def ping_app(app):
    app.comm_service.responder = lambda data: b"PONG" if data == b"PING" else None
    set_rows(app, [send_row("Ping", "50 49 4E 47")], [receive_row("Pong", "50 4F 4E 47", comment="pong!")])
    return app


def read(path):
    return path.read_text(encoding="utf-8")


def test_LOG_01_createlog(ping_app, tmp_path):
    log = tmp_path / "run1.txt"
    out = run_script(ping_app, ['StartCommunication()', 'SendSequence("Ping", 0, 1)', 'Pause(200)',
                                'Createlog(r"{}", "ASCII")'.format(log)])
    assert "Log saved to {}".format(log) in out
    text = read(log)
    assert "[TX] - PING" in text
    assert "[RX] - PONG   pong!" in text       # the reply that arrived just before


def test_LOG_03_createlog_replaces_file(ping_app, tmp_path):
    log = tmp_path / "run.txt"
    log.write_text("old contents", encoding="utf-8")
    out = run_script(ping_app, ['Comment("new")', 'Createlog(r"{}", "ASCII")'.format(log)])
    assert "(the old file was replaced)" in out
    assert "old contents" not in read(log) and "new" in read(log)


@pytest.mark.parametrize("qa_id,command,message", [
    ("LOG-05", 'Createlog(r"{tmp}\\x.txt", "PDF")', 'The log type "PDF" is not known.'),
    ("LOG-06", 'Createlog("", "ASCII")', "Createlog needs a file name."),
    ("LOG-07", 'Createlog(r"{tmp}\\nope\\x.txt", "ASCII")', "Could not save the log: the folder"),
], ids=["LOG-05", "LOG-06", "LOG-07"])
def test_LOG_errors(ping_app, tmp_path, qa_id, command, message):
    out = run_script(ping_app, [command.format(tmp=tmp_path)])
    assert "Script stopped at row 1: " + message in out


def test_LOG_09_start_stop_logging(ping_app, tmp_path):
    log = tmp_path / "run2.txt"
    out = run_script(ping_app, [
        'StartCommunication()',
        'SendSequence("Ping", 0, 1)',
        'Comment("before logging")',
        'Pause(200)',
        'StartLogging(r"{}", "ASCII")'.format(log),
        'SendSequence("Ping", 0, 1)',
        'Pause(200)',
        'StopLogging()',
    ])
    assert "Logging started: {} (ASCII).".format(log) in out
    assert "Logging stopped. The log is saved in {}".format(log) in out
    text = read(log)
    assert "before logging" not in text                 # only data after StartLogging
    assert text.count("[TX] - PING") == 1
    assert "[RX] - PONG   pong!" in text               # including the last reply
