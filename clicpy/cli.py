"""Command line: python -m clicpy <command> ..."""

from __future__ import annotations

import argparse
import json
import sys
import time


def _cmd_list(args) -> int:
    from . import winapi as w
    for win in w.list_windows(include_hidden=args.all):
        if not args.filter or args.filter.casefold() in win.title.casefold():
            hidden = "  [hidden]" if args.all and w.is_cloaked(win.hwnd) else ""
            print(f"{win}{hidden}")
    return 0


def _cmd_position(args) -> int:
    """Continuously show the mouse position."""
    from .capture import point_under_cursor
    print("Hover over the field you want (Ctrl+C to stop)...")
    try:
        while True:
            p = point_under_cursor()
            if p:
                line = (f"relative=({p.x}, {p.y})  screen=({p.screen_x}, {p.screen_y})  "
                        f"window={p.window[:45]!r}")
                print("\r" + line.ljust(110), end="", flush=True)
            time.sleep(0.1)
    except KeyboardInterrupt:
        print()
    return 0


def _cmd_capture(args) -> int:
    """Capture fields: hover + Ctrl; Esc to finish."""
    import os
    import winsound
    from .capture import capture_points, save_scenario

    if args.output and os.path.exists(args.output) and not args.force:
        print(f"Error: {args.output} already exists (add --force to overwrite it).",
              file=sys.stderr)
        return 1

    print("Hover over a field, then press Ctrl (alone) to capture it.")
    print("Press Esc to finish.\n")

    def show(n, p):
        winsound.MessageBeep()  # audible confirmation
        print(f"[{n}] {p.window!r} ({p.process})  ->  x={p.x}, y={p.y}")
        print(f"    python -m clicpy write -w \"{p.window}\" -x {p.x} -y {p.y} -v \"...\"")
        print(f"    clicpy.fill_field({p.window!r}, {p.x}, {p.y}, \"...\")\n")

    try:
        points = capture_points(count=args.count, on_capture=show)
    except KeyboardInterrupt:
        points = []
        print("Interrupted.")
    if args.output and points:
        save_scenario(points, args.output)
        print(f"{len(points)} field(s) saved to {args.output}")
        print("Fill in the values (\"value\"), then run: "
              f"python -m clicpy run {args.output}")
    elif not points:
        print("No field captured.")
    return 0


def _cmd_write(args) -> int:
    from .core import fill_field
    value = args.value
    if value == "-":
        value = sys.stdin.read().rstrip("\n")
    if args.wait:
        time.sleep(args.wait)
    fill_field(
        args.window, args.x, args.y, value,
        relative=not args.screen, clear=args.clear,
        enter=args.enter, tab=args.tab,
        delay=args.delay, interval=args.interval, method=args.method,
    )
    return 0


def _cmd_run(args) -> int:
    """Run a JSON scenario (several fields to fill)."""
    from .core import fill_field
    # utf-8-sig: accepts files saved with a BOM (Notepad)
    with open(args.file, encoding="utf-8-sig") as fh:
        scenario = json.load(fh)
    default_window = scenario.get("window")
    defaults = scenario.get("defaults", {})
    for i, step in enumerate(scenario["fields"], 1):
        opts = {**defaults, **step}
        window = opts.pop("window", default_window)
        x, y, value = opts.pop("x"), opts.pop("y"), str(opts.pop("value"))
        name = opts.pop("name", f"field {i}")
        print(f"[{i}] {name} <- {value!r}")
        fill_field(window, x, y, value, **opts)
    return 0


def _cmd_info(args) -> int:
    """Compatibility diagnostics."""
    import platform
    import struct
    from . import __version__
    from . import winapi as w
    print(f"ClicPy        : {__version__}")
    print(f"Windows       : {platform.platform()} ({platform.win32_ver()[1]})")
    print(f"Python        : {platform.python_version()} {struct.calcsize('P') * 8}-bit")
    print(f"Administrator : {'yes' if w.is_current_process_elevated() else 'no'}")
    try:
        dpi = w.user32.GetDpiForSystem()
        print(f"Display scale : {dpi * 100 // 96} % ({dpi} dpi)")
    except AttributeError:
        pass
    print(f"Screen        : {w.user32.GetSystemMetrics(0)} x {w.user32.GetSystemMetrics(1)}")
    return 0


