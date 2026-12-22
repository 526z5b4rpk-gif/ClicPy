# ClicPy

A small Python utility that **writes into a Windows window** by simulating the
mouse and keyboard: it clicks a field, clears it, then types a value.

- No dependency for typing: only the standard library (`ctypes` + the Win32 `SendInput` API).
- Reads Keysight 34465A / Keithley DMM6500 multimeters over Ethernet (VISA), in parallel, computes a result and sends it.
- Handles accents and every Unicode character (é, à, ç, €, emojis…), whatever the keyboard layout.
- Coordinates are **relative to the window** by default: the script still works if the window is moved.
- Handles display scaling (125 %, 150 % DPI…), including on multiple screens.
- Three typing methods to suit each application (see below).
- Clearly reports when Windows is going to block typing (application running as administrator).

## Compatibility

| | Supported |
|---|---|
| Windows | 7, 8.1, 10, 11, Server 2016+ |
| Python | 3.8 to 3.13, **32- or 64-bit** |
| Keyboard layouts | All (AZERTY, QWERTY, QWERTZ…) |
| Dependencies | None |

Tested automatically on every change (GitHub Actions) on Windows Server 2022
and 2025, with Python 3.8, 3.12 (32-bit) and 3.13: a real text field is filled
with each method, then its content is checked.

Windows 7 and 8.1 use the same Windows functions with a fallback for display
scaling, but they are not tested automatically. Python 3.8 is the last version
that installs on Windows 7.

To check your setup:

```bat
python -m clicpy info
```

## Installation

```bat
pip install .
```

Or without installing: run `python -m clicpy ...` from the project folder.

## Command line

### 1. Find the window

```bat
python -m clicpy list
python -m clicpy list notepad
```

### 2. Find the field coordinates

```bat
python -m clicpy capture
```

Hover over a field with the mouse, then press **Ctrl** (alone). A beep
confirms the capture, and ClicPy prints the command and the Python code, ready
to copy:

```
[1] 'Untitled - Notepad' (Notepad.exe)  ->  x=200, y=150
    python -m clicpy write -w "Untitled - Notepad" -x 200 -y 150 -v "..."
    clicpy.fill_field('Untitled - Notepad', 200, 150, "...")
```

Capture as many fields as needed, then press **Esc**. Shortcuts such as
Ctrl+C do not trigger a capture.

To generate a scenario with all the captured fields directly (you then only
have to fill in the values):

```bat
python -m clicpy capture -o my_scenario.json
```

The coordinates are relative to the window **under the mouse**: no need to
click it first. `python -m clicpy position` also shows the position
continuously.

### 3. Write into the field

```bat
python -m clicpy write --window "Notepad" -x 200 -y 150 --value "Hello everyone"
```

