"""EDT - the byte editor used in the send and receive sequence dialogs."""

import tkinter as tk
from types import SimpleNamespace

import pytest

from conftest import create_tk
from ui.sequence_text_editor import SequenceTextEditor


class Editor:
    """Small driver around SequenceTextEditor for readable tests."""

    def __init__(self, root):
        self.ed = SequenceTextEditor(root, sequence="", display_mode="HEX")
        self.ed.bell = lambda: None

    def load(self, seq, mode="HEX", cursor="end-1c"):
        self.ed.edit_mode.set(mode)
        self.ed._prev_mode = mode
        self.ed.load_sequence(seq)
        self.ed.seq_text.mark_set("insert", cursor)
        return self

    def key(self, char, keysym=None, state=0):
        return self.ed._handle_keypress(SimpleNamespace(char=char, keysym=keysym or char, state=state))

    def type(self, chars):
        for ch in chars:
            self.key(ch)
        return self

    def select(self, start, end):
        self.ed.seq_text.tag_add("sel", start, end)
        return self

    def paste(self, clip):
        self.ed.seq_text.clipboard_clear()
        self.ed.seq_text.clipboard_append(clip)
        self.ed._on_paste()
        return self

    @property
    def seq(self):
        return self.ed.get_sequence_string()

    @property
    def text(self):
        return self.ed.seq_text.get("1.0", "end-1c")


@pytest.fixture
def ed(dialogs):
    root = create_tk(tk.Tk)
    editor = Editor(root)
    editor.dialogs = dialogs
    yield editor
    root.destroy()


# EDT-01 HEX typing
def test_EDT_01_hex_typing(ed):
    ed.load("").type("0103AB")
    assert (ed.text, ed.seq) == ("01|03|AB|", "01 03 AB")


# EDT-02 invalid cells are reported, never sent as another value
def test_EDT_02_invalid_cell_reported(ed):
    ed.load("")
    ed.ed.seq_text.insert("1.0", "0103|1G|")
    assert ed.seq == "01 03"
    assert ed.ed.get_invalid_cells() == ["1G"]


# EDT-03 / EDT-04 Decimal
def test_EDT_03_decimal_255(ed):
    ed.load("", "Decimal").type("255")
    assert ed.seq == "FF"


def test_EDT_03_decimal_space_finishes_byte(ed):
    ed.load("", "Decimal").type("7 9")
    assert ed.seq == "07 09"


def test_EDT_04_decimal_260_becomes_26_then_0(ed):
    ed.load("", "Decimal").type("260")
    assert ed.seq == "1A 00"


def test_EDT_04_decimal_256_refused(ed):
    ed.load("", "Decimal").type("256")
    assert (ed.text, ed.seq) == ("25", "19")


# EDT-07 switching mode keeps the data
def test_EDT_07_switch_mode_keeps_data(ed):
    ed.load("", "ASCII").type("A|B")
    ed.ed.set_display_mode("HEX", skip_global_sync=True)
    assert ed.text == "41|7C|42|"
    assert ed.seq == "41 7C 42"


# EDT-13 / EDT-18 paste
@pytest.mark.parametrize("start,mode,cursor,clip,expected", [
    ("", "HEX", "end-1c", "01 03 00 00 00 02", "01 03 00 00 00 02"),
    ("AA", "HEX", "end-1c", "0102", "AA 01 02"),
    ("01 02", "HEX", "1.3", "0x0A, 0x0B", "01 0A 0B 02"),
    ("", "HEX", "end-1c", "01|03|", "01 03"),                    # copied from the editor
    ("", "Decimal", "end-1c", "1 3 0 255", "01 03 00 FF"),        # EDT-18
    ("", "ASCII", "end-1c", "A|B\r\n", "41 7C 42 0D 0A"),         # EDT-18 / EDT-19
])
def test_EDT_13_18_paste(ed, start, mode, cursor, clip, expected):
    ed.load(start, mode, cursor).paste(clip)
    assert ed.seq == expected


def test_EDT_13_invalid_paste_changes_nothing(ed):
    ed.load("").paste("01 XY 02")
    assert ed.seq == ""
    assert ed.dialogs.texts("warning"), "a warning explains the rejected paste"


# EDT-15 Delete key
@pytest.mark.parametrize("cursor,expected", [
    ("1.2", "01 00 02"),        # at the end of 01: removes the next byte
    ("1.4", "01 00 02"),        # inside 03: removes 03
    ("end-1c", "01 03 00 02"),  # at the end: nothing
])
def test_EDT_15_delete_key(ed, cursor, expected):
    ed.load("01 03 00 02", cursor=cursor).key("", "Delete")
    assert ed.seq == expected


# EDT-16 typing inside an existing byte
def test_EDT_16_type_at_start_of_byte_inserts(ed):
    ed.load("01 03 00 02", cursor="1.3").type("55")
    assert ed.seq == "01 55 03 00 02"


def test_EDT_16_type_inside_byte_inserts_new_byte(ed):
    ed.load("01 03 00 02", cursor="1.4").type("5")
    assert ed.seq == "01 05 03 00 02"
    ed.type("A")
    assert ed.seq == "01 5A 03 00 02"


def test_EDT_16_type_after_byte(ed):
    ed.load("01 03", cursor="1.2").type("FF")
    assert ed.seq == "01 FF 03"


# EDT-17 selection
def test_EDT_17_typing_replaces_selection(ed):
    ed.load("01 03 00 02").select("1.3", "1.9").type("FF")
    assert ed.seq == "01 FF 02"


def test_EDT_17_select_all_backspace(ed):
    ed.load("01 03 00 02").select("1.0", "end-1c").key("", "BackSpace")
    assert ed.seq == ""


def test_EDT_17_partial_selection_deletes_whole_bytes(ed):
    ed.load("01 03 00 02").select("1.4", "1.7").key("", "Delete")
    assert ed.seq == "01 02"


def test_EDT_17_cut(ed):
    ed.load("01 03 00 02").select("1.3", "1.6")
    ed.ed._on_cut()
    assert ed.seq == "01 00 02"
    assert ed.ed.seq_text.clipboard_get() == "03|"


# EDT-19 | in ASCII
def test_EDT_19_pipe_in_ascii(ed):
    ed.load("", "ASCII").type("A|B")
    assert (ed.text, ed.seq) == ("A|7C|B|", "41 7C 42")


# EDT-20 blocked Ctrl keys
def test_EDT_20_ctrl_t_blocked(ed):
    ed.load("01")
    assert ed.key("\x14", "t", state=4) == "break"
    assert ed.seq == "01"


# SND-23 / SND-24 the ? byte
def test_SND_23_wildcard_key_at_start(ed):
    ed.load("03", cursor="1.0").key("", "F7")
    assert ed.seq == "? 03"


def test_SND_23_wildcard_after_half_byte(ed):
    ed.load("").type("0?")
    assert ed.seq == "00 ?"


def test_SND_24_wildcard_in_hex_and_ascii(ed):
    ed.load("")
    ed.key("", "F7")
    ed.type("03")
    ed.key("?", "question")
    assert (ed.text, ed.seq) == ("?|03|?|", "? 03 ?")
    ed.ed.set_display_mode("ASCII", skip_global_sync=True)
    assert ed.text == "<?>|03|<?>|"
    ed.key("?", "question")          # in ASCII, ? is the character 3F
    ed.ed.set_display_mode("HEX", skip_global_sync=True)
    assert ed.seq == "? 03 ? 3F"
