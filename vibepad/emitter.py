"""Virtual keyboard emitter using /dev/uinput to inject keystrokes system-wide."""

import os
import struct
import fcntl
import time
from typing import Optional

# uinput constants
UINPUT_PATH = "/dev/uinput"
UI_DEV_CREATE = 0x5501
UI_DEV_DESTROY = 0x5502
UI_SET_EVBIT = 0x40045564
UI_SET_KEYBIT = 0x40045565

# Event types
EV_SYN = 0x00
EV_KEY = 0x01

# Sync event
SYN_REPORT = 0x00

# uinput_user_dev struct format
# name[80], id{bustype, vendor, product, version}, ff_effects_max, absmax[64], absmin[64], absfuzz[64], absflat[64]
UINPUT_USER_DEV_FORMAT = "80sHHHHi" + "i" * 64 * 4

INPUT_EVENT_FORMAT = "llHHi"
INPUT_EVENT_SIZE = struct.calcsize(INPUT_EVENT_FORMAT)


class UInputEmitter:
    """Emits virtual keyboard events via /dev/uinput.

    This creates a virtual keyboard device that is recognized system-wide,
    working across terminals, web browsers, VS Code, and any other application.
    """

    def __init__(self):
        self._fd: Optional[int] = None
        self._created = False

    def setup(self, key_codes: Optional[list[int]] = None):
        """Create the virtual keyboard device.

        Args:
            key_codes: List of Linux key codes to register. If None, registers all common keys.
        """
        try:
            self._fd = os.open(UINPUT_PATH, os.O_WRONLY | os.O_NONBLOCK)
        except FileNotFoundError:
            raise RuntimeError(
                "/dev/uinput not found. Load the uinput kernel module:\n"
                "  sudo modprobe uinput\n"
                "And ensure you have permission to access it:\n"
                "  sudo chmod 666 /dev/uinput\n"
                "  # or add a udev rule (see setup instructions)"
            )
        except PermissionError:
            raise RuntimeError(
                "Permission denied for /dev/uinput. Run with sudo or configure udev:\n"
                "  sudo chmod 666 /dev/uinput\n"
                "  # For persistent access, run: vibepad --setup-udev"
            )

        # Enable EV_KEY
        fcntl.ioctl(self._fd, UI_SET_EVBIT, EV_KEY)

        # Register key codes
        if key_codes is None:
            # Register all common keys (1-248)
            key_codes = list(range(1, 249))

        for code in key_codes:
            fcntl.ioctl(self._fd, UI_SET_KEYBIT, code)

        # Create uinput_user_dev struct
        name = b"VibePad Virtual Keyboard"
        name_padded = name + b'\x00' * (80 - len(name))

        # BUS_USB=3, use fake vendor/product IDs
        dev_struct = struct.pack(
            UINPUT_USER_DEV_FORMAT,
            name_padded,
            3,       # BUS_USB
            0x1234,  # vendor
            0x5678,  # product
            1,       # version
            0,       # ff_effects_max
            *([0] * 64 * 4)  # abs arrays (unused)
        )

        os.write(self._fd, dev_struct)
        fcntl.ioctl(self._fd, UI_DEV_CREATE)
        self._created = True
        time.sleep(0.3)  # Wait for device to register

    def emit_key(self, keycode: int, value: int):
        """Emit a single key event.

        Args:
            keycode: Linux keycode
            value: 1=press, 0=release, 2=repeat
        """
        if not self._created:
            raise RuntimeError("UInput device not created. Call setup() first.")

        self._write_event(EV_KEY, keycode, value)
        self._write_event(EV_SYN, SYN_REPORT, 0)

    def press_key(self, keycode: int):
        """Press and release a single key."""
        self.emit_key(keycode, 1)
        time.sleep(0.01)
        self.emit_key(keycode, 0)

    def press_combo(self, keycodes: list[int]):
        """Press a key combination (e.g., Ctrl+C).

        Presses modifier keys first, then the final key, then releases all in reverse.
        """
        if not keycodes:
            return

        # Press all keys in order
        for code in keycodes:
            self.emit_key(code, 1)
            time.sleep(0.005)

        time.sleep(0.01)

        # Release in reverse order
        for code in reversed(keycodes):
            self.emit_key(code, 0)
            time.sleep(0.005)

    def hold_key(self, keycode: int):
        """Press and hold a key (for modifier hold behavior)."""
        self.emit_key(keycode, 1)

    def release_key(self, keycode: int):
        """Release a held key."""
        self.emit_key(keycode, 0)

    def _write_event(self, ev_type: int, code: int, value: int):
        now = time.time()
        sec = int(now)
        usec = int((now - sec) * 1_000_000)
        event = struct.pack(INPUT_EVENT_FORMAT, sec, usec, ev_type, code, value)
        os.write(self._fd, event)

    def teardown(self):
        """Destroy the virtual keyboard device."""
        if self._fd is not None:
            if self._created:
                try:
                    fcntl.ioctl(self._fd, UI_DEV_DESTROY)
                except OSError:
                    pass
                self._created = False
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None

    def __enter__(self):
        self.setup()
        return self

    def __exit__(self, *args):
        self.teardown()

    def __del__(self):
        self.teardown()


