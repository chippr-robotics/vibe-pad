"""VibePad CLI - command-line interface for managing the gamepad mapper."""

import argparse
import json
import os
import signal
import sys
import logging
import time
from pathlib import Path

from .detector import detect_gamepads
from .mapper import (
    MappingProfile, create_default_profile, create_vscode_profile,
    create_terminal_profile, CONFIG_DIR,
)
from .daemon import VibePadDaemon


def cmd_detect(args):
    """Detect connected gamepads."""
    gamepads = detect_gamepads()
    if not gamepads:
        print("No gamepads detected.")
        print("\nTroubleshooting:")
        print("  - Ensure your gamepad is connected via USB")
        print("  - Check permissions: ls -la /dev/input/event*")
        print("  - Try: sudo vibepad detect")
        return

    print(f"Found {len(gamepads)} gamepad(s):\n")
    for gp in gamepads:
        print(f"  {gp.name}")
        print(f"    Device: {gp.event_path}")
        print(f"    ID:     {gp.device_id}")
        print(f"    Buttons ({len(gp.buttons)}): {', '.join(gp.button_names.values())}")
        print(f"    Axes ({len(gp.axes)}):    {', '.join(gp.axis_names.values())}")
        print(f"    All Inputs: {', '.join(gp.all_input_names())}")
        print()


def cmd_start(args):
    """Start the VibePad daemon."""
    # Check if already running
    pid = VibePadDaemon.is_running()
    if pid:
        print(f"VibePad is already running (PID {pid}).")
        print("Use 'vibepad stop' first, or 'vibepad restart'.")
        return

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
    )

    daemon = VibePadDaemon(
        profile_name=args.profile,
        prefer_uinput=not args.xdotool,
        hold_modifiers=not args.no_hold,
    )

    if args.web:
        from .web import set_daemon, run_web
        import threading
        set_daemon(daemon)
        web_thread = threading.Thread(
            target=run_web,
            kwargs={"host": args.web_host, "port": args.web_port},
            daemon=True,
        )
        web_thread.start()
        print(f"Web UI: http://{args.web_host}:{args.web_port}")

    print(f"Starting VibePad (profile: {args.profile})...")
    daemon.run_forever()


def cmd_stop(args):
    """Stop the running VibePad daemon."""
    pid = VibePadDaemon.is_running()
    if not pid:
        print("VibePad is not running.")
        return

    try:
        os.kill(pid, signal.SIGTERM)
        print(f"Sent stop signal to VibePad (PID {pid}).")
        # Wait briefly for clean shutdown
        for _ in range(10):
            try:
                os.kill(pid, 0)
                time.sleep(0.2)
            except ProcessLookupError:
                print("VibePad stopped.")
                return
        print("VibePad may still be shutting down.")
    except ProcessLookupError:
        print("VibePad process not found (stale PID file).")
        pid_file = CONFIG_DIR / "vibepad.pid"
        pid_file.unlink(missing_ok=True)
    except PermissionError:
        print(f"Permission denied. Try: sudo vibepad stop")


def cmd_restart(args):
    """Restart the daemon."""
    cmd_stop(args)
    time.sleep(0.5)
    cmd_start(args)


def cmd_status(args):
    """Show daemon status."""
    pid = VibePadDaemon.is_running()
    if pid:
        print(f"VibePad is running (PID {pid})")
    else:
        print("VibePad is not running")

    # Show state
    state_file = CONFIG_DIR / "state.json"
    if state_file.exists():
        with open(state_file) as f:
            state = json.load(f)
        print(f"  Active profile: {state.get('active_profile', 'N/A')}")
        print(f"  Emitter: {'uinput' if state.get('prefer_uinput') else 'xdotool'}")

    # Show gamepads
    gamepads = detect_gamepads()
    print(f"  Gamepads connected: {len(gamepads)}")
    for gp in gamepads:
        print(f"    - {gp.name} ({gp.event_path})")


def cmd_profiles(args):
    """List or manage profiles."""
    if args.action == "list":
        profiles = MappingProfile.list_profiles()
        if not profiles:
            print("No profiles found. Run: vibepad profiles init")
            return
        for name in sorted(profiles):
            p = MappingProfile.load(name)
            print(f"  {name:20s}  {p.description}")

    elif args.action == "init":
        for creator in [create_default_profile, create_vscode_profile, create_terminal_profile]:
            p = creator()
            p.save()
            print(f"  Created: {p.name}")
        print("Built-in profiles initialized.")

    elif args.action == "show":
        if not args.name:
            print("Usage: vibepad profiles show <name>")
            return
        p = MappingProfile.load(args.name)
        print(f"Profile: {p.name}")
        print(f"Description: {p.description}")
        print(f"\nMappings:")
        for inp, combo in sorted(p.mappings.items()):
            print(f"  {inp:20s} -> {combo.to_str()}")

    elif args.action == "export":
        if not args.name:
            print("Usage: vibepad profiles export <name>")
            return
        p = MappingProfile.load(args.name)
        print(json.dumps(p.to_dict(), indent=2))

    elif args.action == "import":
        if not args.file:
            print("Usage: vibepad profiles import --file <path>")
            return
        with open(args.file) as f:
            data = json.load(f)
        p = MappingProfile.from_dict(data)
        p.save()
        print(f"Imported profile: {p.name}")


def cmd_map(args):
    """Quick mapping: set a single button mapping."""
    profile = MappingProfile.load(args.profile)
    profile.set_mapping(args.input, args.keys)
    profile.save()
    print(f"Mapped {args.input} -> {args.keys} in profile '{args.profile}'")


