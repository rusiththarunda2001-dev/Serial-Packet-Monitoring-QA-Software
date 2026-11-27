"""CHK - checksums (core functions and the dialogs)."""

import pytest

from conftest import OFF, send_row, receive_row, set_rows
from core.checksum import (
    append_checksum,
    build_checksum_preview_text,
    check_checksum_rule,
    compute_checksum,
    parse_rule,
    verify_checksum,
    ChecksumError,
)
from core.checksum_rules import CHECKSUM_OPTIONS
from core.receive_matcher import find_matches

DATA = b"123456789"

# Published check values for "123456789", high byte first.
CHECK_VALUES = {
    "CRC-7": "75", "CRC-8": "F4", "CRC-DOW": "A1", "CRC-CCITT": "29 B1",
    "CRC-XMODEM": "31 C3", "CRC-16": "BB 3D", "CRC-MODBUS": "4B 37", "CRC-32": "CB F4 39 26",
    "MOD256": "DD", "MOD65536": "01 DD", "XOR": "31", "LRC": "23", "-MOD256": "23",
}


def hexs(data):
    return data.hex(" ").upper()


@pytest.mark.parametrize("name,expected", CHECK_VALUES.items())
def test_CHK_07_standard_check_values(name, expected):
    assert hexs(compute_checksum(DATA, name)) == expected
    frame = append_checksum(DATA, name)
    assert verify_checksum(frame, name)
    assert not verify_checksum(frame[:-1] + b"\x00", name)


def test_CHK_08_low_byte_first():
    assert hexs(compute_checksum(DATA, "CRC-16 L")) == "3D BB"
    label = "CRC-MODBUS L # MODBUS RTU checksum. Lower Byte first ('Little Endian')"
    assert hexs(compute_checksum(DATA, label)) == "37 4B"
    read = bytes.fromhex("01 03 00 00 00 02")
    assert hexs(append_checksum(read, CHECKSUM_OPTIONS[3])) == "01 03 00 00 00 02 C4 0B"


@pytest.mark.parametrize("label", CHECKSUM_OPTIONS)
def test_CHK_01_every_list_option_is_valid(label):
    assert check_checksum_rule(label) is None


def test_CHK_09_custom_crc_matches_predefined():
    assert compute_checksum(DATA, "CRC:16,8005,FFFF,0000,Yes,Yes") == compute_checksum(DATA, "CRC-MODBUS")
    assert (compute_checksum(DATA, "crc: 32, 04C11DB7, FFFFFFFF, FFFFFFFF, yes, yes")
            == compute_checksum(DATA, "CRC-32"))
    assert compute_checksum(DATA, "CRC:8,07,00,55,No,No").hex().upper() == "A1"
    assert hexs(compute_checksum(DATA, "CRC:12,80F,000,000,No,Yes")) == "0D AF"


@pytest.mark.parametrize("bad", [
    "CRC-99", "CRC:16,8005,FFFF", "CRC:40,1,0,0,No,No", "CRC:8,1FF,00,00,No,No",
    "CRC:8,07,00,00,maybe,No", "CRC:8,XY,00,00,No,No",
])
def test_CHK_10_invalid_checksum_text(bad):
    assert check_checksum_rule(bad)
    assert parse_rule(bad) == "unsupported"


def test_CHK_11_modbus_ascii_lrc():
    frame = append_checksum(b":010300000001\r\n", "LRC-ASCII")
    assert frame == b":010300000001FB\r\n"
    assert verify_checksum(frame, "LRC-ASCII")
    assert not verify_checksum(b":010300000001FA\r\n", "LRC-ASCII")
    assert append_checksum(b":010300000001", "LRC-ASCII") == b":010300000001FB"
    with pytest.raises(ChecksumError):
        compute_checksum(b"hello", "LRC-ASCII")


def test_CHK_12_receive_with_a_new_crc():
    rows = [("☑", "Reply", "AA ?", "CRC-CCITT", "Detect Checksum OK", "HEX")]
    good = append_checksum(b"\xAA\x05", "CRC-CCITT")
    assert [m.checksum_ok for m in find_matches(good, rows, lambda r: r)] == [True]
    assert find_matches(good[:-1] + b"\x00", rows, lambda r: r) == []


@pytest.mark.parametrize("old", [
    "MOD256 # simple one byte sum on all but the last character",
    "XOR # simple XOR on all but the last character",
    OFF,
])
def test_CHK_13_old_project_labels(old):
    assert check_checksum_rule(old) is None


def test_CHK_02_preview_text():
    preview, description = build_checksum_preview_text(DATA, "CRC-32", "HEX")
    assert "CB F4 39 26" in preview.upper()
    assert description
    preview, _ = build_checksum_preview_text(DATA, "CRC-99", "HEX")
    assert preview


# ---------------------------------------------------------------- dialogs

def test_CHK_13_old_label_in_dialog_and_SND_15_sent_with_checksum(app, dialogs):
    set_rows(app, [send_row("Old", "50 49 4E 47",
                            checksum="MOD256 # simple one byte sum on all but the last character")])
    app.routes.open_send_sequence_editor(0)
    app.update()
    dlg = app.routes._open_dialog
    assert str(dlg.checksum_combo.cget("state")) != "readonly"  # CHK-01: text can be typed

    dlg.checksum_combo.set("CRC-99")
    dlg._update_checksum_preview()
    dlg._on_ok()
    app.update()
    assert dlg.winfo_exists(), "an invalid checksum must not close the dialog"   # CHK-10
    assert dialogs.texts("error")

    dlg.checksum_combo.set("CRC-32")
    dlg._update_checksum_preview()
    assert dlg.checksum_preview_label.cget("text")   # CHK-02: a preview is shown
    dlg._on_ok()   # SND-02: OK saves and closes
    app.update()
    assert app._send_rows[0][4] == "CRC-32"

    app._send_sequence(app.send_tree.get_children()[0])
    assert app.comm_service.sent[-1] == b"PING" + compute_checksum(b"PING", "CRC-32")


def test_CHK_10_receive_dialog_refuses_invalid_checksum(app, dialogs):
    set_rows(app, receive=[receive_row("R", "AA", comment="x")])
    app.routes.open_receive_sequence_editor(0)
    app.update()
    dlg = app.routes._open_dialog
    dlg.checksum_combo.set("CRC:8,07,00,00,No,Maybe")
    dlg._on_ok()
    app.update()
    assert dlg.winfo_exists()
    assert dialogs.texts("error")
    dlg.checksum_combo.set("CRC-16 L # my note")
    dlg._on_ok()
    app.update()
    assert app._receive_rows[0][3] == "CRC-16 L # my note"