def _cmd_measure(args) -> int:
    """Read the instruments in parallel, compute and send the result."""
    from . import instruments as ins

    config = ins.load_config(args.config)
    if args.count is not None:
        config.count = args.count
    if args.interval is not None:
        config.interval = args.interval
    if args.csv is not None:
        config.csv = args.csv
    send = not args.test
    if send and sys.platform != "win32":
        print("Error: sending to a window requires Windows "
              "(use --test to only measure).", file=sys.stderr)
        return 1

    names = [i.name for i in config.instruments]
    print("Connecting to the instruments...")
    for cfg in config.instruments:
        print(f"  {cfg.name}: {cfg.resource}")
    if config.count != 1:
        print("Ctrl+C to stop.")

    def show(res):
        hour = res.time.strftime("%H:%M:%S")
        vals = "  ".join(f"{n}={res.values[n]:.9g}" for n in names if n in res.values)
        if res.error:
            print(f"{hour}  {vals}  ERROR: {res.error}")
        else:
            state = "sent" if res.sent else "not sent (--test)"
            print(f"{hour}  {vals}  ->  {config.formula} = {res.text}  [{state}]")

    try:
        ins.run(config, send=send, on_result=show)
    except KeyboardInterrupt:
        print("\nStopped.")
    return 0


def _cmd_idn(args) -> int:
    """Test the connection: *IDN? on each address."""
    from . import instruments as ins
    for line in ins.identify(args.resources, backend=args.backend,
                             timeout_ms=args.timeout):
        print(line)
    return 0


def _cmd_keypad(args) -> int:
    from .keypad import main as keypad_main
    return keypad_main(reset=args.reset)


def _cmd_presets(args) -> int:
    from .presets import main as presets_main
    return presets_main(args.file)


def _cmd_gui(args) -> int:
    from .gui import main as gui_main
    return gui_main(args.config)


def _cmd_diag(args) -> int:
    """Diagnose the connection to an instrument."""
    from .diagnostic import diagnose
    for line in diagnose(args.target, backend=args.backend, timeout_ms=args.timeout,
                         read_query=args.query):
        print(line, flush=True)
    return 0


def _cmd_scpi(args) -> int:
    """Send SCPI commands by hand; a query (?) prints the answer."""
    from . import instruments as ins
    rm = ins.open_resource_manager(args.backend)
    try:
        try:
            res = rm.open_resource(args.resource)
        except Exception as exc:
            print(f"Error: cannot connect to {args.resource} ({exc})", file=sys.stderr)
            return 1
        res.timeout = args.timeout
        res.read_termination = res.write_termination = "\n"
        status = 0
        for cmd in args.commands:
            try:
                if "?" in cmd:
                    print(f"{cmd}  ->  {res.query(cmd).strip()}")
                else:
                    res.write(cmd)
                    print(f"{cmd}  (sent)")
            except Exception as exc:
                print(f"{cmd}  ->  ERROR: {exc}", file=sys.stderr)
                status = 1
                try:
                    res.clear()
                except Exception:
                    pass
        res.close()
        return status
    finally:
        rm.close()


