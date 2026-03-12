# VibePad

**USB Gamepad to Keyboard Mapper for Ubuntu**

Map any USB gamepad button or stick direction to keyboard keys and combinations. Works system-wide across terminal, web browsers, and VS Code.

## Features

- **Auto-detection** of USB gamepads via `/dev/input` (evdev)
- **Button + axis mapping** — buttons, d-pad, analog sticks, triggers all mappable
- **Key combinations** — map a single button to `Ctrl+Shift+P` or any combo
- **Modifier hold** — holding LT acts as holding Ctrl (not just a tap)
- **Multiple profiles** — switch between Default, VS Code, Terminal, or custom profiles
- **Web UI** — configure and monitor at `http://127.0.0.1:8484`
- **Live input monitor** — see gamepad events in real-time (CLI and web)
- **VS Code integration** — generate matching keybindings.json entries
- **Hotplug support** — connect/disconnect gamepads while running
- **Dual backend** — uinput (Wayland + X11, needs root/udev) or xdotool fallback (X11)
- **Systemd service** — run as a background service on boot

## Quick Start

```bash
# Install
git clone https://github.com/chippr-robotics/vibe-pad.git
cd vibe-pad
sudo bash scripts/install.sh

# Detect gamepads
vibepad detect

# Start with web UI
vibepad start --web

# Open web UI
xdg-open http://127.0.0.1:8484
```

## Architecture

```
┌──────────────┐     ┌──────────────┐     ┌──────────────────┐
│  USB Gamepad  │────>│   Detector   │────>│   Daemon Loop    │
│  /dev/input   │     │  (evdev)     │     │                  │
└──────────────┘     └──────────────┘     │  GamepadReader   │
                                           │       │          │
                                           │       v          │
                                           │  MappingProfile  │
                                           │       │          │
                                           │       v          │
                                           │  Emitter         │──> Virtual Keyboard
                                           │  (uinput/xdotool)│    (system-wide)
                                           └──────────────────┘
                                                   │
                                           ┌───────v──────────┐
                                           │   Web UI / CLI   │
                                           │  (Flask, SSE)    │
                                           └──────────────────┘
```

## CLI Usage

```bash
vibepad detect                    # List connected gamepads
vibepad start                     # Start daemon with default profile
vibepad start --web               # Start daemon + web UI
vibepad start -p vscode --web     # Use VS Code profile
vibepad stop                      # Stop daemon
vibepad status                    # Show running status
vibepad monitor                   # Raw gamepad input viewer

# Profile management
vibepad profiles list             # List all profiles
vibepad profiles init             # Create built-in profiles
vibepad profiles show default     # Show profile mappings
vibepad profiles export vscode    # Export profile as JSON

# Quick mapping
vibepad map A enter               # Map A button to Enter
vibepad map DPad-Up "ctrl+up"     # Map D-pad Up to Ctrl+Up
vibepad map LT ctrl -p vscode     # Map LT to Ctrl in vscode profile

# VS Code integration
vibepad vscode show               # Show generated keybindings
vibepad vscode install            # Add to VS Code keybindings.json

# Setup
vibepad setup-udev                # Show udev rule instructions
```

## Built-in Profiles

### Default
| Button | Key | Button | Key |
|--------|-----|--------|-----|
| A | Enter | DPad-Up | Up |
| B | Escape | DPad-Down | Down |
| X | Backspace | DPad-Left | Left |
| Y | Space | DPad-Right | Right |
| LB | Ctrl+Shift+Tab | LStick dirs | PgUp/PgDn/Home/End |
| RB | Ctrl+Tab | RStick dirs | Ctrl+Arrow |
| LT (hold) | Ctrl | L3 | Ctrl+Z |
| RT (hold) | Shift | R3 | Ctrl+Y |
| Start | Ctrl+Shift+P | Guide | Super |
| Select | Ctrl+P | | |

### VS Code
Optimized for editor navigation: Y opens Command Palette, Guide toggles sidebar, LStick navigates Explorer/Search, RStick switches editor tabs.

### Terminal
Optimized for shell: B sends Ctrl+C, Y sends Tab (completion), Select opens reverse search (Ctrl+R), Guide sends Ctrl+D (EOF).

## Web UI

Start with `vibepad start --web` and open `http://127.0.0.1:8484`.

Features:
- View connected gamepads and their capabilities
- Create, edit, and switch between profiles
- Edit mappings with dropdown selectors for inputs and key combos
- Live event monitor showing every gamepad event and its mapping in real-time
- Create profiles from built-in templates (Default, VS Code, Terminal)

## How It Works

1. **Detection**: Scans `/dev/input/event*` using evdev ioctls to identify gamepad devices (checks for `BTN_GAMEPAD` capability and analog axes)

2. **Reading**: Opens the event device and reads `input_event` structs in a background thread. Analog sticks and triggers are converted to digital press/release using configurable deadzones

3. **Mapping**: Looks up the input name (e.g., "A", "DPad-Up") in the active profile to get a `KeyCombo`. Modifier-only mappings (Ctrl, Shift) use hold/release; others use tap

4. **Emitting**: Writes key events to `/dev/uinput` to create a virtual keyboard recognized system-wide. Falls back to `xdotool` for X11-only environments

## Requirements

- Ubuntu 22.04+ (or any Linux with evdev + uinput)
- Python 3.10+
- USB gamepad (Xbox, PlayStation, generic HID controllers)
- For uinput: root access or udev rules configured
- For xdotool fallback: X11 display server, xdotool installed

## Permissions

By default, `/dev/uinput` and `/dev/input/event*` require root access. The install script sets up udev rules for non-root access:

```bash
# Manual setup if needed:
sudo modprobe uinput
echo 'KERNEL=="uinput", GROUP="input", MODE="0660"' | sudo tee /etc/udev/rules.d/99-vibepad.rules
sudo udevadm control --reload-rules
sudo usermod -aG input $USER
# Log out and back in
```

## Systemd Service

```bash
# Enable on boot
sudo systemctl enable vibepad

# Start now
sudo systemctl start vibepad

# Check logs
journalctl -u vibepad -f
```

## License

MIT
