"""Key mapping engine - maps gamepad inputs to keyboard keys/combos."""

import json
import os
import time
import threading
from pathlib import Path
from typing import Optional

# Default config directory
CONFIG_DIR = Path.home() / ".config" / "vibepad"
DEFAULT_PROFILE = "default"

# Keyboard key name -> Linux keycode mapping (KEY_* from linux/input-event-codes.h)
KEY_CODES = {
    # Letters
    "a": 30, "b": 48, "c": 46, "d": 32, "e": 18, "f": 33, "g": 34,
    "h": 35, "i": 23, "j": 36, "k": 37, "l": 38, "m": 50, "n": 49,
    "o": 24, "p": 25, "q": 16, "r": 19, "s": 31, "t": 20, "u": 22,
    "v": 47, "w": 17, "x": 45, "y": 21, "z": 44,
    # Numbers
    "1": 2, "2": 3, "3": 4, "4": 5, "5": 6, "6": 7, "7": 8, "8": 9,
    "9": 10, "0": 11,
    # Function keys
    "f1": 59, "f2": 60, "f3": 61, "f4": 62, "f5": 63, "f6": 64,
    "f7": 65, "f8": 66, "f9": 67, "f10": 68, "f11": 87, "f12": 88,
    # Modifiers
    "leftctrl": 29, "ctrl": 29, "leftshift": 42, "shift": 42,
    "leftalt": 56, "alt": 56, "leftmeta": 125, "super": 125, "meta": 125,
    "rightctrl": 97, "rightshift": 54, "rightalt": 100,
    # Navigation
    "up": 103, "down": 108, "left": 105, "right": 106,
    "home": 102, "end": 107, "pageup": 104, "pagedown": 109,
    # Editing
    "enter": 28, "return": 28, "space": 57, "backspace": 14, "delete": 111,
    "tab": 15, "escape": 1, "esc": 1, "insert": 110,
    # Punctuation & symbols
    "minus": 12, "equal": 13, "leftbrace": 26, "rightbrace": 27,
    "semicolon": 39, "apostrophe": 40, "grave": 41, "backslash": 43,
    "comma": 51, "dot": 52, "slash": 53, "capslock": 58,
    # Media keys
    "volumeup": 115, "volumedown": 114, "mute": 113,
    "playpause": 164, "nextsong": 163, "previoussong": 165,
    # Misc
    "printscreen": 99, "scrolllock": 70, "pause": 119,
}


class KeyCombo:
    """Represents a keyboard key or key combination."""

    def __init__(self, keys: list[str]):
        self.keys = [k.lower() for k in keys]
        self.keycodes = [KEY_CODES[k] for k in self.keys if k in KEY_CODES]

    @classmethod
    def parse(cls, combo_str: str) -> "KeyCombo":
        """Parse a combo string like 'ctrl+shift+t' or 'space'."""
        parts = [p.strip() for p in combo_str.lower().split("+")]
        return cls(parts)

    def __repr__(self):
        return f"KeyCombo({'+'.join(self.keys)})"

    def to_str(self) -> str:
        return "+".join(self.keys)


class MappingProfile:
    """A complete set of gamepad-to-keyboard mappings."""

    def __init__(self, name: str = DEFAULT_PROFILE):
        self.name = name
        self.mappings: dict[str, KeyCombo] = {}
        self.description: str = ""

    def set_mapping(self, gamepad_input: str, key_combo: str):
        """Map a gamepad input name to a key combo string."""
        self.mappings[gamepad_input] = KeyCombo.parse(key_combo)

    def remove_mapping(self, gamepad_input: str):
        self.mappings.pop(gamepad_input, None)

    def get_combo(self, gamepad_input: str) -> Optional[KeyCombo]:
        return self.mappings.get(gamepad_input)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "mappings": {
                inp: combo.to_str() for inp, combo in self.mappings.items()
            },
        }

    @classmethod
    def from_dict(cls, data: dict) -> "MappingProfile":
        profile = cls(data.get("name", DEFAULT_PROFILE))
        profile.description = data.get("description", "")
        for inp, combo_str in data.get("mappings", {}).items():
            profile.set_mapping(inp, combo_str)
        return profile

    def save(self, config_dir: Optional[Path] = None):
        """Save profile to disk."""
        base = config_dir or CONFIG_DIR
        profiles_dir = base / "profiles"
        profiles_dir.mkdir(parents=True, exist_ok=True)
        path = profiles_dir / f"{self.name}.json"
        with open(path, "w") as f:
            json.dump(self.to_dict(), f, indent=2)

    @classmethod
    def load(cls, name: str, config_dir: Optional[Path] = None) -> "MappingProfile":
        """Load a profile from disk."""
        base = config_dir or CONFIG_DIR
        path = base / "profiles" / f"{name}.json"
        if not path.exists():
            return cls(name)
        with open(path) as f:
            return cls.from_dict(json.load(f))

    @classmethod
    def list_profiles(cls, config_dir: Optional[Path] = None) -> list[str]:
        """List available profile names."""
        base = config_dir or CONFIG_DIR
        profiles_dir = base / "profiles"
        if not profiles_dir.exists():
            return []
        return [p.stem for p in profiles_dir.glob("*.json")]


