// VibePad Web UI

let currentProfile = null;
let allKeys = [];
let allInputs = [
  "A", "B", "X", "Y",
  "LB", "RB", "LT", "RT",
  "Start", "Select", "Guide",
  "L3", "R3",
  "DPad-Up", "DPad-Down", "DPad-Left", "DPad-Right",
  "LStick-Up", "LStick-Down", "LStick-Left", "LStick-Right",
  "RStick-Up", "RStick-Down", "RStick-Left", "RStick-Right",
  "LT-Analog", "RT-Analog",
];

// API helpers
async function api(path, opts = {}) {
  const res = await fetch(`/api${path}`, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  return res.json();
}

// Initialize
document.addEventListener("DOMContentLoaded", async () => {
  await loadKeys();
  await refreshStatus();
  await refreshGamepads();
  await loadProfiles();
  await initProfiles();
  startEventStream();
});

async function loadKeys() {
  allKeys = await api("/keys");
}

async function refreshStatus() {
  const status = await api("/status");
  const dot = document.getElementById("status-dot");
  const text = document.getElementById("status-text");
  const badge = document.getElementById("active-profile-badge");

  if (status.running) {
    dot.className = "dot dot-active";
    text.textContent = `Running | Profile: ${status.active_profile} | Emitter: ${status.emitter}`;
    badge.textContent = `Active: ${status.active_profile}`;
    badge.style.display = "inline-block";
  } else {
    dot.className = "dot dot-inactive";
    text.textContent = "Daemon not running";
    badge.style.display = "none";
  }
}

async function refreshGamepads() {
  const status = await api("/status");
  const container = document.getElementById("gamepads-list");

  if (!status.gamepads || status.gamepads.length === 0) {
    container.innerHTML = '<p class="muted">No gamepads detected. Connect a USB gamepad and click Refresh.</p>';
    return;
  }

  container.innerHTML = status.gamepads.map(gp => `
    <div class="gamepad-item">
      <div class="gamepad-icon">&#127918;</div>
      <div class="gamepad-info">
        <div class="gamepad-name">${escapeHtml(gp.name)}</div>
        <div class="gamepad-details">
          ID: ${gp.device_id} | ${gp.event_path} |
          ${Object.keys(gp.buttons).length} buttons, ${Object.keys(gp.axes).length} axes
        </div>
      </div>
    </div>
  `).join("");
}

async function loadProfiles() {
  const profiles = await api("/profiles");
  const select = document.getElementById("profile-select");
  const current = select.value;

  select.innerHTML = '<option value="">-- Select Profile --</option>';
  profiles.forEach(p => {
    const opt = document.createElement("option");
    opt.value = p.name;
    opt.textContent = `${p.name}${p.description ? " - " + p.description : ""}`;
    select.appendChild(opt);
  });

  if (current) select.value = current;
}

async function initProfiles() {
  await api("/init-profiles", { method: "POST" });
  await loadProfiles();
}

async function loadProfile(name) {
  if (!name) {
    document.getElementById("mapping-editor").style.display = "none";
    return;
  }

  const profile = await api(`/profile/${name}`);
  currentProfile = profile;

  document.getElementById("mapping-editor").style.display = "block";
  document.getElementById("editor-profile-name").textContent = profile.name;
  document.getElementById("editor-description").textContent = profile.description || "";

  renderMappingRows(profile.mappings);
}

function renderMappingRows(mappings) {
  const tbody = document.getElementById("mapping-rows");
  tbody.innerHTML = "";

  for (const [input, combo] of Object.entries(mappings)) {
    addMappingRowWith(input, combo);
  }
}

function addMappingRow() {
  addMappingRowWith("", "");
}

function addMappingRowWith(inputName, comboStr) {
  const tbody = document.getElementById("mapping-rows");
  const tr = document.createElement("tr");

  // Input selector
  const inputOptions = allInputs.map(i =>
    `<option value="${i}" ${i === inputName ? "selected" : ""}>${i}</option>`
  ).join("");

  tr.innerHTML = `
    <td>
      <select class="map-input">
        <option value="">-- Select --</option>
        ${inputOptions}
      </select>
    </td>
    <td>
      <input type="text" class="map-combo" value="${escapeHtml(comboStr)}"
             placeholder="e.g. ctrl+shift+t or space">
    </td>
    <td>
      <button class="btn btn-danger" onclick="this.closest('tr').remove()">Remove</button>
    </td>
  `;

  tbody.appendChild(tr);
}

async function saveProfile() {
  const name = currentProfile.name;
  const rows = document.querySelectorAll("#mapping-rows tr");
  const mappings = {};

  rows.forEach(row => {
    const input = row.querySelector(".map-input").value;
    const combo = row.querySelector(".map-combo").value.trim();
    if (input && combo) {
      mappings[input] = combo;
    }
  });

  await api(`/profile/${name}`, {
    method: "PUT",
    body: JSON.stringify({
      description: currentProfile.description,
      mappings,
    }),
  });

  currentProfile.mappings = mappings;
  showToast("Profile saved!");
}

async function activateProfile() {
  const select = document.getElementById("profile-select");
  const name = select.value;
  if (!name) return;

  await api(`/profile/${name}/activate`, { method: "POST" });
  await refreshStatus();
  showToast(`Activated: ${name}`);
}

function showNewProfileDialog() {
  document.getElementById("new-profile-dialog").style.display = "flex";
}

function hideNewProfileDialog() {
  document.getElementById("new-profile-dialog").style.display = "none";
}

async function createProfile() {
  const name = document.getElementById("new-profile-name").value.trim();
  const template = document.getElementById("new-profile-template").value;

  if (!name) return;

  await api("/profile", {
    method: "POST",
    body: JSON.stringify({ name, template }),
  });

  hideNewProfileDialog();
  await loadProfiles();
  document.getElementById("profile-select").value = name;
  await loadProfile(name);
  showToast(`Created: ${name}`);
}

// Live event stream
function startEventStream() {
  const source = new EventSource("/api/events");
  const monitor = document.getElementById("live-monitor");

  source.onmessage = (e) => {
    const ev = JSON.parse(e.data);
    const time = new Date(ev.time * 1000).toLocaleTimeString();

    const line = document.createElement("div");
    line.className = "event-line";
    line.innerHTML = `
      <span class="event-time">${time}</span>
      <span class="event-input">${escapeHtml(ev.input)}</span>
      <span class="event-arrow">&rarr;</span>
      <span class="event-mapping">${escapeHtml(ev.mapping)}</span>
      <span class="event-action">[${ev.action}]</span>
    `;

    // Remove placeholder
    const placeholder = monitor.querySelector(".muted");
    if (placeholder) placeholder.remove();

    monitor.appendChild(line);
    monitor.scrollTop = monitor.scrollHeight;

    // Keep max 200 lines
    while (monitor.children.length > 200) {
      monitor.removeChild(monitor.firstChild);
    }
  };

  source.onerror = () => {
    setTimeout(() => startEventStream(), 3000);
  };
}

function clearMonitor() {
  const monitor = document.getElementById("live-monitor");
  monitor.innerHTML = '<p class="muted">Waiting for gamepad input...</p>';
}

// Utilities
function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str || "";
  return div.innerHTML;
}

function showToast(msg) {
  const toast = document.createElement("div");
  toast.style.cssText = `
    position: fixed; bottom: 24px; right: 24px;
    background: #22c55e; color: white;
    padding: 10px 20px; border-radius: 8px;
    font-weight: 600; font-size: 0.9rem;
    z-index: 1000; animation: fadeIn 0.2s;
  `;
  toast.textContent = msg;
  document.body.appendChild(toast);
  setTimeout(() => toast.remove(), 2500);
}
