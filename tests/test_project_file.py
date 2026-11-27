"""PRJ - saving and loading projects, and the unsaved-changes marker."""

import openpyxl
import pytest

from conftest import CRC_MODBUS_L, receive_row, send_row, set_rows

SCRIPT = ['StartCommunication()', 'SendSequence("Ping", 100, 3)', 'WaitForSequence("Pong", 1, 2000)']


@pytest.fixture
def standard_app(app):
    app.project_settings.update({"channel": "COM7", "baud_rate": "115200", "parity": "Even"})
    set_rows(app,
             [send_row("Ping", "50 49 4E 47"),
              send_row("Read", "? 03 00 00 00 02", checksum=CRC_MODBUS_L, periodic=True, interval=2.5)],
             [receive_row("Pong", "50 4F 4E 47", comment="pong!"),
              receive_row("Reply", "? 03 04", checksum=CRC_MODBUS_L, action="Answer", answer=0),
              receive_row("Quit", "51", action="Stop", active=False)])
    app.insert_script_lines(SCRIPT, replace=True)
    app.apply_global_display_mode("ASCII")
    app.update()
    return app


def test_PRJ_01_02_round_trip(standard_app, tmp_path):
    app = standard_app
    path = tmp_path / "QA_Standard.xlsx"
    settings = app.project_settings.as_dict()
    send, receive = list(app._send_rows), list(app._receive_rows)

    app.save_project_to_path(str(path))
    assert path.exists()
    assert app.title().endswith("QA_Standard.xlsx")          # PRJ-01: no * after saving

    app.reset_project_state()                                 # PRJ-14
    assert app._send_rows == [] and app._receive_rows == []

    app.load_project_from_path(str(path))
    assert app.project_settings.as_dict() == settings
    assert app._send_rows == send
    assert app._receive_rows == receive
    assert app.get_display_mode() == "ASCII"
    assert app.get_script_text().strip().splitlines() == SCRIPT
    assert not app.title().endswith("*")


def test_PRJ_03_excel_layout(standard_app, tmp_path):
    path = tmp_path / "layout.xlsx"
    standard_app.save_project_to_path(str(path))
    workbook = openpyxl.load_workbook(path)
    assert workbook.sheetnames == ["Sheet01_Settings", "Sheet02_Send_Sequences",
                                   "Sheet03_Receive_Sequences", "Sheet04_Script"]


def test_PRJ_08_dirty_marker(app):
    app.mark_project_clean()
    assert not app.title().endswith("*")
    app.routes.add_send_sequence()
    app.update()
    assert app.title().endswith("*")
    app.routes._open_dialog.destroy()


def test_PRJ_08_untick_receive_marks_dirty(app):
    set_rows(app, receive=[receive_row("Pong", "50")])
    app.mark_project_clean()
    row_id = app.receive_tree.get_children()[0]
    app.routes._toggle_receive_active(row_id)
    assert app._receive_rows[0][0] == "☐"
    assert app.title().endswith("*")
