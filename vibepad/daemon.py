"""VibePad daemon - main service that connects gamepad input to keyboard output."""

import json
import os
import signal
import sys
import threading
import time
import logging
from pathlib import Path
from typing import Optional

from .detector import detect_gamepads, GamepadReader, GamepadEvent
from .mapper import MappingProfile, create_default_profile, KEY_CODES
from .emitter import UInputEmitter, XdotoolEmitter, create_emitter

logger = logging.getLogger("vibepad")

CONFIG_DIR = Path.home() / ".config" / "vibepad"
STATE_FILE = CONFIG_DIR / "state.json"
PID_FILE = CONFIG_DIR / "vibepad.pid"

# Modifier key codes that should be held rather than tapped
MODIFIER_KEYCODES = {29, 42, 56, 97, 54, 100, 125}  # ctrl, shift, alt, meta variants


class VibePadDaemon:
    """Main daemon that reads gamepads and emits mapped keyboard events."""

    def __init__(self, profile_name: str = "default", prefer_uinput: bool = True,
                 hold_modifiers: bool = True):
        self.profile_name = profile_name
        self.prefer_uinput = prefer_uinput
        self.hold_modifiers = hold_modifiers
        self.profile: Optional[MappingProfile] = None
        self.emitter = None
        self.readers: list[GamepadReader] = []
        self._running = False
        self._held_modifiers: dict[str, list[int]] = {}  # input_name -> held keycodes
        self._event_log: list[dict] = []
        self._max_log = 100
        self._callbacks: list = []
        self._lock = threading.Lock()

    def on_event(self, callback):
        """Register a callback for events (used by web UI)."""
        self._callbacks.append(callback)

    @property
    def event_log(self):
        return list(self._event_log)

    def _load_profile(self):
        """Load the active profile, creating default if needed."""
        profiles = MappingProfile.list_profiles()
        if self.profile_name not in profiles:
            profile = create_default_profile()
            profile.save()
            self.profile = profile
        else:
            self.profile = MappingProfile.load(self.profile_name)

    def switch_profile(self, name: str):
        """Switch to a different mapping profile."""
        self.profile_name = name
        self._load_profile()
        self._save_state()
        logger.info(f"Switched to profile: {name}")

    def _save_state(self):
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        state = {
            "active_profile": self.profile_name,
            "prefer_uinput": self.prefer_uinput,
            "hold_modifiers": self.hold_modifiers,
        }
        with open(STATE_FILE, "w") as f:
            json.dump(state, f, indent=2)

    def _load_state(self):
        if STATE_FILE.exists():
            with open(STATE_FILE) as f:
                state = json.load(f)
            self.profile_name = state.get("active_profile", self.profile_name)
            self.prefer_uinput = state.get("prefer_uinput", self.prefer_uinput)
            self.hold_modifiers = state.get("hold_modifiers", self.hold_modifiers)

    def _write_pid(self):
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        with open(PID_FILE, "w") as f:
            f.write(str(os.getpid()))

    def _remove_pid(self):
        try:
            PID_FILE.unlink()
        except FileNotFoundError:
            pass

    @staticmethod
    def is_running() -> Optional[int]:
        """Check if daemon is already running, return PID or None."""
        if not PID_FILE.exists():
            return None
        try:
            pid = int(PID_FILE.read_text().strip())
            os.kill(pid, 0)  # Check if process exists
            return pid
        except (ValueError, ProcessLookupError, PermissionError):
            return None

    def start(self):
        """Start the daemon."""
        self._load_state()
        self._load_profile()

        # Detect gamepads
        gamepads = detect_gamepads()
        if not gamepads:
            logger.warning("No gamepads detected. Waiting for connections...")

        # Setup emitter
        try:
            self.emitter = create_emitter(self.prefer_uinput)
        except RuntimeError as e:
            logger.error(str(e))
            sys.exit(1)

        logger.info(f"Emitter: {type(self.emitter).__name__}")

        # Start readers for all detected gamepads
        for gp in gamepads:
            self._add_gamepad(gp.event_path)

        self._running = True
        self._write_pid()
        self._save_state()

        logger.info(f"VibePad started with profile '{self.profile_name}' "
                     f"({len(gamepads)} gamepad(s) detected)")

        # Start hotplug monitor
        hotplug_thread = threading.Thread(target=self._hotplug_monitor, daemon=True)
        hotplug_thread.start()

    def _add_gamepad(self, event_path: str):
        """Add a gamepad reader for the given device."""
        reader = GamepadReader(event_path)
        reader.on_event(self._handle_event)
        try:
            reader.start()
            self.readers.append(reader)
            logger.info(f"Monitoring gamepad: {event_path}")
        except OSError as e:
            logger.warning(f"Could not open {event_path}: {e}")

    def _handle_event(self, event: GamepadEvent):
        """Process a gamepad event and emit corresponding keyboard input."""
        if not self.profile:
            return

        combo = self.profile.get_combo(event.input_name)
        if not combo or not combo.keycodes:
            return

        log_entry = {
            "time": time.time(),
            "input": event.input_name,
            "value": event.value,
            "mapping": combo.to_str(),
        }

        is_pure_modifier = all(kc in MODIFIER_KEYCODES for kc in combo.keycodes)

        if self.hold_modifiers and is_pure_modifier:
            # Hold/release behavior for modifier-only mappings
            if event.value == 1:
                for kc in combo.keycodes:
                    self.emitter.hold_key(kc)
                self._held_modifiers[event.input_name] = combo.keycodes
                log_entry["action"] = "hold"
            elif event.value == 0 and event.input_name in self._held_modifiers:
                for kc in reversed(self._held_modifiers[event.input_name]):
                    self.emitter.release_key(kc)
                del self._held_modifiers[event.input_name]
                log_entry["action"] = "release"
        else:
            # Tap behavior for regular keys and combos
            if event.value == 1:
                self.emitter.press_combo(combo.keycodes)
                log_entry["action"] = "press"

        with self._lock:
            self._event_log.append(log_entry)
            if len(self._event_log) > self._max_log:
                self._event_log = self._event_log[-self._max_log:]

        for cb in self._callbacks:
            try:
                cb(log_entry)
            except Exception:
                pass

    def _hotplug_monitor(self):
        """Monitor for new gamepad connections (simple polling)."""
        known_paths = {r.event_path for r in self.readers}
        while self._running:
            time.sleep(3)
            try:
                gamepads = detect_gamepads()
                current_paths = {gp.event_path for gp in gamepads}
                new_paths = current_paths - known_paths

                for path in new_paths:
                    logger.info(f"New gamepad detected: {path}")
                    self._add_gamepad(path)

                known_paths = current_paths | {r.event_path for r in self.readers}
            except Exception as e:
                logger.debug(f"Hotplug check error: {e}")

    def stop(self):
        """Stop the daemon."""
        self._running = False

        # Release any held modifiers
        if self.emitter:
            for keycodes in self._held_modifiers.values():
                for kc in reversed(keycodes):
                    try:
                        self.emitter.release_key(kc)
                    except Exception:
                        pass
            self._held_modifiers.clear()

        for reader in self.readers:
            reader.stop()
        self.readers.clear()

        if self.emitter:
            self.emitter.teardown()
            self.emitter = None

        self._remove_pid()
        logger.info("VibePad stopped")

    def run_forever(self):
        """Start and run until interrupted."""
        self.start()

        def handle_signal(signum, frame):
            self.stop()
            sys.exit(0)

        signal.signal(signal.SIGTERM, handle_signal)
        signal.signal(signal.SIGINT, handle_signal)

        try:
            while self._running:
                time.sleep(1)
        except KeyboardInterrupt:
            pass
        finally:
            self.stop()