def create_default_profile() -> MappingProfile:
    """Create a sensible default mapping profile."""
    profile = MappingProfile("default")
    profile.description = "Default gamepad mapping - arrows, common keys"
    profile.set_mapping("A", "enter")
    profile.set_mapping("B", "escape")
    profile.set_mapping("X", "backspace")
    profile.set_mapping("Y", "space")
    profile.set_mapping("LB", "ctrl+shift+tab")
    profile.set_mapping("RB", "ctrl+tab")
    profile.set_mapping("LT", "ctrl")
    profile.set_mapping("RT", "shift")
    profile.set_mapping("Start", "ctrl+shift+p")
    profile.set_mapping("Select", "ctrl+p")
    profile.set_mapping("Guide", "super")
    profile.set_mapping("DPad-Up", "up")
    profile.set_mapping("DPad-Down", "down")
    profile.set_mapping("DPad-Left", "left")
    profile.set_mapping("DPad-Right", "right")
    profile.set_mapping("LStick-Up", "pageup")
    profile.set_mapping("LStick-Down", "pagedown")
    profile.set_mapping("LStick-Left", "home")
    profile.set_mapping("LStick-Right", "end")
    profile.set_mapping("RStick-Up", "ctrl+up")
    profile.set_mapping("RStick-Down", "ctrl+down")
    profile.set_mapping("RStick-Left", "ctrl+left")
    profile.set_mapping("RStick-Right", "ctrl+right")
    profile.set_mapping("L3", "ctrl+z")
    profile.set_mapping("R3", "ctrl+y")
    return profile


def create_vscode_profile() -> MappingProfile:
    """VS Code optimized mapping profile."""
    profile = MappingProfile("vscode")
    profile.description = "VS Code navigation and editing"
    profile.set_mapping("A", "enter")
    profile.set_mapping("B", "escape")
    profile.set_mapping("X", "backspace")
    profile.set_mapping("Y", "ctrl+shift+p")
    profile.set_mapping("LB", "ctrl+shift+tab")
    profile.set_mapping("RB", "ctrl+tab")
    profile.set_mapping("LT", "ctrl")
    profile.set_mapping("RT", "shift")
    profile.set_mapping("Start", "ctrl+shift+p")
    profile.set_mapping("Select", "ctrl+p")
    profile.set_mapping("Guide", "ctrl+b")
    profile.set_mapping("DPad-Up", "up")
    profile.set_mapping("DPad-Down", "down")
    profile.set_mapping("DPad-Left", "left")
    profile.set_mapping("DPad-Right", "right")
    profile.set_mapping("LStick-Up", "alt+up")
    profile.set_mapping("LStick-Down", "alt+down")
    profile.set_mapping("LStick-Left", "ctrl+shift+e")
    profile.set_mapping("LStick-Right", "ctrl+shift+f")
    profile.set_mapping("RStick-Up", "ctrl+pageup")
    profile.set_mapping("RStick-Down", "ctrl+pagedown")
    profile.set_mapping("RStick-Left", "ctrl+left")
    profile.set_mapping("RStick-Right", "ctrl+right")
    profile.set_mapping("L3", "ctrl+z")
    profile.set_mapping("R3", "ctrl+shift+z")
    return profile


def create_terminal_profile() -> MappingProfile:
    """Terminal/shell optimized mapping profile."""
    profile = MappingProfile("terminal")
    profile.description = "Terminal navigation and control"
    profile.set_mapping("A", "enter")
    profile.set_mapping("B", "ctrl+c")
    profile.set_mapping("X", "backspace")
    profile.set_mapping("Y", "tab")
    profile.set_mapping("LB", "ctrl+shift+tab")
    profile.set_mapping("RB", "ctrl+tab")
    profile.set_mapping("LT", "ctrl")
    profile.set_mapping("RT", "shift")
    profile.set_mapping("Start", "ctrl+shift+t")
    profile.set_mapping("Select", "ctrl+r")
    profile.set_mapping("Guide", "ctrl+d")
    profile.set_mapping("DPad-Up", "up")
    profile.set_mapping("DPad-Down", "down")
    profile.set_mapping("DPad-Left", "left")
    profile.set_mapping("DPad-Right", "right")
    profile.set_mapping("LStick-Up", "pageup")
    profile.set_mapping("LStick-Down", "pagedown")
    profile.set_mapping("LStick-Left", "home")
    profile.set_mapping("LStick-Right", "end")
    profile.set_mapping("RStick-Up", "ctrl+shift+up")
    profile.set_mapping("RStick-Down", "ctrl+shift+down")
    profile.set_mapping("RStick-Left", "alt+b")
    profile.set_mapping("RStick-Right", "alt+f")
    profile.set_mapping("L3", "ctrl+z")
    profile.set_mapping("R3", "ctrl+l")
    return profile
