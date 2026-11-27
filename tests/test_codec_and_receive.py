"""SND / RCV / DSP - packet building, receive matching and the communication window."""

import pytest

from conftest import CRC_MODBUS_L, OFF, comm_text, receive_row, set_rows
from core.checksum import append_checksum
from core.comm_service import RxEvent
from core.receive_matcher import find_matches
from core.sequence_codec import (
    SequenceEncodeError,
    compile_receive_pattern,
    count_wildcards,
    encode_sequence,
    fill_wildcards,
    format_sequence_display,
    parse_parameter_values,
)

READ = "? 03 00 00 00 02"


# SND-25 / SND-26 / SCR-79 address values
@pytest.mark.parametrize("value,expected", [("05", b"\x05"), ("0x0a, 5", b"\x0a\x05"), (10, b"\x0a")])
def test_SND_26_parameter_values(value, expected):
    assert parse_parameter_values(value) == expected


@pytest.mark.parametrize("bad", ["", "GG", "123", 300, True, 1.5])
def test_SND_26_bad_parameter_values(bad):
    with pytest.raises(SequenceEncodeError):
        parse_parameter_values(bad)


# SND-23 / SND-27 the ? byte
def test_SND_23_fill_wildcards_and_crc():
    assert count_wildcards(READ) == 1
    assert fill_wildcards(READ, b"\x01") == "01 03 00 00 00 02"
    frame = append_checksum(encode_sequence(fill_wildcards(READ, b"\x01")), CRC_MODBUS_L)
    assert frame.hex(" ").upper() == "01 03 00 00 00 02 C4 0B"


def test_SND_27_wrong_number_of_values():
    with pytest.raises(SequenceEncodeError, match="1 parameter byte"):
        fill_wildcards(READ, b"\x01\x02")


def test_SND_23_unfilled_wildcard_cannot_be_sent():
    with pytest.raises(SequenceEncodeError):
        encode_sequence(READ)


def test_SND_24_wildcard_display():
    assert format_sequence_display(READ, "HEX") == "? 03 00 00 00 02"
    assert format_sequence_display(READ, "ASCII").startswith("<?>")


# RCV-25 / RCV-27 receive matching with ?
def test_RCV_25_wildcard_matches_any_byte():
    rows = [("☑", "Reply", "? 03 04", OFF, "Detect Checksum OK", "HEX"),
            ("☑", "Dev5", "05 03 04", OFF, "Detect Checksum OK", "HEX")]
    matches = find_matches(bytes.fromhex("01 03 04 00 0A 00 0B 05 03 04 00 01"), rows, lambda r: r)
    assert [m.name for m in matches] == ["Reply", "Reply", "Dev5"]
    assert matches[0].data == bytes.fromhex("01 03 04")
    assert matches[1].data == bytes.fromhex("05 03 04")
    assert compile_receive_pattern("? 03") == [None, 3]


def test_RCV_27_wildcard_with_checksum():
    reply = append_checksum(bytes.fromhex("01 03 04 00 0A 00 0B"), CRC_MODBUS_L)
    rows = [("☑", "Reply", "? 03 04", CRC_MODBUS_L, "Detect Checksum OK", "HEX")]
    assert [m.checksum_ok for m in find_matches(reply, rows, lambda r: r)] == [True]
    assert find_matches(reply[:-1] + b"\x00", rows, lambda r: r) == []


# DSP-02 / RCV-04 / RCV-14 one line per received packet
@pytest.fixture
def display_app(app):
    set_rows(app, receive=[receive_row("Reply01", "01 03 04"), receive_row("Reply05", "05 03 04")])
    return app


def show(app, hex_text):
    for widget in app._comm_texts.values():
        widget.configure(state="normal")
        widget.delete("1.0", "end")
    app._handle_comm_event(RxEvent(bytes.fromhex(hex_text)))
    return comm_text(app, "HEX")


def test_DSP_02_one_packet_one_line(display_app):
    text = show(display_app, "01 03 04 01 00 01 01 3B 9F")
    assert len(text.splitlines()) == 1
    assert text.rstrip().endswith('"Reply01" received')      # RCV-04 default comment


def test_RCV_14_several_matches_in_one_chunk(display_app):
    text = show(display_app, "FF 01 03 04 01 00 01 01 3B 9F 05 03 04 05 00 05 01 7D AF")
    lines = text.splitlines()
    assert len(lines) == 3          # stray FF, then one line per reply
    assert lines[1].rstrip().endswith('"Reply01" received')
    assert lines[2].rstrip().endswith('"Reply05" received')


def test_DSP_02_unmatched_data_on_one_line(display_app):
    assert len(show(display_app, "AA BB").splitlines()) == 1
