"""Gamepad detection and enumeration via evdev and /dev/input."""

import os
import json
import glob
import struct
import fcntl
import select
import threading
from pathlib import Path
from typing import Optional

# evdev ioctl constants
EVIOCGNAME = lambda length: 0x80004506 | (length << 16)
EVIOCGID = 0x80084502
EVIOCGBIT = lambda ev_type, length: 0x80004520 | (length << 16) | (ev_type & 0xFF)
EVIOCGABS = lambda axis: 0x80184540 | (axis & 0xFF)

# Input event types
EV_SYN = 0x00
EV_KEY = 0x01
EV_ABS = 0x03

# Common gamepad button codes
BTN_GAMEPAD = 0x130
BTN_SOUTH = 0x130    # A / Cross
BTN_EAST = 0x131     # B / Circle
BTN_C = 0x132
BTN_NORTH = 0x133    # X / Triangle (Xbox layout: Y)
BTN_WEST = 0x134     # Y / Square (Xbox layout: X)
BTN_Z = 0x135
BTN_TL = 0x136       # Left bumper
BTN_TR = 0x137       # Right bumper
BTN_TL2 = 0x138      # Left trigger (digital)
BTN_TR2 = 0x139      # Right trigger (digital)
BTN_SELECT = 0x13a
BTN_START = 0x13b
BTN_MODE = 0x13c     # Guide/Home
BTN_THUMBL = 0x13d   # Left stick click
BTN_THUMBR = 0x13e   # Right stick click

# D-pad as buttons (some controllers)
BTN_DPAD_UP = 0x220
BTN_DPAD_DOWN = 0x221
BTN_DPAD_LEFT = 0x222
BTN_DPAD_RIGHT = 0x223

# Axis codes
ABS_X = 0x00         # Left stick X
ABS_Y = 0x01         # Left stick Y
ABS_Z = 0x02         # Left trigger analog
ABS_RX = 0x03        # Right stick X
ABS_RY = 0x04        # Right stick Y
ABS_RZ = 0x05        # Right trigger analog
ABS_HAT0X = 0x10     # D-pad X
ABS_HAT0Y = 0x11     # D-pad Y

# Friendly names for buttons
BUTTON_NAMES = {
    BTN_SOUTH: "A",
    BTN_EAST: "B",
    BTN_NORTH: "Y",
    BTN_WEST: "X",
    BTN_TL: "LB",
    BTN_TR: "RB",
    BTN_TL2: "LT",
    BTN_TR2: "RT",
    BTN_SELECT: "Select",
    BTN_START: "Start",
    BTN_MODE: "Guide",
    BTN_THUMBL: "L3",
    BTN_THUMBR: "R3",
    BTN_DPAD_UP: "DPad-Up",
    BTN_DPAD_DOWN: "DPad-Down",
    BTN_DPAD_LEFT: "DPad-Left",
    BTN_DPAD_RIGHT: "DPad-Right",
}

AXIS_NAMES = {
    ABS_X: "LeftStick-X",
    ABS_Y: "LeftStick-Y",
    ABS_Z: "LeftTrigger",
    ABS_RX: "RightStick-X",
    ABS_RY: "RightStick-Y",
    ABS_RZ: "RightTrigger",
    ABS_HAT0X: "DPad-X",
    ABS_HAT0Y: "DPad-Y",
}

# Virtual axis-to-button mappings for d-pad and stick directions
AXIS_BUTTON_MAP = {
    (ABS_HAT0X, -1): "DPad-Left",
    (ABS_HAT0X, 1): "DPad-Right",
    (ABS_HAT0Y, -1): "DPad-Up",
    (ABS_HAT0Y, 1): "DPad-Down",
    (ABS_X, -1): "LStick-Left",
    (ABS_X, 1): "LStick-Right",
    (ABS_Y, -1): "LStick-Up",
    (ABS_Y, 1): "LStick-Down",
    (ABS_RX, -1): "RStick-Left",
    (ABS_RX, 1): "RStick-Right",
    (ABS_RY, -1): "RStick-Up",
    (ABS_RY, 1): "RStick-Down",
    (ABS_Z, 1): "LT-Analog",
    (ABS_RZ, 1): "RT-Analog",
}

INPUT_EVENT_SIZE = struct.calcsize("llHHi")