def build_parser() -> argparse.ArgumentParser:
    from .constants import CLEAR_MODES, TYPE_METHODS

    p = argparse.ArgumentParser(
        prog="clicpy",
        description="Write into a Windows window by simulating the mouse and keyboard.",
    )
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("list", help="list the open windows")
    s.add_argument("filter", nargs="?", help="only keep titles that contain this text")
    s.add_argument("--all", action="store_true",
                   help="include windows hidden by Windows (suspended apps...)")
    s.set_defaults(func=_cmd_list)

    s = sub.add_parser("info", help="diagnostics (Windows and Python versions, rights, DPI)")
    s.set_defaults(func=_cmd_info)

    s = sub.add_parser("position", help="continuously show the mouse position")
    s.set_defaults(func=_cmd_position)

    s = sub.add_parser("capture",
                       help="capture the coordinates of fields (hover + Ctrl)")
    s.add_argument("-o", "--output", help="create a JSON scenario with the captured fields")
    s.add_argument("-n", "--count", type=int, help="stop after N fields")
    s.add_argument("--force", action="store_true", help="overwrite the output file")
    s.set_defaults(func=_cmd_capture)

    s = sub.add_parser("write", help="click a field, clear it and type a value")
    s.add_argument("-w", "--window", help="window title (or part of it)")
    s.add_argument("-x", type=int, required=True, help="x coordinate of the field")
    s.add_argument("-y", type=int, required=True, help="y coordinate of the field")
    s.add_argument("-v", "--value", required=True, help="text to type ('-' = read stdin)")
    s.add_argument("--screen", action="store_true",
                   help="x/y are screen coordinates (otherwise relative to the window)")
    s.add_argument("--clear", choices=CLEAR_MODES, default="ctrl-a",
                   help="how to clear the field (default: ctrl-a)")
    s.add_argument("--method", choices=TYPE_METHODS, default="unicode",
                   help="typing method: unicode (default), keys (real keys, "
                        "for Java/Citrix/RDP), paste (clipboard)")
    s.add_argument("--enter", action="store_true", help="press Enter after typing")
    s.add_argument("--tab", action="store_true", help="press Tab after typing")
    s.add_argument("--delay", type=float, default=0.1,
                   help="pause between steps, in seconds (default: 0.1)")
    s.add_argument("--interval", type=float, default=0.0,
                   help="pause between characters, in seconds (default: 0)")
    s.add_argument("--wait", type=float, default=0.0,
                   help="wait N seconds before starting")
    s.set_defaults(func=_cmd_write)

    s = sub.add_parser("measure", help="read multimeters (VISA), compute and "
                                       "send the result into a window")
    s.add_argument("config", help="JSON configuration file (see examples/measure.json)")
    s.add_argument("--test", action="store_true",
                   help="measure and compute without sending anything to the window")
    s.add_argument("--count", type=int, help="number of measurements (0 = endless)")
    s.add_argument("--interval", type=float, help="seconds between two measurements")
    s.add_argument("--csv", help="log the measurements to this CSV file")
    s.set_defaults(func=_cmd_measure)

    s = sub.add_parser("keypad", help="virtual numeric keypad (touch screen)")
    s.add_argument("--reset", action="store_true",
                   help="move the keypad back to the bottom right of the screen")
    s.set_defaults(func=_cmd_keypad)

    s = sub.add_parser("presets", help="window with one button per predefined value "
                                       "(from a JSON file)")
    s.add_argument("file", help="presets JSON file (see examples/presets.json)")
    s.set_defaults(func=_cmd_presets)

    s = sub.add_parser("gui", help="graphical interface: continuous measurements and sending")
    s.add_argument("config", nargs="?", help="JSON settings file (optional)")
    s.set_defaults(func=_cmd_gui)

    s = sub.add_parser("diag", help="diagnose the connection to an instrument "
                                    "(ports, socket, VISA, TSP mode...)")
    s.add_argument("target", help="IP address or VISA address, e.g. 192.168.1.10")
    s.add_argument("--backend", default="", help="VISA library (empty = automatic)")
    s.add_argument("--timeout", type=int, default=5000, help="timeout in ms (default 5000)")
    s.add_argument("--query", help="read query to test (default READ? / :READ?)")
    s.set_defaults(func=_cmd_diag)

    s = sub.add_parser("scpi", help="send SCPI commands by hand")
    s.add_argument("resource", help="VISA address, e.g. TCPIP::192.168.1.10::INSTR")
    s.add_argument("commands", nargs="+",
                   help="commands; those with '?' print the answer")
    s.add_argument("--backend", default="", help="VISA library (empty = automatic)")
    s.add_argument("--timeout", type=int, default=5000, help="timeout in ms (default 5000)")
    s.set_defaults(func=_cmd_scpi)

    s = sub.add_parser("idn", help="test the connection to instruments (*IDN?)")
    s.add_argument("resources", nargs="+",
                   help="VISA addresses, e.g. TCPIP::192.168.1.10::INSTR")
    s.add_argument("--backend", default="",
                   help="VISA library: empty = automatic, @py = pyvisa-py")
    s.add_argument("--timeout", type=int, default=5000, help="timeout in ms (default 5000)")
    s.set_defaults(func=_cmd_idn)

    s = sub.add_parser("run", help="run a JSON scenario (several fields)")
    s.add_argument("file", help="scenario JSON file")
    s.set_defaults(func=_cmd_run)
    return p


def _safe_console() -> None:
    # Avoid a crash if a window title contains a character that the console
    # (cp850/cp1252) or a redirection file cannot display.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except AttributeError:
            pass


def main(argv: list[str] | None = None) -> int:
    _safe_console()
    args = build_parser().parse_args(argv)
    if sys.platform != "win32" and args.command not in ("measure", "idn", "gui", "diag", "scpi",
                                                     "keypad", "presets"):
        print("Error: this command only works on Windows.", file=sys.stderr)
        return 1
    try:
        return args.func(args)
    except (LookupError, RuntimeError, ValueError, OSError, ArithmeticError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