def cmd_web(args):
    """Start only the web UI (without daemon)."""
    logging.basicConfig(level=logging.INFO)
    from .web import run_web
    print(f"Starting VibePad Web UI at http://{args.host}:{args.port}")
    run_web(host=args.host, port=args.port, debug=args.debug)


def cmd_monitor(args):
    """Live monitor gamepad input in the terminal."""
    gamepads = detect_gamepads()
    if not gamepads:
        print("No gamepads detected.")
        return

    from .detector import GamepadReader

    gp = gamepads[0]
    if args.device:
        matches = [g for g in gamepads if g.event_path == args.device]
        if matches:
            gp = matches[0]

    print(f"Monitoring: {gp.name} ({gp.event_path})")
    print("Press Ctrl+C to stop.\n")

    def on_event(event):
        state = "PRESS" if event.value else "RELEASE"
        print(f"  [{state:7s}] {event.input_name}")

    reader = GamepadReader(gp.event_path)
    reader.on_event(on_event)
    reader.start()

    try:
        while True:
            time.sleep(0.1)
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        reader.stop()


def cmd_setup_udev(args):
    """Generate udev rules for non-root access."""
    rule = 'KERNEL=="uinput", GROUP="input", MODE="0660", OPTIONS+="static_node=uinput"'
    rule_path = "/etc/udev/rules.d/99-vibepad.rules"

    print("To allow VibePad to run without sudo, create a udev rule:\n")
    print(f"  echo '{rule}' | sudo tee {rule_path}")
    print(f"  sudo udevadm control --reload-rules && sudo udevadm trigger")
    print(f"  sudo usermod -aG input $USER")
    print(f"\nThen log out and back in for group changes to take effect.")


def cmd_vscode(args):
    """Generate VS Code keybindings.json additions for gamepad-triggered shortcuts."""
    from .vscode import generate_vscode_keybindings, install_vscode_keybindings
    if args.action == "show":
        bindings = generate_vscode_keybindings(args.profile or "vscode")
        print(json.dumps(bindings, indent=2))
    elif args.action == "install":
        install_vscode_keybindings(args.profile or "vscode")


def main():
    parser = argparse.ArgumentParser(
        prog="vibepad",
        description="VibePad - USB Gamepad to Keyboard Mapper for Ubuntu",
    )
    parser.add_argument("--version", action="version", version="VibePad 1.0.0")
    sub = parser.add_subparsers(dest="command", help="Available commands")

    # detect
    sub.add_parser("detect", help="Detect connected gamepads")

    # start
    p_start = sub.add_parser("start", help="Start the VibePad daemon")
    p_start.add_argument("-p", "--profile", default="default", help="Mapping profile to use")
    p_start.add_argument("--web", action="store_true", help="Enable web UI")
    p_start.add_argument("--web-host", default="127.0.0.1", help="Web UI host")
    p_start.add_argument("--web-port", type=int, default=8484, help="Web UI port")
    p_start.add_argument("--xdotool", action="store_true", help="Use xdotool instead of uinput")
    p_start.add_argument("--no-hold", action="store_true", help="Disable modifier hold behavior")
    p_start.add_argument("-v", "--verbose", action="store_true", help="Verbose logging")

    # stop
    sub.add_parser("stop", help="Stop the VibePad daemon")

    # restart
    p_restart = sub.add_parser("restart", help="Restart the daemon")
    p_restart.add_argument("-p", "--profile", default="default")
    p_restart.add_argument("--web", action="store_true")
    p_restart.add_argument("--web-host", default="127.0.0.1")
    p_restart.add_argument("--web-port", type=int, default=8484)
    p_restart.add_argument("--xdotool", action="store_true")
    p_restart.add_argument("--no-hold", action="store_true")
    p_restart.add_argument("-v", "--verbose", action="store_true")

    # status
    sub.add_parser("status", help="Show daemon status")

    # profiles
    p_profiles = sub.add_parser("profiles", help="Manage mapping profiles")
    p_profiles.add_argument("action", choices=["list", "init", "show", "export", "import"])
    p_profiles.add_argument("name", nargs="?", help="Profile name")
    p_profiles.add_argument("--file", help="File path for import")

    # map
    p_map = sub.add_parser("map", help="Set a single button mapping")
    p_map.add_argument("input", help="Gamepad input name (e.g., A, DPad-Up)")
    p_map.add_argument("keys", help="Key combo (e.g., ctrl+c, space)")
    p_map.add_argument("-p", "--profile", default="default")

    # web
    p_web = sub.add_parser("web", help="Start the web UI only")
    p_web.add_argument("--host", default="127.0.0.1")
    p_web.add_argument("--port", type=int, default=8484)
    p_web.add_argument("--debug", action="store_true")

    # monitor
    p_monitor = sub.add_parser("monitor", help="Live monitor raw gamepad input")
    p_monitor.add_argument("-d", "--device", help="Specific event device path")

    # setup-udev
    sub.add_parser("setup-udev", help="Show udev setup instructions")

    # vscode
    p_vscode = sub.add_parser("vscode", help="VS Code integration")
    p_vscode.add_argument("action", choices=["show", "install"])
    p_vscode.add_argument("-p", "--profile", help="Profile to use for keybindings")

    args = parser.parse_args()

    commands = {
        "detect": cmd_detect,
        "start": cmd_start,
        "stop": cmd_stop,
        "restart": cmd_restart,
        "status": cmd_status,
        "profiles": cmd_profiles,
        "map": cmd_map,
        "web": cmd_web,
        "monitor": cmd_monitor,
        "setup-udev": cmd_setup_udev,
        "vscode": cmd_vscode,
    }

    if args.command in commands:
        commands[args.command](args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