class GamepadInfo:
    """Information about a detected gamepad."""

    def __init__(self, event_path: str, name: str, vendor_id: int, product_id: int,
                 buttons: list[int], axes: list[int]):
        self.event_path = event_path
        self.name = name
        self.vendor_id = vendor_id
        self.product_id = product_id
        self.buttons = buttons
        self.axes = axes

    @property
    def device_id(self) -> str:
        return f"{self.vendor_id:04x}:{self.product_id:04x}"

    @property
    def button_names(self) -> dict[int, str]:
        return {code: BUTTON_NAMES.get(code, f"BTN_{code:#x}") for code in self.buttons}

    @property
    def axis_names(self) -> dict[int, str]:
        return {code: AXIS_NAMES.get(code, f"ABS_{code:#x}") for code in self.axes}

    def all_input_names(self) -> list[str]:
        """Return all mappable input names (buttons + axis directions)."""
        names = list(self.button_names.values())
        for code in self.axes:
            if code in (ABS_HAT0X, ABS_HAT0Y):
                for (ax, direction), name in AXIS_BUTTON_MAP.items():
                    if ax == code:
                        names.append(name)
            elif code in (ABS_X, ABS_Y, ABS_RX, ABS_RY, ABS_Z, ABS_RZ):
                for (ax, direction), name in AXIS_BUTTON_MAP.items():
                    if ax == code:
                        names.append(name)
        return names

    def to_dict(self) -> dict:
        return {
            "event_path": self.event_path,
            "name": self.name,
            "device_id": self.device_id,
            "vendor_id": f"{self.vendor_id:04x}",
            "product_id": f"{self.product_id:04x}",
            "buttons": self.button_names,
            "axes": self.axis_names,
            "all_inputs": self.all_input_names(),
        }

    def __repr__(self):
        return f"<Gamepad '{self.name}' [{self.device_id}] at {self.event_path}>"


def _test_bit(bit: int, data: bytes) -> bool:
    byte_idx = bit // 8
    bit_idx = bit % 8
    if byte_idx >= len(data):
        return False
    return bool(data[byte_idx] & (1 << bit_idx))


def detect_gamepads() -> list[GamepadInfo]:
    """Scan /dev/input/event* for gamepad devices."""
    gamepads = []

    for event_path in sorted(glob.glob("/dev/input/event*")):
        try:
            fd = os.open(event_path, os.O_RDONLY | os.O_NONBLOCK)
        except (PermissionError, OSError):
            continue

        try:
            # Get device name
            name_buf = bytearray(256)
            try:
                fcntl.ioctl(fd, EVIOCGNAME(256), name_buf)
                name = name_buf.split(b'\x00', 1)[0].decode('utf-8', errors='replace')
            except OSError:
                name = "Unknown"

            # Get device ID (bus, vendor, product, version)
            id_buf = bytearray(8)
            try:
                fcntl.ioctl(fd, EVIOCGID, id_buf)
                _, vendor_id, product_id, _ = struct.unpack("HHHH", id_buf)
            except OSError:
                vendor_id, product_id = 0, 0

            # Check if device has gamepad buttons (EV_KEY with BTN_GAMEPAD range)
            key_bits = bytearray(96)  # enough for key codes up to 0x2FF
            try:
                fcntl.ioctl(fd, EVIOCGBIT(EV_KEY, len(key_bits)), key_bits)
            except OSError:
                os.close(fd)
                continue

            # Check for ABS capabilities
            abs_bits = bytearray(8)
            try:
                fcntl.ioctl(fd, EVIOCGBIT(EV_ABS, len(abs_bits)), abs_bits)
            except OSError:
                abs_bits = bytearray(8)

            # A gamepad should have at least BTN_SOUTH or ABS axes typical of gamepads
            has_gamepad_btn = _test_bit(BTN_SOUTH, key_bits) or _test_bit(BTN_GAMEPAD, key_bits)
            has_abs_axes = _test_bit(ABS_X, abs_bits) and _test_bit(ABS_Y, abs_bits)

            if not (has_gamepad_btn or (has_abs_axes and _test_bit(BTN_START, key_bits))):
                os.close(fd)
                continue

            # Enumerate buttons
            buttons = []
            for code in list(BUTTON_NAMES.keys()):
                if _test_bit(code, key_bits):
                    buttons.append(code)

            # Enumerate axes
            axes = []
            for code in list(AXIS_NAMES.keys()):
                if _test_bit(code, abs_bits):
                    axes.append(code)

            gamepads.append(GamepadInfo(event_path, name, vendor_id, product_id, buttons, axes))

        finally:
            os.close(fd)

    return gamepads


