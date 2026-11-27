"""BOT - the Gemini assistant, without a real Gemini call (a fake client answers)."""

import json
import time

import openpyxl
import pytest

from conftest import TICK, OFF, create_tk
from core.bot_files import AttachmentError, MAX_TEXT_CHARS, load_attachment
from core.bot_sequences import apply_proposal, parse_sequence_block


# ---------------------------------------------------------------- attachments

def test_BOT_73_text_and_log_files(tmp_path):
    log = tmp_path / "a.log"
    log.write_bytes("line1\r\nline2 é\n".encode("utf-8"))
    attachment = load_attachment(log)
    assert attachment.kind == "text" and attachment.text == "line1\nline2 é\n"
    cp = tmp_path / "cp.txt"
    cp.write_bytes("café".encode("cp1252"))
    assert load_attachment(cp).text == "café"


def test_BOT_75_long_text_is_shortened(tmp_path):
    path = tmp_path / "long.txt"
    path.write_bytes((("y" * 99) + "\n").encode() * 2000)
    attachment = load_attachment(path)
    assert attachment.truncated and len(attachment.text) <= MAX_TEXT_CHARS


def test_BOT_70_pdf(tmp_path):
    path = tmp_path / "ok.pdf"
    path.write_bytes(b"%PDF-1.4\n%%EOF\n")
    assert load_attachment(path).kind == "pdf"


def test_BOT_74_excel(tmp_path):
    path = tmp_path / "p.xlsx"
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Cmds"
    sheet.append(["Name", "Bytes"])
    sheet.append(["Ping", "50 49 4E 47"])
    sheet.append([None, None])
    sheet.append(["Num", 3.0])
    workbook.create_sheet("Empty")
    workbook.save(path)
    text = load_attachment(path).text
    assert "Ping | 50 49 4E 47" in text and "Num | 3" in text


@pytest.mark.parametrize("name,content", [
    ("bin.txt", b"ab\x00cd"),      # binary
    ("e.txt", b""),                # empty
    ("x.docx", b"PK"),             # type not supported
    ("fake.pdf", b"hello"),        # not really a PDF
    ("bad.xlsx", b"nope"),         # broken Excel
    ("missing.txt", None),         # does not exist
])
def test_BOT_76_rejected_files(tmp_path, name, content):
    path = tmp_path / name
    if content is not None:
        path.write_bytes(content)
    with pytest.raises(AttachmentError):
        load_attachment(path)


def test_BOT_76_empty_excel_rejected(tmp_path):
    path = tmp_path / "empty.xlsx"
    openpyxl.Workbook().save(path)
    with pytest.raises(AttachmentError):
        load_attachment(path)


def test_BOT_72_older_files_not_sent_again(tmp_path, monkeypatch):
    types = pytest.importorskip("google.genai").types
    import core.bot_client as bot_client

    pdf = tmp_path / "ok.pdf"
    pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")
    log = tmp_path / "a.log"
    log.write_text("hello\n", encoding="utf-8")
    p, a = load_attachment(pdf), load_attachment(log)
    turns = [("user", "q1", (p,)), ("model", "a1"), ("user", "q2", (a,))]
    contents = bot_client._build_contents(types, turns)
    assert [c.role for c in contents] == ["user", "model", "user"]
    monkeypatch.setattr(bot_client, "MAX_REQUEST_FILE_BYTES", a.request_size)
    contents = bot_client._build_contents(types, turns)
    assert "not sent again" in contents[0].parts[0].text


# ---------------------------------------------------------------- sequence proposals

BLOCK = json.dumps({
    "send": [{"name": "Read status", "data": "01 03 00 00 00 01", "checksum": "CRC-MODBUS"},
             {"name": "Hello", "data": "0x48, 0x49 <cr>"},
             {"name": "Bad", "data": "GG"}, {"name": "", "data": "01"},
             {"name": "read status", "data": "02"}, {"name": "Big", "data": "100"},
             {"name": "Weird", "data": "01", "checksum": "CRC32"}],
    "receive": [{"name": "Status reply", "data": "01 03 02", "checksum": "crc-modbus", "action": "comment"},
                {"name": "Ack", "data": "06", "action": "answer", "answer": "hello"},
                {"name": "Nak", "data": "15", "action": "answer", "answer": "Nope"},
                {"name": "Quit", "data": "51", "action": "stop"},
                {"name": "Ping", "data": "50"},
                {"name": "X", "data": "01", "action": "explode"}]})


