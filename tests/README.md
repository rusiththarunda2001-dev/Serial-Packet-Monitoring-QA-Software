# Automated QA tests

These tests check the parts of `QA_TEST_SUITE.md` that don't need hardware.
A fake serial port (`FakeComm` in `conftest.py`) stands in for the device and
answers what the app sends. Each test name starts with its QA ID, e.g.
`test_EDT_15_delete_key` is QA test EDT-15.

## Run

```
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest tests
```

Useful options:

- `-k EDT`: run only the tests whose names contain EDT. This also works with `SCR_5`, `CHK_07` and so on.
- `-x`: stop at the first failure.
- `-v`: list every test with its result.

The run takes about 1–2 minutes. App windows open and close while it runs; don't click them.
No COM ports or Gemini key are needed. The tests use a temporary `APPDATA`
folder, so your saved settings and key are not touched.

## Files

| File | QA areas |
|---|---|
| `test_checksums.py` | CHK-01, 02, 07–13, SND-02, SND-15 |
| `test_sequence_editor.py` | EDT-01–04, 07, 13, 15–20, SND-23, SND-24 |
| `test_sequence_dialogs.py` | EDT-21–24, SND-01, 03, 04, 06, 07, RCV-01, 02, 22, 23, 28 |
| `test_codec_and_receive.py` | SND-23–27, RCV-04, 14, 25, 27, DSP-02 |
| `test_scripts.py` | SCR-03, 20–24, 27, 29, 30, 32, 33, 39, 41, 42, 44, 45, 48–67, 70, 72–77, 79, SND-25, SND-26, RCV-26 |
| `test_logging.py` | LOG-01, 03, 05, 06, 07, 09 |
| `test_project_file.py` | PRJ-01, 02, 03, 08, 14 |
| `test_assistant.py` | BOT-01, 31, 41, 70, 72–76, 80, 81, 83–85 (fake Gemini client) |

## Not covered here

These still need a manual run or hardware: INS, UI, SET, COM, KBD, MON and FLW,
real timing (NFR), and the BOT tests that need a live Gemini key.