| Option | Purpose |
|---|---|
| `-w`, `--window` | Window title (or part of it, case-insensitive) |
| `-x`, `-y` | Field position (relative to the window's client area) |
| `-v`, `--value` | Text to type (`-` to read it from standard input) |
| `--screen` | `x`/`y` are absolute screen coordinates |
| `--method` | Typing method: `unicode` (default), `keys`, `paste` |
| `--clear` | Clear method: `ctrl-a` (default), `home-end`, `backspace`, `none` |
| `--enter` / `--tab` | Press Enter / Tab after typing |
| `--delay` | Pause between steps (default: 0.1 s) |
| `--interval` | Pause between characters (for slow applications) |
| `--wait` | Wait N seconds before starting |

### 4. Fill several fields (JSON scenario)

```bat
python -m clicpy run examples\scenario.json
```

```json
{
  "window": "My application",
  "defaults": { "clear": "ctrl-a", "delay": 0.15 },
  "fields": [
    { "name": "Last name",  "x": 120, "y": 80,  "value": "Smith" },
    { "name": "First name", "x": 120, "y": 115, "value": "Zoë", "enter": true }
  ]
}
```

Each field accepts the same options as `fill_field` (`method`, `clear`,
`enter`, `tab`, `delay`, `interval`, `relative`, `window`). The file can be
saved with Notepad, with or without a BOM.

## Measuring with multimeters and sending the result

The `measure` command reads several multimeters **in parallel** over VISA
(SCPI), computes a result (`a / b` by default) and types it into the target
window.

Supported instruments (recognised automatically with `*IDN?`):
- **Keysight** 34465A (and 34460A, 34461A, 34470A, 34410A, 34411A);
- **Keithley** DMM6500 (and DAQ6510, DMM7510, 2000, 2010…), with the **SCPI**
  command set: on the front panel, *Menu > System > Settings > Command Set*,
  not TSP;
- any other SCPI instrument that answers `READ?` (the query can be changed).

### Installation

This part requires `pyvisa`. In your virtual environment:

```bat
pip install -r requirements.txt
```

`pyvisa-py` (installed with it) is enough for Ethernet, with no other
software. If Keysight IO Libraries or NI-VISA is installed, it is used first.

### 1. Test the connection

```bat
python -m clicpy idn TCPIP::192.168.1.10::INSTR TCPIP::192.168.1.11::INSTR
```

```
TCPIP::192.168.1.10::INSTR  ->  Keysight Technologies,34465A,MY12345678,...
TCPIP::192.168.1.11::INSTR  ->  KEITHLEY INSTRUMENTS,MODEL DMM6500,04512345,...
```

The IP address is shown on the instrument's front panel (network / LAN
settings menu). The PC and the instruments must be on the same network. If
`::INSTR` fails, try the direct port `TCPIP::192.168.1.10::5025::SOCKET`.

### On errors (`VI_ERROR_TMO`…): diagnostics

```bat
python -m clicpy diag 192.168.1.10
```

The diagnostics test the instrument's network ports, an `*IDN?` query over a
direct socket (without VISA), then `*IDN?`, `SYST:ERR?` and a reading through
VISA with `::INSTR` and `::5025::SOCKET`. They end with the likely cause and
the address that works. Common causes of `VI_ERROR_TMO` while the instrument's
web page opens fine:

- **Keithley DMM6500 in TSP mode**: it answers `*IDN?` but not the other SCPI
  commands. On the front panel, *Menu > System > Settings > Command Set* =
  **SCPI**, then restart the instrument;
- **VXI-11 port blocked**: use `TCPIP::<ip>::5025::SOCKET`;
- **measurement longer than the timeout**: increase `timeout_ms`;
- **trigger not immediate** (34465A): add `"TRIG:SOUR IMM"` to `setup`.

### Sending SCPI commands by hand

```bat
python -m clicpy scpi TCPIP::192.168.1.10::INSTR "*IDN?" "CONF:VOLT:DC" "READ?"
```

Commands that contain `?` print the instrument's answer.

### 2. Configure (`examples/measure.json`)

```json
{
  "instruments": {
    "a": { "resource": "TCPIP::192.168.1.10::INSTR", "function": "VOLT:DC",
           "range": "AUTO", "nplc": 1 },
    "b": { "resource": "TCPIP::192.168.1.11::INSTR", "function": "CURR:DC" }
  },
  "formula": "a / b",
  "format": { "decimals": 6, "decimal_separator": "," },
  "target": { "window": "My application", "x": 120, "y": 80, "enter": true },
  "interval": 1,
  "count": 1,
  "csv": ""
}
```

