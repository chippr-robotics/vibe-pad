"""VS Code integration - generate keybindings that work with VibePad mappings."""

import json
import os
from pathlib import Path
from typing import Optional

from .mapper import MappingProfile

# Map our key names to VS Code keybinding format
VSCODE_KEY_MAP = {
    "ctrl": "ctrl",
    "leftctrl": "ctrl",
    "rightctrl": "ctrl",
    "shift": "shift",
    "leftshift": "shift",
    "rightshift": "shift",
    "alt": "alt",
    "leftalt": "alt",
    "rightalt": "alt",
    "super": "meta",
    "meta": "meta",
    "leftmeta": "meta",
    "enter": "enter",
    "return": "enter",
    "space": "space",
    "backspace": "backspace",
    "delete": "delete",
    "tab": "tab",
    "escape": "escape",
    "esc": "escape",
    "up": "up",
    "down": "down",
    "left": "left",
    "right": "right",
    "home": "home",
    "end": "end",
    "pageup": "pageup",
    "pagedown": "pagedown",
    "insert": "insert",
    "f1": "f1", "f2": "f2", "f3": "f3", "f4": "f4",
    "f5": "f5", "f6": "f6", "f7": "f7", "f8": "f8",
    "f9": "f9", "f10": "f10", "f11": "f11", "f12": "f12",
}

# Suggested VS Code commands for common gamepad-mapped shortcuts
VSCODE_SUGGESTIONS = {
    "ctrl+shift+p": {
        "command": "workbench.action.showCommands",
        "comment": "Command Palette (mapped from gamepad)",
    },
    "ctrl+p": {
        "command": "workbench.action.quickOpen",
        "comment": "Quick Open file",
    },
    "ctrl+b": {
        "command": "workbench.action.toggleSidebarVisibility",
        "comment": "Toggle sidebar",
    },
    "ctrl+shift+e": {
        "command": "workbench.view.explorer",
        "comment": "Show Explorer",
    },
    "ctrl+shift+f": {
        "command": "workbench.view.search",
        "comment": "Show Search",
    },
    "ctrl+tab": {
        "command": "workbench.action.nextEditor",
        "comment": "Next editor tab",
    },
    "ctrl+shift+tab": {
        "command": "workbench.action.previousEditor",
        "comment": "Previous editor tab",
    },
    "alt+up": {
        "command": "editor.action.moveLinesUpAction",
        "comment": "Move line up",
    },
    "alt+down": {
        "command": "editor.action.moveLinesDownAction",
        "comment": "Move line down",
    },
    "ctrl+z": {
        "command": "undo",
        "comment": "Undo",
    },
    "ctrl+shift+z": {
        "command": "redo",
        "comment": "Redo",
    },
    "ctrl+y": {
        "command": "redo",
        "comment": "Redo",
    },
}


def combo_to_vscode_key(combo_str: str) -> str:
    """Convert a VibePad combo string to VS Code keybinding format."""
    parts = combo_str.lower().split("+")
    vscode_parts = []
    for part in parts:
        vscode_key = VSCODE_KEY_MAP.get(part, part)
        vscode_parts.append(vscode_key)
    return "+".join(vscode_parts)


def generate_vscode_keybindings(profile_name: str = "vscode") -> list[dict]:
    """Generate VS Code keybindings.json entries for a VibePad profile.

    Returns a list of keybinding objects that can be added to keybindings.json.
    These document which gamepad buttons trigger which VS Code shortcuts.
    """
    profile = MappingProfile.load(profile_name)
    bindings = []

    for input_name, combo in profile.mappings.items():
        combo_str = combo.to_str()
        vscode_key = combo_to_vscode_key(combo_str)

        suggestion = VSCODE_SUGGESTIONS.get(combo_str)
        if suggestion:
            bindings.append({
                "key": vscode_key,
                "command": suggestion["command"],
                "// vibepad": f"Gamepad {input_name} -> {combo_str}",
                "// note": suggestion["comment"],
            })

    return bindings


def get_vscode_keybindings_path() -> Optional[Path]:
    """Find the VS Code keybindings.json file."""
    candidates = [
        Path.home() / ".config" / "Code" / "User" / "keybindings.json",
        Path.home() / ".config" / "Code - Insiders" / "User" / "keybindings.json",
        Path.home() / ".config" / "VSCodium" / "User" / "keybindings.json",
    ]
    for path in candidates:
        if path.parent.exists():
            return path
    return candidates[0]  # Default to standard Code path


def install_vscode_keybindings(profile_name: str = "vscode"):
    """Add VibePad-related keybindings to VS Code keybindings.json."""
    path = get_vscode_keybindings_path()
    bindings = generate_vscode_keybindings(profile_name)

    if not bindings:
        print("No VS Code-specific bindings to add.")
        return

    existing = []
    if path.exists():
        try:
            content = path.read_text().strip()
            if content:
                existing = json.loads(content)
        except (json.JSONDecodeError, OSError):
            pass

    # Remove any previous vibepad entries
    existing = [b for b in existing if "// vibepad" not in b]

    # Add new entries
    existing.extend(bindings)

    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        json.dump(existing, f, indent=2)

    print(f"Updated {path}")
    print(f"Added {len(bindings)} VibePad keybinding(s).")
    print("\nGamepad button -> VS Code action:")
    for b in bindings:
        print(f"  {b.get('// vibepad', '')}  =>  {b.get('command', '')}")
