"""SND / RCV / EDT - the send and receive sequence dialogs and the sequence lists."""

import pytest

from conftest import TICK, receive_row, send_row, set_rows
from core.receive_actions import parse_receive_action


def answer_name(app, i):
    action = parse_receive_action(app._receive_rows[i])
    if action.answer_send_index < 0:
        return "No answer"
    return app._send_rows[action.answer_send_index][1]


@pytest.fixture
def answers_app(app):
    """Read01 is the answer of Reply01, Other the answer of R2."""
    set_rows(app,
             [send_row("Ping", "50"),
              send_row("Read01", "01 03 00 00 00 02", checksum="CRC-MODBUS L"),
              send_row("Other", "AA")],
             [receive_row("Reply01", "01 03 04", action="Answer", answer=1),
              receive_row("R2", "AA", action="Answer", answer=2)])
    return app


def names(rows):
    return [r[1] for r in rows]


# SND-07 / RCV-23 answers follow reordering
def test_RCV_23_answers_follow_reordering(answers_app):
    app = answers_app
    app.update_send_sequence(1, 0, "Read01", "01 03 00 00 00 02", checksum="CRC-MODBUS L")
    assert names(app._send_rows)[0] == "Read01"          # SND-07 reorder with the index
    assert (answer_name(app, 0), answer_name(app, 1)) == ("Read01", "Other")
    app.update_send_sequence(2, 0, "Other", "AA")
    assert (answer_name(app, 0), answer_name(app, 1)) == ("Read01", "Other")


# RCV-22 answers after deleting a send sequence
def test_RCV_22_answers_after_delete(answers_app):
    app = answers_app
    app.delete_send_sequence(names(app._send_rows).index("Ping"))
    assert (answer_name(app, 0), answer_name(app, 1)) == ("Read01", "Other")
    app.delete_send_sequence(names(app._send_rows).index("Read01"))
    assert (answer_name(app, 0), answer_name(app, 1)) == ("No answer", "Other")


# RCV-01 / RCV-02 new receive sequence
def test_RCV_01_02_new_receive_defaults(app):
    app.routes.add_receive_sequence()
    app.update()
    dlg = app.routes._open_dialog
    assert app._receive_rows[-1][0] == TICK                       # RCV-01 active straight away
    assert dlg._current_action_type == "Comment"                  # RCV-02
    assert dlg.answer_combo.get() == "No answer"
    dlg.on_close()


# EDT-23 / SND-04 Add then Cancel
def test_EDT_23_add_cancel_receive(app):
    set_rows(app, receive=[receive_row("Keep", "AA")])
    app._project_dirty = False
    app.routes.add_receive_sequence()
    app.update()
    app.routes._open_dialog.on_close()
    app.update()
    assert names(app._receive_rows) == ["Keep"]
    assert app._project_dirty is False


def test_SND_04_add_cancel_send(app):
    set_rows(app, [send_row("Keep", "AA")])
    app._project_dirty = False
    app.routes.add_send_sequence()
    app.update()
    app.routes._open_dialog.on_close()
    app.update()
    assert names(app._send_rows) == ["Keep"]
    assert app._project_dirty is False


# SND-01 / SND-03 Add, Apply, then Cancel keeps it
def test_SND_01_03_add_apply_cancel_keeps_row(app):
    app.routes.add_send_sequence()
    app.update()
    dlg = app.routes._open_dialog
    dlg.sequence_editor.load_sequence("11 22")
    assert dlg._save_sequence()
    dlg.on_close()
    app.update()
    assert names(app._send_rows) == ["New Sequence"]
    assert app._send_rows[0][2] == "11 22"


# EDT-21 save checks / EDT-22 repeat time
@pytest.fixture
def send_dialog(app):
    set_rows(app, [send_row("Other", "AA"), send_row("Read01", "01 03")])
    app.routes.open_send_sequence_editor(1)
    app.update()
    dlg = app.routes._open_dialog
    yield dlg
    if dlg.winfo_exists():
        dlg.destroy()


def _set(entry, text):
    entry.delete(0, "end")
    entry.insert(0, text)


def test_EDT_21_empty_name_refused(send_dialog, dialogs):
    _set(send_dialog.name_entry, "")
    assert send_dialog._save_sequence() is False
    assert dialogs.texts("error")


def test_EDT_21_duplicate_name_refused(send_dialog, dialogs):
    _set(send_dialog.name_entry, "other")          # differs only in case
    assert send_dialog._save_sequence() is False
    assert dialogs.texts("error")


def test_EDT_21_empty_sequence_refused(send_dialog, dialogs):
    send_dialog.sequence_editor.load_sequence("")
    assert send_dialog._save_sequence() is False
    assert dialogs.texts("error")


def test_EDT_21_invalid_byte_refused(send_dialog, dialogs):
    send_dialog.sequence_editor.load_sequence("")
    send_dialog.sequence_editor.seq_text.insert("1.0", "05|0G|")
    assert send_dialog._save_sequence() is False
    assert "0G" in dialogs.texts("error")[-1]


def test_EDT_22_bad_repeat_time_refused(send_dialog, dialogs):
    _set(send_dialog.repeat_seconds_entry, "abc")
    assert send_dialog._save_sequence() is False
    assert dialogs.texts("error")


def test_EDT_21_valid_save(app, send_dialog):
    _set(send_dialog.name_entry, "Read05")
    send_dialog.sequence_editor.load_sequence("05 03")
    _set(send_dialog.repeat_seconds_entry, "0.5")
    assert send_dialog._save_sequence() is True
    row = app._send_rows[1]
    assert (row[1], row[2], row[6]) == ("Read05", "05 03", 0.5)
    assert send_dialog._save_sequence() is True       # keeping its own name is fine


# EDT-24 / SND-06 delete asks first
def test_EDT_24_delete_no_keeps_sequence(app, dialogs):
    set_rows(app, [send_row("Other", "AA"), send_row("Read05", "05 03")],
             [receive_row("R2", "AA", action="Answer", answer=0)])
    app.routes.open_send_sequence_editor(0)
    app.update()
    dlg = app.routes._open_dialog
    dialogs.answer = False
    dlg._on_delete()
    app.update()
    assert names(app._send_rows) == ["Other", "Read05"]
    assert "R2" in dialogs.texts("ask")[-1]           # names the receive sequence that uses it
    dialogs.answer = True
    dlg._on_delete()
    app.update()
    assert names(app._send_rows) == ["Read05"]
    assert answer_name(app, 0) == "No answer"


# RCV-28 rename keeps the automatic comment in step
def test_RCV_28_rename_updates_automatic_comment(app):
    set_rows(app, receive=[receive_row("Reply01", "01 03 04", comment='"Reply01" received')])
    app.routes.open_receive_sequence_editor(0)
    app.update()
    dlg = app.routes._open_dialog
    _set(dlg.name_entry, "Reply02")
    assert dlg._save_sequence()
    assert app._receive_rows[0][8] == '"Reply02" received'
    _set(dlg.comment_entry, "my own text")
    _set(dlg.name_entry, "Reply03")
    assert dlg._save_sequence()
    assert app._receive_rows[0][8] == "my own text"
    dlg.destroy()