| Key | Purpose |
|---|---|
| `instruments` | The instruments. The name (`a`, `b`, or `voltage`, `current`…) is used in the formula |
| `resource` | VISA address of the instrument |
| `function` | Optional: `VOLT:DC`, `VOLT:AC`, `CURR:DC`, `CURR:AC`, `RES`, `FRES`, `FREQ`, `TEMP`… **Without `function`, the instrument keeps its front-panel setting** |
| `range`, `nplc` | Optional: range (`"AUTO"` or a value) and integration time |
| `setup`, `query` | Optional: extra SCPI commands, custom read query |
| `timeout_ms` | Answer timeout (default 5000) |
| `formula` | Calculation with `+ - * /`, parentheses and `abs()`, e.g. `a / b * 1000` |
| `format` | `decimals`, `decimal_separator` (`","` or `"."`), `scientific`, `prefix`, `suffix` |
| `target` | Where to type: same options as `write` (`window`, `x`, `y`, `clear`, `method`, `enter`, `tab`…) |
| `interval`, `count` | Seconds between two measurements; number of measurements (`0` = endless) |
| `csv` | File where each measurement is logged (opens in Excel) |

Get the field coordinates with `python -m clicpy capture`.

### 3. Run

```bat
python -m clicpy measure examples\measure.json --test     :: measure without sending
python -m clicpy measure examples\measure.json            :: measure and send
python -m clicpy measure examples\measure.json --count 0 --interval 2 --csv measures.csv
```

```
13:13:01  a=1.2345  b=0.5  ->  a / b = 2,469000  [sent]
```

Both instruments are queried at the same time, each in its own thread. When
there is no error, the value is typed into the field. A division by zero or an
over-range (OVLD) sends nothing. With a single measurement, the error stops
the program. With repeated measurements, it is reported and the next
measurement runs normally.

With repeated measurements, ClicPy takes over the mouse and keyboard at each
send: do not use the PC meanwhile.

### Graphical interface

![ClicPy GUI: settings collapsed and expanded](docs/gui.png)

A narrow, single-column window to place next to the other software. It stays
on top (can be turned off).

Start it by **double-clicking `gui.bat`**, which uses `.venv` if it exists and
opens no console. You can also type:

```bat
python -m clicpy gui
python -m clicpy gui examples\measure.json      :: with initial settings
```

