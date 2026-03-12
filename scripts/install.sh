#!/usr/bin/env bash
set -euo pipefail

echo "=== VibePad Installer ==="
echo ""

# Check for root (needed for udev rules)
SUDO=""
if [ "$EUID" -ne 0 ]; then
    SUDO="sudo"
    echo "Note: Some steps require sudo access."
    echo ""
fi

# 1. System dependencies
echo "[1/5] Installing system dependencies..."
$SUDO apt-get update -qq
$SUDO apt-get install -y -qq python3-pip python3-dev linux-tools-common joystick > /dev/null 2>&1 || true

# 2. Load uinput kernel module
echo "[2/5] Setting up uinput..."
$SUDO modprobe uinput 2>/dev/null || true

# Persist across reboots
if ! grep -q "uinput" /etc/modules-load.d/*.conf 2>/dev/null; then
    echo "uinput" | $SUDO tee /etc/modules-load.d/uinput.conf > /dev/null
fi

# 3. udev rules for non-root access
echo "[3/5] Configuring udev rules..."
UDEV_RULE='KERNEL=="uinput", GROUP="input", MODE="0660", OPTIONS+="static_node=uinput"'
echo "$UDEV_RULE" | $SUDO tee /etc/udev/rules.d/99-vibepad.rules > /dev/null

# Also ensure /dev/input/event* is readable
UDEV_RULE2='SUBSYSTEM=="input", GROUP="input", MODE="0660"'
echo "$UDEV_RULE2" | $SUDO tee -a /etc/udev/rules.d/99-vibepad.rules > /dev/null

$SUDO udevadm control --reload-rules
$SUDO udevadm trigger

# Add user to input group
if [ -n "${SUDO_USER:-}" ]; then
    $SUDO usermod -aG input "$SUDO_USER"
    echo "  Added $SUDO_USER to 'input' group"
elif [ "$EUID" -ne 0 ]; then
    $SUDO usermod -aG input "$USER"
    echo "  Added $USER to 'input' group"
fi

# 4. Install VibePad
echo "[4/5] Installing VibePad..."
cd "$(dirname "$0")/.."
pip3 install -e . 2>/dev/null || pip3 install -e . --break-system-packages 2>/dev/null || {
    echo "  Trying with --user..."
    pip3 install -e . --user
}

# 5. Initialize default profiles
echo "[5/5] Initializing default profiles..."
python3 -m vibepad.cli profiles init 2>/dev/null || true

# 6. Install systemd service (optional)
if [ -d /etc/systemd/system ]; then
    SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
    PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

    cat > /tmp/vibepad.service << SVCEOF
[Unit]
Description=VibePad Gamepad to Keyboard Mapper
After=multi-user.target

[Service]
Type=simple
ExecStart=$(which python3 || echo /usr/bin/python3) -m vibepad.cli start --web
Restart=on-failure
RestartSec=5
Environment=PYTHONPATH=$PROJECT_DIR

[Install]
WantedBy=multi-user.target
SVCEOF

    $SUDO cp /tmp/vibepad.service /etc/systemd/system/vibepad.service
    $SUDO systemctl daemon-reload
    echo "  Systemd service installed. Enable with: sudo systemctl enable --now vibepad"
fi

echo ""
echo "=== Installation Complete ==="
echo ""
echo "Quick start:"
echo "  vibepad detect          # Check connected gamepads"
echo "  vibepad start --web     # Start daemon with web UI"
echo "  vibepad start           # Start daemon (CLI only)"
echo "  vibepad monitor         # Test raw gamepad input"
echo ""
echo "Web UI: http://127.0.0.1:8484"
echo ""
echo "IMPORTANT: Log out and back in for input group permissions to take effect."