class GamepadEvent:
    """Represents a single gamepad input event."""

    def __init__(self, input_name: str, value: int, raw_type: int, raw_code: int):
        self.input_name = input_name
        self.value = value  # 1=pressed, 0=released for buttons; direction for axes
        self.raw_type = raw_type
        self.raw_code = raw_code

    def __repr__(self):
        state = "pressed" if self.value else "released"
        return f"<GamepadEvent {self.input_name} {state}>"


class GamepadReader:
    """Reads events from a gamepad device in a background thread."""

    def __init__(self, event_path: str, axis_deadzone: float = 0.5):
        self.event_path = event_path
        self.axis_deadzone = axis_deadzone
        self._fd: Optional[int] = None
        self._thread: Optional[threading.Thread] = None
        self._running = False
        self._callbacks: list = []
        self._axis_states: dict[int, int] = {}  # track axis direction states
        self._abs_info: dict[int, tuple] = {}  # axis -> (min, max, mid)

    def on_event(self, callback):
        """Register callback(GamepadEvent) for incoming events."""
        self._callbacks.append(callback)

    def start(self):
        self._fd = os.open(self.event_path, os.O_RDONLY | os.O_NONBLOCK)
        self._read_abs_info()
        self._running = True
        self._thread = threading.Thread(target=self._read_loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        if self._fd is not None:
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None
        if self._thread:
            self._thread.join(timeout=2)

    def _read_abs_info(self):
        """Read axis ranges for deadzone calculation."""
        if self._fd is None:
            return
        for axis_code in AXIS_NAMES:
            try:
                buf = bytearray(24)
                fcntl.ioctl(self._fd, EVIOCGABS(axis_code), buf)
                value, minimum, maximum, fuzz, flat, resolution = struct.unpack("iiiiii", buf)
                mid = (minimum + maximum) // 2
                self._abs_info[axis_code] = (minimum, maximum, mid)
                self._axis_states[axis_code] = 0
            except OSError:
                pass

    def _read_loop(self):
        while self._running:
            try:
                r, _, _ = select.select([self._fd], [], [], 0.1)
                if not r:
                    continue
                data = os.read(self._fd, INPUT_EVENT_SIZE * 64)
                offset = 0
                while offset + INPUT_EVENT_SIZE <= len(data):
                    sec, usec, ev_type, ev_code, ev_value = struct.unpack(
                        "llHHi", data[offset:offset + INPUT_EVENT_SIZE]
                    )
                    offset += INPUT_EVENT_SIZE
                    event = self._process_raw(ev_type, ev_code, ev_value)
                    if event:
                        for cb in self._callbacks:
                            try:
                                cb(event)
                            except Exception:
                                pass
            except OSError:
                if self._running:
                    break

    def _process_raw(self, ev_type: int, ev_code: int, ev_value: int) -> Optional[GamepadEvent]:
        if ev_type == EV_KEY and ev_code in BUTTON_NAMES:
            name = BUTTON_NAMES[ev_code]
            return GamepadEvent(name, ev_value, ev_type, ev_code)

        if ev_type == EV_ABS and ev_code in AXIS_NAMES:
            return self._process_axis(ev_code, ev_value)

        return None

    def _process_axis(self, axis_code: int, value: int) -> Optional[GamepadEvent]:
        info = self._abs_info.get(axis_code)
        if not info:
            return None

        minimum, maximum, mid = info
        axis_range = (maximum - minimum) or 1

        if axis_code in (ABS_HAT0X, ABS_HAT0Y):
            # D-pad: value is -1, 0, or 1
            direction = value
        elif axis_code in (ABS_Z, ABS_RZ):
            # Triggers: 0 to max
            normalized = (value - minimum) / axis_range
            direction = 1 if normalized > self.axis_deadzone else 0
        else:
            # Sticks: center is mid
            normalized = (value - mid) / (axis_range / 2)
            if normalized < -self.axis_deadzone:
                direction = -1
            elif normalized > self.axis_deadzone:
                direction = 1
            else:
                direction = 0

        prev = self._axis_states.get(axis_code, 0)
        self._axis_states[axis_code] = direction

        if direction == prev:
            return None

        # Release previous direction
        events = []
        if prev != 0:
            name = AXIS_BUTTON_MAP.get((axis_code, prev))
            if name:
                for cb in self._callbacks:
                    try:
                        cb(GamepadEvent(name, 0, EV_ABS, axis_code))
                    except Exception:
                        pass

        # Press new direction
        if direction != 0:
            name = AXIS_BUTTON_MAP.get((axis_code, direction))
            if name:
                return GamepadEvent(name, 1, EV_ABS, axis_code)

        return None
