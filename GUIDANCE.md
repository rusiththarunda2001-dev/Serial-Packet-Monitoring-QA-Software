# EC Docklight Project Guide

## 1. Overview

EC Docklight is a Windows desktop serial communication and protocol testing application.

The application can:

- open and close COM ports
- send predefined byte sequences
- receive and match serial data
- validate checksums and CRC values
- run automatic receive actions
- execute scripts
- save projects as Excel workbooks
- monitor communication between two serial devices
- use a Gemini assistant for scripts and protocol suggestions

## 2. User workflow

1. Open the application:

   ```powershell
   python main.py
   ```

2. Open Project Settings.
3. Select Send/Receive or Monitoring mode.
4. Select the COM port.
5. Configure:
   - baud rate
   - data bits
   - parity
   - stop bits
   - flow control
6. Add send sequences.
7. Add receive sequences.
8. Configure receive actions and checksums.
9. Start communication.
10. Send sequences manually or run a script.
11. Review the Communication panel.
12. Save the project as an `.xlsx` file.

## 3. Development requirements

### Required software

- Python 3.10 or newer
- Windows
- Tkinter
- Visual C++ Redistributable if required by serial drivers

### Python dependencies

- `pyserial`
- `pywin32`
- `openpyxl`
- `tksheet`
- `google-genai`

Install dependencies:

```powershell
python -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### Run during development

```powershell
python main.py
```

### Run tests

```powershell
python -m pytest
```

## 4. Application architecture

The application has the following main folders:

```text
main.py       - Application entry point and Tcl/Tk startup
ui/           - Tkinter windows, dialogs and communication panels
route/        - Application actions and navigation between UI features
core/         - Serial I/O, scripts, checksums, matching and project logic
```

### Folder responsibilities

- `main.py` configures the Python/Tkinter environment and creates `HomePage`.
- `ui/` contains the visible application interface and sequence editors.
- `route/` connects toolbar and menu actions to the main application.
- `core/` contains protocol, serial communication, script and persistence logic.

Supporting assets are stored with the relevant UI package, and Excel project files are used for saved project data.

### Architecture diagram

```mermaid
flowchart TD
    START[main.py] --> HOME[ui/home_page.py<br/>Main application controller]

    subgraph UI[ui - User interface]
        HOME
        EDITORS[Sequence editors and project settings]
        COMM[Communication display and log]
        SCRIPT[Script editor and assistant panel]
    end

    subgraph ROUTE[route - Actions]
        ACTIONS[Routes<br/>Toolbar, menus and dialogs]
    end

    subgraph CORE[core - Application logic]
        SERVICE[CommService<br/>Serial ports and I/O threads]
        SEQUENCE[Sequence codec and wildcard handling]
        CHECKSUM[Checksum and CRC validation]
        MATCHER[Receive matcher and actions]
        ENGINE[Script engine]
        PROJECT[Excel project save/load]
    end

    OS[(Windows COM ports)]

    START --> ACTIONS
    ACTIONS --> HOME
    HOME --> EDITORS
    HOME --> COMM
    HOME --> SCRIPT

    EDITORS --> SEQUENCE
    SCRIPT --> ENGINE
    ENGINE --> SERVICE
    HOME --> SERVICE

    SEQUENCE --> CHECKSUM
    CHECKSUM --> SERVICE

    SERVICE -->|TX queue and writer thread| OS
    OS -->|Receive reader thread| SERVICE

    SERVICE -->|RX event| MATCHER
    MATCHER --> CHECKSUM
    MATCHER -->|Automatic answer, comment or stop| HOME
    MATCHER --> COMM

    PROJECT -->|Load/save| HOME
```

The diagram shows the main structural boundaries. Serial traffic flows from the UI or script engine into `CommService`, while incoming bytes return through receive matching and actions before being displayed in the communication panel.

## 5. Serial packet monitoring and send/receive flow

The serial communication path is implemented as a pipeline between the Tkinter interface and the `CommService` background threads.

```text
Project Settings
  -> CommService
  -> serial.Serial port
  -> receive reader thread
  -> RX framing
  -> receive matcher
  -> checksum validation
  -> receive action
  -> communication display