class XdotoolEmitter:
    """Fallback emitter using xdotool (no root required, X11 only)."""

    def __init__(self):
        self._check_xdotool()

    def _check_xdotool(self):
        if os.system("which xdotool > /dev/null 2>&1") != 0:
            raise RuntimeError(
                "xdotool not found. Install it:\n  sudo apt install xdotool"
            )

    def press_combo(self, keycodes: list[int]):
        """Press a key combination using xdotool."""
        from .mapper import KEY_CODES

        # Reverse lookup keycode -> name
        code_to_name = {v: k for k, v in KEY_CODES.items()}

        # Map to xdotool key names
        xdotool_map = {
            "ctrl": "ctrl", "leftctrl": "ctrl", "rightctrl": "ctrl",
            "shift": "shift", "leftshift": "shift", "rightshift": "shift",
            "alt": "alt", "leftalt": "alt", "rightalt": "alt",
            "super": "super", "leftmeta": "super", "meta": "super",
            "enter": "Return", "return": "Return", "space": "space",
            "backspace": "BackSpace", "delete": "Delete", "tab": "Tab",
            "escape": "Escape", "esc": "Escape",
            "up": "Up", "down": "Down", "left": "Left", "right": "Right",
            "home": "Home", "end": "End", "pageup": "Prior", "pagedown": "Next",
            "insert": "Insert",
        }

        xkeys = []
        for code in keycodes:
            name = code_to_name.get(code, "")
            xkey = xdotool_map.get(name, name)
            if xkey:
                xkeys.append(xkey)

        if xkeys:
            combo = "+".join(xkeys)
            os.system(f"xdotool key {combo}")

    def hold_key(self, keycode: int):
        from .mapper import KEY_CODES
        code_to_name = {v: k for k, v in KEY_CODES.items()}
        name = code_to_name.get(keycode, "")
        if name:
            os.system(f"xdotool keydown {name}")

    def release_key(self, keycode: int):
        from .mapper import KEY_CODES
        code_to_name = {v: k for k, v in KEY_CODES.items()}
        name = code_to_name.get(keycode, "")
        if name:
            os.system(f"xdotool keyup {name}")

    def press_key(self, keycode: int):
        self.press_combo([keycode])

    def setup(self, key_codes=None):
        pass

    def teardown(self):
        pass


def create_emitter(prefer_uinput: bool = True):
    """Create the best available emitter.

    Tries uinput first (works everywhere including Wayland),
    falls back to xdotool (X11 only, no root needed).
    """
    if prefer_uinput:
        try:
            emitter = UInputEmitter()
            emitter.setup()
            return emitter
        except RuntimeError:
            pass

    try:
        return XdotoolEmitter()
    except RuntimeError:
        pass

    raise RuntimeError(
        "No emitter backend available.\n"
        "Option 1 (recommended): Enable uinput\n"
        "  sudo modprobe uinput && sudo chmod 666 /dev/uinput\n"
        "Option 2: Install xdotool (X11 only)\n"
        "  sudo apt install xdotool"
    )
