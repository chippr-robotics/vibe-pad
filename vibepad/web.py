"""Flask web UI for VibePad configuration and live monitoring."""

import json
import threading
import time
from flask import Flask, render_template, request, jsonify, Response
from pathlib import Path

from .detector import detect_gamepads
from .mapper import (
    MappingProfile, KEY_CODES, create_default_profile,
    create_vscode_profile, create_terminal_profile,
)

app = Flask(__name__,
            template_folder=str(Path(__file__).parent.parent / "web" / "templates"),
            static_folder=str(Path(__file__).parent.parent / "web" / "static"))

# Reference to the running daemon (set externally)
_daemon = None
_event_queue: list[dict] = []
_event_lock = threading.Lock()


def set_daemon(daemon):
    global _daemon
    _daemon = daemon
    daemon.on_event(_on_daemon_event)


def _on_daemon_event(event):
    with _event_lock:
        _event_queue.append(event)
        if len(_event_queue) > 200:
            _event_queue.pop(0)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/status")
def api_status():
    gamepads = detect_gamepads()
    profile = _daemon.profile if _daemon else None
    return jsonify({
        "running": _daemon is not None and _daemon._running,
        "active_profile": _daemon.profile_name if _daemon else None,
        "gamepads": [gp.to_dict() for gp in gamepads],
        "emitter": type(_daemon.emitter).__name__ if _daemon and _daemon.emitter else None,
    })


@app.route("/api/profiles")
def api_profiles():
    profiles = MappingProfile.list_profiles()
    result = []
    for name in profiles:
        p = MappingProfile.load(name)
        result.append(p.to_dict())
    return jsonify(result)


@app.route("/api/profile/<name>")
def api_profile(name):
    p = MappingProfile.load(name)
    return jsonify(p.to_dict())


@app.route("/api/profile/<name>", methods=["PUT"])
def api_update_profile(name):
    data = request.get_json()
    profile = MappingProfile(name)
    profile.description = data.get("description", "")
    for inp, combo in data.get("mappings", {}).items():
        profile.set_mapping(inp, combo)
    profile.save()

    if _daemon and _daemon.profile_name == name:
        _daemon._load_profile()

    return jsonify({"ok": True})


@app.route("/api/profile/<name>", methods=["DELETE"])
def api_delete_profile(name):
    from .mapper import CONFIG_DIR
    path = CONFIG_DIR / "profiles" / f"{name}.json"
    if path.exists():
        path.unlink()
    return jsonify({"ok": True})


@app.route("/api/profile/<name>/activate", methods=["POST"])
def api_activate_profile(name):
    if _daemon:
        _daemon.switch_profile(name)
    return jsonify({"ok": True, "active": name})


@app.route("/api/profile", methods=["POST"])
def api_create_profile():
    data = request.get_json()
    name = data.get("name", "").strip()
    if not name:
        return jsonify({"error": "Name required"}), 400
    template = data.get("template")

    if template == "vscode":
        profile = create_vscode_profile()
        profile.name = name
    elif template == "terminal":
        profile = create_terminal_profile()
        profile.name = name
    elif template == "default":
        profile = create_default_profile()
        profile.name = name
    else:
        profile = MappingProfile(name)
        profile.description = data.get("description", "")
        for inp, combo in data.get("mappings", {}).items():
            profile.set_mapping(inp, combo)

    profile.save()
    return jsonify(profile.to_dict())


@app.route("/api/keys")
def api_keys():
    """Return list of all available key names."""
    return jsonify(sorted(KEY_CODES.keys()))


@app.route("/api/events")
def api_events():
    """SSE endpoint for live event streaming."""
    def stream():
        last_idx = 0
        while True:
            with _event_lock:
                if len(_event_queue) > last_idx:
                    new_events = _event_queue[last_idx:]
                    last_idx = len(_event_queue)
                else:
                    new_events = []

            for ev in new_events:
                data = json.dumps({
                    "input": ev.get("input"),
                    "mapping": ev.get("mapping"),
                    "action": ev.get("action"),
                    "time": ev.get("time"),
                })
                yield f"data: {data}\n\n"

            time.sleep(0.05)

    return Response(stream(), mimetype="text/event-stream")


@app.route("/api/event-log")
def api_event_log():
    if _daemon:
        return jsonify(_daemon.event_log[-50:])
    return jsonify([])


@app.route("/api/init-profiles", methods=["POST"])
def api_init_profiles():
    """Create all built-in profiles if they don't exist."""
    created = []
    for creator, name in [
        (create_default_profile, "default"),
        (create_vscode_profile, "vscode"),
        (create_terminal_profile, "terminal"),
    ]:
        profiles = MappingProfile.list_profiles()
        if name not in profiles:
            p = creator()
            p.save()
            created.append(name)
    return jsonify({"created": created})


def run_web(host="127.0.0.1", port=8484, debug=False):
    app.run(host=host, port=port, debug=debug, threaded=True)