1. **⚙** shows the settings: VISA addresses of both instruments, function
   ("Front panel" keeps the instrument's setting), formula, decimals, target
   field. **⌖ Capture field (tap it)**: then tap the target field in the other
   software (works with a touch screen only; with a mouse, click it, or hover
   over it and press **Ctrl**).
2. **▶ Start**: A, B and the result update continuously. The detected model is
   shown above each measurement.
3. **Click a value** to send it to the field. It is sent without a unit, with
   the chosen separator.
4. **⚙** collapses the settings: only the three values remain.

An instrument in error (disconnected, OVLD) is reported in red under its
value, which is greyed out. The other instrument keeps being displayed. The
settings are saved on close (`%APPDATA%\ClicPy\interface.json`), and the GUI
then opens collapsed. **Open… / Save…** use the same format as
`measure.json`.

### With a single instrument

- **GUI**: leave the other instrument's address empty, or keep it. A missing
  instrument (off, unplugged) is marked "not connected", the other is measured
  and sent normally, and the missing one is retried every 5 seconds in the
  background. It comes back as soon as it answers. The computed result stays
  empty as long as the formula is missing a value.
- **`measure` command**: declare only one instrument and adapt the formula
  (for example `"formula": "a"` or `"a * 1000"`). On the command line, an
  instrument that is declared but missing stops the measurement, so that an
  incomplete result is never sent.

### Trying without an instrument

`examples/measure_simulated.json` simulates a 34465A and a DMM6500 (requires
`pip install pyvisa-sim`). Run it from the project folder:

```bat
python -m clicpy measure examples\measure_simulated.json --test
python -m clicpy gui examples\measure_simulated.json
```

### From Python

```python
from clicpy import instruments as ins

config = ins.load_config("examples/measure.json")
with ins.Bench(config.instruments) as bench:
    v = bench.read()                 # {"a": 1.2345, "b": 0.5}
print(v["a"] / v["b"])
```

## Virtual numeric keypad (touch screen)

![ClicPy keypad: small, medium and large sizes](docs/keypad.png)

A tiny numeric keypad, to type a value with a finger into any application.
Start it by **double-clicking `keypad.bat`**, or with
`python -m clicpy keypad`.

1. Tap the field in the application.
2. Tap the digits: they are typed straight into that field.

| Key | Action |
|---|---|
| `0`–`9`, `,`, `−` | Digits, decimal separator, minus sign |
| `⌫` | Deletes one character (hold to keep deleting) |
| `C` | Clears the whole field |
| `⏎` | Enter (confirms the input) |
| `+0,001` `+0,01` `+0,1` | Add a step to the number in the field |
| `−0,001` `−0,01` `−0,1` | Subtract a step from the number in the field |
| `⟳` | Read the field again and adapt the steps to its decimals |

### Increment buttons

The two rows under the keypad change the number already in the field. The
three steps follow the number of decimals of that number:

| Number in the field | Steps |
|---|---|
| `1,234` | `0,001`, `0,01`, `0,1` |
| `12,5` | `0,1`, `1`, `10` |
| `1234` | `1`, `10`, `100` |

Each + or − press reads the field (Ctrl+A, Ctrl+C), computes the new value
exactly (no rounding error: `1,234 + 0,01 = 1,244`) and types it in place.
The result keeps the decimals and the separator of the field, and any text
around the number (`1,234 V` becomes `1,244 V`). An empty field counts as 0.
The step labels update after each press; tap **⟳** to update them before the
first press, for example after selecting another field. The clipboard
content is put back afterwards.

The increment rows can be hidden from the menu ("Increment buttons").

The keypad never takes the focus, like the Windows on-screen keyboard: the
application keeps its field active while you type. It stays on top and does
not appear in the taskbar.

A **long press** (or right-click) on a key opens the settings menu:
- decimal separator (comma or dot);
- key size: small (162 × 214 px), medium (210 × 278 px) or large (274 × 364 px),
  or 162, 210 and 274 px square without the increment buttons;
- increment buttons (+ / −): show or hide the two rows;
- typing method: "Keyboard keys" for applications that ignore Unicode input;
- always on top;
- quit.

The settings and the window position are saved
(`%APPDATA%\ClicPy\keypad.json`). If the saved position is no longer visible,
for example after a remote-control session or with a screen unplugged, the
keypad comes back to the bottom right of the screen. Running `keypad.bat`
again brings back the keypad that is already open instead of opening a second
one.

If something goes wrong:
- `keypad.bat reset` moves the keypad back to the bottom right;
- `keypad.bat debug` starts it with a console, to read the errors.

Startup errors are also shown in a window and logged to
`%APPDATA%\ClicPy\keypad.log`.

## Preset buttons

![ClicPy presets: three series chosen from the drop-down list](docs/presets.png)

A tiny window built from a JSON file, with one button per predefined value.
Clicking a button types its value into the target field (click, clear, type),
exactly like `write`.

```json
{
  "title": "Presets",
  "buttons": ["1,234", "2,456", "89,456"],
  "target": { "window": "", "clear": "ctrl-a", "method": "unicode", "enter": true }
}
```

Start it by **double-clicking `presets.bat`**. It opens `presets.json` in the
project folder; the first time, this file is created from
`examples\presets_series.json` (three series in a drop-down list). Edit
`presets.json` to put your own values: it is yours, git ignores it, so
updating ClicPy never overwrites it. To use another file:

```bat
presets.bat my_values.json
python -m clicpy presets my_values.json
```

1. Tap **⌖ Field**, then tap the target field in the other application. With
   a mouse, click it, or hover over it and press **Ctrl**. Tapping the presets
   window cancels (so does Esc, or waiting 30 s). The field (window, x, y) is
   saved into the JSON file, so this is needed only once.

   The tap also reaches the application: tap an input field, not a button.
2. Click a button: its value is typed into the field.

Values are typed exactly as written: `"1,234"` stays `1,234`. The line under
the buttons shows the target field and the last value sent.

### Several series

Replace `"buttons"` with `"series"` to list several sets of values. A
drop-down list at the top of the window then chooses the series whose buttons
are shown (see `examples/presets_series.json`):

```json
{
  "title": "Presets",
  "series": {
    "Series A": ["1,234", "2,456", "89,456"],
    "Series B": ["0,500", "1,000", "1,500", "2,000"],
    "Series C": [
      { "label": "Low", "value": "10,25" },
      { "label": "High", "value": "99,75", "enter": false }
    ]
  },
  "target": { "window": "", "clear": "ctrl-a", "method": "unicode", "enter": true }
}
```

```bat
presets.bat examples\presets_series.json
```

All series share the same target field. The window opens on the series used
last time (saved as `"selected"` in the file), or on the first one.

| Key | Purpose |
|---|---|
| `buttons` | The values: `"1,234"`, or `{"label": "Low", "value": "1,234"}` to show another text. A button can override `enter`, `tab`, `clear`, `method`, `delay`, `interval` |
| `series` | Instead of `buttons`: `{"series name": [values...], ...}`, chosen with the drop-down list |
| `selected` | Series shown at startup (saved automatically) |
| `target` | Where to type: same options as `write` (`window`, `x`, `y`, `clear`, `method`, `enter`, `tab`…). `window`, `x`, `y` are filled in by **⌖ Field** |
| `title` | Window title (default `Presets`) |
| `columns` | Number of button columns (default 1) |
| `width`, `font_size` | Button width in characters (default 10) and text size (default 14) |
| `topmost` | Stay on top (default `true`) |

The window position is saved into the file on close. You can create as many
files as you need, one per set of values.

## Using it from Python

```python
import clicpy

# All in one: click -> clear -> type
clicpy.fill_field("Notepad", 200, 150, "Hello everyone", enter=True)

# Or step by step
clicpy.click("My application", 120, 80)
clicpy.clear_field("home-end")
clicpy.write("Zoë")
```

## Typing methods

| Method | How it works | When to use it |
|---|---|---|
| `unicode` | Sends each character as Unicode | Default: most applications, every character, every keyboard |
| `keys` | Simulates the real keys for the keyboard layout (Shift, AltGr…) | Applications that ignore Unicode input: Java, old software, Citrix, remote desktop |
| `paste` | Copies to the clipboard then Ctrl+V | Long texts, or applications that refuse any simulated keystroke |

With `keys`, a character that is not on the keyboard (for example "ê", which
needs a dead key on AZERTY) is sent as Unicode. With `paste`, the text that
was in the clipboard is put back afterwards. An image or a file copied before,
however, is lost.

## Clear methods

| Mode | Simulated keys | When to use it |
|---|---|---|
| `ctrl-a` | Ctrl+A, Delete | Most fields |
| `home-end` | Home, Shift+End, Delete | When Ctrl+A selects something other than the field |
| `backspace` | End, then 50 × Backspace | Fields that ignore selection |
| `none` | — | Append text without clearing |

## Limitations

- If the target application runs **as administrator**, the script must too:
  Windows blocks simulated input from a less privileged process, without any
  error. ClicPy detects it and stops with a clear message. To disable this
  check: `set CLICPY_SKIP_ADMIN_CHECK=1`.
- The session must be open and the screen unlocked: simulated input does not
  work on a locked screen or a minimised RDP session.
- Do not touch the mouse or keyboard while it runs.
- Logon screens, UAC and full-screen games (DirectInput) are not supported.

## Tests

Run them on Windows, in an open desktop session:

```bat
pip install pyvisa pyvisa-py pyvisa-sim
python -m unittest discover -s tests -v
```

The multimeters are simulated (`tests/sim_instruments.yaml`), so no instrument
is needed.