Sequence Editor / Script Engine / Keyboard Console
  -> wildcard and checksum processing
  -> TX queue
  -> serial writer thread
  -> serial.Serial port
  -> TX event
  -> communication display
```

### Starting communication

1. `ProjectSetting` collects the communication mode and port settings.
2. `HomePage.apply_project_settings()` updates project state and restarts communication if it was already open.
3. `Routes.start_communication()` asks `CommService.connect()` to open the configured port.
4. In Send/Receive mode, `CommService` opens one serial port and starts a reader thread and a writer thread.
5. In Monitoring mode, `CommService` opens two serial ports and starts one receive-only reader thread for each channel.

The communication mode and serial settings are passed as a dictionary containing the COM port, baud rate, data bits, parity, stop bits and flow-control settings.

### Sending packets

A transmission can be started by:

- clicking a send-sequence button
- selecting an automatic receive action
- typing in the keyboard console
- calling `SendSequence()` in a script
- sending a configured periodic sequence

For a send sequence, the application performs this process:

1. `HomePage` retrieves the selected sequence by row index.
2. Any `?` wildcard bytes are filled with user-entered or script-provided parameter values.
3. The byte string is converted into raw bytes by `core/sequence_codec.py`.
4. The configured checksum or CRC is calculated and appended by `core/checksum.py`.
5. `CommService.send_bytes()` places the packet and sequence name in the transmit queue.
6. The writer thread calls `serial.Serial.write()` and waits if hardware or software flow control holds the device off.
7. A `TxEvent` is sent back to the Tkinter thread.
8. `HomePage` adds the transmitted packet to the Communication panel in the selected display mode.

A transmit entry is not removed from the queue until the serial write is completed or cancelled.

### Receiving packets

In Send/Receive mode, one reader thread reads bytes from the open COM port.

The receive process is:

1. `serial.Serial.read()` reads available bytes.
2. Bytes are added to a per-channel receive buffer.
3. The reader waits for an idle period of approximately 120 ms.
4. Buffered bytes are flushed as one receive frame.
5. `CommService` creates an `RxEvent` containing the raw bytes and channel number.
6. The event is passed to `HomePage` through the Tkinter event queue.
7. `ReceiveMatcher` compares the frame against every active receive sequence.
8. A receive wildcard (`?`) matches any one byte.
9. If a checksum is configured, the receive frame is checked against the selected rule.
10. Valid matches are formatted and inserted into the Communication panel.
11. The receive action is executed if the sequence action is Answer, Comment, Trigger or Stop.

Receive frames are separated by idle time rather than by a fixed packet size. This is useful for protocols with CR/LF endings or variable framing, but callers should not assume that every `RxEvent` is a complete application-level packet.

### Automatic receive actions

When a receive sequence is matched:

- **Answer** sends the configured send sequence back without any wildcard bytes
- **Comment** inserts text and optional timestamp into the communication window
- **Trigger** marks the sequence as a snapshot trigger
- **Stop** closes communication after displaying the match

Automatic answers are disabled in Monitoring mode because that mode is receive-only.

### Monitoring packets

Monitoring mode opens two COM ports:

- channel 1 reads traffic sent by the first device
- channel 2 reads traffic sent by the second device

For each monitored channel:

1. The port is opened without transmit capability.
2. A separate reader thread collects incoming bytes.
3. Bytes are framed independently for each channel.
4. `RxEvent.channel` identifies whether the bytes came from channel 1 or channel 2.
5. `HomePage` displays a channel label and runs receive matching against the packet.
6. Receive counters and receive actions are updated using the same receive rules.

Monitoring mode never opens a transmit queue and rejects send operations.

### Thread and UI behavior

- The serial reader and writer run on background threads.
- The script engine runs on a separate background thread.
- Serial events are posted back to `HomePage` on the Tkinter thread.
- Communication widgets are updated only through Tkinter-safe methods.
- Scripts use `_run_on_ui()` when they must wait for a UI or communication operation to complete.
- The TX queue is limited to 256 pending sends.

This threading model keeps the user interface responsive while serial writes are waiting for CTS, XON/XOFF, or a device that is holding off communication.

## 6. Key modules

- `main.py`: application startup
- `ui/home_page.py`: central application state and UI controller
- `route/routes.py`: toolbar and menu actions
- `core/comm_service.py`: serial ports, reader/writer threads and flow control
- `core/sequence_codec.py`: sequence encoding and wildcard handling
- `core/receive_matcher.py`: incoming byte pattern matching
- `core/checksum.py`: checksum and CRC calculation
- `core/script_engine.py`: script parsing and command execution
- `core/project_file.py`: Excel project save/load operations
- `ui/sequence_text_editor.py`: byte-safe sequence editor
- `core/bot_client.py`: Gemini API communication

## 7. Communication modes

### Send/Receive

- uses one COM port
- can send and receive
- supports flow control
- supports automatic answers
- supports keyboard console input
- supports scripts

### Monitoring

- uses two COM ports
- receive-only mode
- no transmitting
- no keyboard console
- no automatic answers
- channel 1 and channel 2 are shown separately

## 8. Sequence format

Sequences use space-separated byte values:

```text
50 49 4E 47
01 03 00 00 00 02
```

A `?` marks a wildcard:

```text
? 03 00 00 00 02
```

In a send sequence, wildcard values are entered before transmission.
In a receive sequence, wildcard values match any byte.

Common placeholders include:

- `<ACK>`
- `<LF>`
- `<CR>`
- `<ESC>`
- `<SP>`

## 9. Script commands

```text
StartCommunication()
StopCommunication()
Pause(milliseconds)
Comment("message")
SendSequence("name", frequency_ms, count)
SendSequence("name", frequency_ms, count, "parameter")
WaitForSequence("name", count, timeout_ms)
GetReceiveCounter("name")
ResetReceiveCounter()
Createlog("file.txt", "HEX")
StartLogging("file.txt", "ASCII")
StopLogging()
ClearScreen()
SetRTS("ON")
SetDTR("OFF")
ShowMessage("message")
```

Scripts contain one command per line. Unknown commands, incorrect parameters and missing sequence names are reported by the script engine.

Example:

```python
StartCommunication()
SendSequence("Ping", 500, 3)
WaitForSequence("Pong", 1, 2000)
Comment("Ping test complete")
StopCommunication()
```

## 10. Project file format

Projects are saved as Excel workbooks:

- `Sheet01_Settings`
- `Sheet02_Send_Sequences`
- `Sheet03_Receive_Sequences`
- `Sheet04_Script`

The application restores settings, display mode, send sequences, receive sequences and script text when the workbook is loaded.

## 11. Threading model

Serial reads and writes run in background threads.

The script engine runs in a separate background thread.

Tkinter widgets are accessed only through `HomePage` methods scheduled onto the Tk main thread.

This prevents blocked serial operations from freezing the desktop interface.

## 12. Build considerations

Before distributing the application:

1. Test from a clean virtual environment.
2. Run the complete pytest suite.
3. Test all available COM ports.
4. Test serial error conditions.
5. Test Send/Receive mode.
6. Test Monitoring mode.
7. Test checksums and wildcards.
8. Test project save/load.
9. Test scripts and logging.
10. Test with the intended Windows Python installation.

## 13. Troubleshooting

### COM port unavailable

- Confirm the cable is connected.
- Close applications using the port.
- Select the correct COM port.
- Match baud rate and frame settings.

### No data received

- Verify transmit data.
- Verify cable or RS485 wiring.
- Verify baud rate and parity.
- Activate the receive sequence.
- Remove or correct checksum settings.

### Script failure

- Start communication explicitly.
- Check exact sequence names.
- Activate receive sequences.
- Verify command argument types.
- Review the communication log.

### Checksum failure

- Confirm payload bytes.
- Confirm the checksum algorithm.
- Confirm byte order.
- Confirm whether checksum bytes are included.
- Compare the checksum preview.