def test_BOT_80_85_parse_sequence_block():
    proposal = parse_sequence_block(BLOCK)
    assert [s.name for s in proposal.send] == ["Read status", "Hello"]
    assert proposal.send[1].data == "48 49 0D"
    assert len(proposal.problems) == 6          # BOT-85 invalid entries are listed
    assert parse_sequence_block("not json").problems


def test_BOT_83_84_apply_proposal():
    send_rows = [("", "Ping", "50 49 4E 47", False, OFF, "HEX", 0.0)]
    recv_rows = [(TICK, "Ping", "50 49 4E 47", OFF, "Detect Checksum OK", "HEX",
                  "Answer", 0, "", True, False, False)]
    new_send, new_recv, _added_send, added_recv, _notes = apply_proposal(
        parse_sequence_block(BLOCK), send_rows, recv_rows, "HEX")
    assert len(new_send) == 3 and len(new_recv) == 5
    assert added_recv == ["Status reply", "Ack", "Nak", "Quit"]   # BOT-83 existing "Ping" skipped
    by_name = {r[1]: r for r in new_recv}
    assert by_name["Ack"][6:8] == ("Answer", 2)                    # BOT-84 answer link
    assert by_name["Nak"][6:8] == ("Comment", -1)                  # unknown answer
    assert by_name["Quit"][6] == "Stop" and by_name["Quit"][11] is True
    assert len(send_rows) == 1                                     # original lists unchanged


# ---------------------------------------------------------------- panel with a fake client

def test_BOT_01_31_41_70_81_panel(tmp_path, dialogs, monkeypatch):
    from tkinter import filedialog
    import core.ai_settings as ai_settings
    from ui.home_page import HomePage

    (tmp_path / "a.log").write_text("log line\n", encoding="utf-8")
    (tmp_path / "ok.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")
    (tmp_path / "bin.txt").write_bytes(b"ab\x00cd")
    picks = iter([str(tmp_path / n) for n in ("a.log", "ok.pdf", "bin.txt")])
    monkeypatch.setattr(filedialog, "askopenfilename", lambda **k: next(picks))
    monkeypatch.setattr(ai_settings, "load_api_key", lambda: "fake-key")
    real_settings = ai_settings.load_ai_settings
    monkeypatch.setattr(ai_settings, "load_ai_settings",
                        lambda: {**real_settings(), "privacy_notice_accepted": True})

    class FakeClient:
        def __init__(self, key, model):
            pass

        def stream_reply(self, system_text, history, question, cancel_event=None, attachments=()):
            assert "docklight-sequences" in system_text
            assert [x.name for x in attachments] == ["a.log", "ok.pdf"]
            yield "Here you go:\n```docklight-sequences\n"
            yield json.dumps({"send": [{"name": "Hi", "data": "48 49"}],
                              "receive": [{"name": "Ok", "data": "4F 4B", "action": "answer",
                                           "answer": "Hi"}]})
            yield '\n```\nAnd a script:\n```docklight\nSendSequence("Hi", 0, 1)\n```\nDone.'

    app = create_tk(HomePage)
    try:
        app._toggle_chatbot_panel()                         # BOT-01
        panel = app._chatbot_panel
        app.update()
        for _ in range(3):
            panel.attach_file()                             # BOT-70, BOT-76 (bin.txt refused)
        assert len(panel._pending_files) == 2
        assert dialogs.texts("warning")

        panel._client_factory = FakeClient
        assert panel.ask("make sequences")                  # BOT-31
        assert panel._pending_files == []
        for _ in range(200):
            app.update()
            time.sleep(0.02)
            if panel._request is None:
                break
        assert panel._request is None

        def walk(widget):
            for child in widget.winfo_children():
                yield child
                yield from walk(child)

        buttons = [w for w in walk(panel._history) if w.winfo_class() == "TButton"]
        texts = [b.cget("text") for b in buttons]
        assert "Add to project" in texts
        assert len(texts) > 1                               # BOT-41 script box buttons

        add = buttons[texts.index("Add to project")]
        add.invoke()                                        # BOT-81
        app.update()
        assert app._send_rows[0][1] == "Hi"
        assert app._receive_rows[0][6:8] == ("Answer", 0)
        assert str(add.cget("state")) == "disabled"
    finally:
        app._project_dirty = False
        app.destroy()
