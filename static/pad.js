(() => {
  const BUTTON_BITS = {
    DPAD_UP: 0x0001,
    DPAD_DOWN: 0x0002,
    DPAD_LEFT: 0x0004,
    DPAD_RIGHT: 0x0008,
    START: 0x0010,
    BACK: 0x0020,
    LS: 0x0040,
    RS: 0x0080,
    LB: 0x0100,
    RB: 0x0200,
    GUIDE: 0x0400,
    A: 0x1000,
    B: 0x2000,
    X: 0x4000,
    Y: 0x8000,
  };

  const SLOT_COLORS = {
    1: "#3b82f6",
    2: "#ef4444",
    3: "#22c55e",
    4: "#eab308",
  };

  // Persistent client identity so screen locks / brief reconnects keep the same player
  let clientId = localStorage.getItem("couchpad_client_id");
  if (!clientId) {
    clientId = (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(16).slice(2));
    localStorage.setItem("couchpad_client_id", clientId);
  }

  let preferredSlot = Number(localStorage.getItem("couchpad_slot") || 0) || null;
  let currentSlot = null;
  let proMode = localStorage.getItem("couchpad_promode") === "1";
  let hapticEnabled = localStorage.getItem("couchpad_haptic") !== "0";
  let hintsEnabled = localStorage.getItem("couchpad_hints") !== "0";
  let deadzone = Number(localStorage.getItem("couchpad_deadzone") || 12);

  // Controller state
  const activeButtons = new Map(); // pointerId -> buttonName
  const activeTriggers = new Map(); // pointerId -> 'lt' | 'rt'
  const state = {
    buttons: 0,
    lt: 0,
    rt: 0,
    lx: 0,
    ly: 0,
    rx: 0,
    ry: 0,
  };

  let ws = null;
  let reconnectTimer = null;
  let pingTimer = null;
  let heartbeatTimer = null;
  let lastSentPayload = "";
  let wakeLock = null;
  let dismissRotate = false;

  // DOM elements
  const slotBadge = document.getElementById("slotBadge");
  const slotLabel = document.getElementById("slotLabel");
  const pingBadge = document.getElementById("pingBadge");
  const driverBanner = document.getElementById("driverBanner");
  const rotatePrompt = document.getElementById("rotatePrompt");
  const dismissRotateBtn = document.getElementById("dismissRotateBtn");
  const modeToggleBtn = document.getElementById("modeToggleBtn");
  const fullscreenBtn = document.getElementById("fullscreenBtn");
  const settingsBtn = document.getElementById("settingsBtn");
  const settingsModal = document.getElementById("settingsModal");
  const closeSettingsBtn = document.getElementById("closeSettingsBtn");
  const hapticToggle = document.getElementById("hapticToggle");
  const hintsToggle = document.getElementById("hintsToggle");
  const proModeToggle = document.getElementById("proModeToggle");
  const deadzoneSlider = document.getElementById("deadzoneSlider");
  const deadzoneVal = document.getElementById("deadzoneVal");
  const reconnectBtn = document.getElementById("reconnectBtn");
  const leaveBtn = document.getElementById("leaveBtn");
  const slotPicker = document.getElementById("slotPicker");

  function vibrate(ms) {
    if (hapticEnabled && navigator.vibrate) {
      try {
        navigator.vibrate(ms);
      } catch (_) {}
    }
  }

  async function requestWakeLock() {
    if ("wakeLock" in navigator && !wakeLock) {
      try {
        wakeLock = await navigator.wakeLock.request("screen");
        wakeLock.addEventListener("release", () => {
          wakeLock = null;
        });
      } catch (_) {}
    }
  }

  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") {
      requestWakeLock();
      if (!ws || ws.readyState === WebSocket.CLOSED) {
        connect();
      }
    }
  });

  function applyPreferences() {
    document.body.classList.toggle("easy-mode", !proMode);
    document.body.classList.toggle("no-hints", !hintsEnabled);
    modeToggleBtn.textContent = proMode ? "Pro: ON" : "Pro: OFF";
    modeToggleBtn.classList.toggle("active", proMode);
    proModeToggle.checked = proMode;
    hapticToggle.checked = hapticEnabled;
    hintsToggle.checked = hintsEnabled;
    deadzoneSlider.value = String(deadzone);
    deadzoneVal.textContent = `${deadzone}%`;
  }

  function checkOrientation() {
    const isPortrait = window.innerHeight > window.innerWidth;
    rotatePrompt.classList.toggle("hidden", !isPortrait || dismissRotate);
  }

  window.addEventListener("resize", checkOrientation);
  window.addEventListener("orientationchange", checkOrientation);
  dismissRotateBtn.addEventListener("click", () => {
    dismissRotate = true;
    rotatePrompt.classList.add("hidden");
  });

  function recomputeDigitalInputs() {
    let mask = 0;
    for (const btnName of activeButtons.values()) {
      mask |= BUTTON_BITS[btnName] || 0;
    }
    state.buttons = mask;

    let lt = 0;
    let rt = 0;
    for (const trig of activeTriggers.values()) {
      if (trig === "lt") lt = 255;
      if (trig === "rt") rt = 255;
    }
    state.lt = lt;
    state.rt = rt;
    sendInput();
  }

  function sendInput(force = false) {
    if (!ws || ws.readyState !== WebSocket.OPEN || !currentSlot) return;
    const payload = JSON.stringify({
      t: "i",
      b: state.buttons,
      lt: state.lt,
      rt: state.rt,
      lx: state.lx,
      ly: state.ly,
      rx: state.rx,
      ry: state.ry,
    });
    if (force || payload !== lastSentPayload) {
      lastSentPayload = payload;
      ws.send(payload);
    }
  }

  function updateVisualActiveStates() {
    const pressedBtns = new Set(activeButtons.values());
    document.querySelectorAll("[data-btn]").forEach((el) => {
      el.classList.toggle("active", pressedBtns.has(el.dataset.btn));
    });
    const pressedTrigs = new Set(activeTriggers.values());
    document.querySelectorAll("[data-trigger]").forEach((el) => {
      el.classList.toggle("active", pressedTrigs.has(el.dataset.trigger));
    });
  }

  // Bind multi-touch pointer events for buttons & triggers
  document.querySelectorAll("[data-btn]").forEach((el) => {
    const btnName = el.dataset.btn;
    el.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      requestWakeLock();
      el.setPointerCapture(e.pointerId);
      activeButtons.set(e.pointerId, btnName);
      vibrate(10);
      updateVisualActiveStates();
      recomputeDigitalInputs();
    });

    const release = (e) => {
      if (activeButtons.delete(e.pointerId)) {
        updateVisualActiveStates();
        recomputeDigitalInputs();
      }
    };
    el.addEventListener("pointerup", release);
    el.addEventListener("pointercancel", release);
    el.addEventListener("lostpointercapture", release);
  });

  document.querySelectorAll("[data-trigger]").forEach((el) => {
    const trigName = el.dataset.trigger;
    el.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      requestWakeLock();
      el.setPointerCapture(e.pointerId);
      activeTriggers.set(e.pointerId, trigName);
      vibrate(8);
      updateVisualActiveStates();
      recomputeDigitalInputs();
    });

    const release = (e) => {
      if (activeTriggers.delete(e.pointerId)) {
        updateVisualActiveStates();
        recomputeDigitalInputs();
      }
    };
    el.addEventListener("pointerup", release);
    el.addEventListener("pointercancel", release);
    el.addEventListener("lostpointercapture", release);
  });

  // Analog stick handler (supports dynamic origin inside stickZone)
  function setupAnalogStick(zoneId, baseId, knobId, axisXKey, axisYKey) {
    const zone = document.getElementById(zoneId);
    const base = document.getElementById(baseId);
    const knob = document.getElementById(knobId);

    let activePointerId = null;
    let centerX = 0;
    let centerY = 0;
    let maxRadius = 60;

    function updateCenterFromBase() {
      const rect = base.getBoundingClientRect();
      centerX = rect.left + rect.width / 2;
      centerY = rect.top + rect.height / 2;
      maxRadius = Math.max(30, rect.width * 0.42);
    }

    function applyVector(clientX, clientY) {
      let dx = clientX - centerX;
      let dy = clientY - centerY;
      const dist = Math.hypot(dx, dy);
      if (dist > maxRadius) {
        dx = (dx / dist) * maxRadius;
        dy = (dy / dist) * maxRadius;
      }

      knob.style.transform = `translate(calc(-50% + ${dx}px), calc(-50% + ${dy}px))`;

      const normX = dx / maxRadius;
      const normY = -dy / maxRadius; // Xbox Y+ is UP
      const mag = Math.hypot(normX, normY);
      const dz = deadzone / 100;

      if (mag < dz) {
        state[axisXKey] = 0;
        state[axisYKey] = 0;
      } else {
        const scaledMag = Math.min(1, (mag - dz) / (1 - dz));
        const scale = scaledMag / mag;
        state[axisXKey] = Math.round(Math.max(-1, Math.min(1, normX * scale)) * 32767);
        state[axisYKey] = Math.round(Math.max(-1, Math.min(1, normY * scale)) * 32767);
      }
      sendInput();
    }

    zone.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      requestWakeLock();
      if (activePointerId !== null) return;
      activePointerId = e.pointerId;
      zone.setPointerCapture(e.pointerId);
      updateCenterFromBase();
      knob.classList.add("active");
      applyVector(e.clientX, e.clientY);
    });

    zone.addEventListener("pointermove", (e) => {
      if (e.pointerId !== activePointerId) return;
      e.preventDefault();
      applyVector(e.clientX, e.clientY);
    });

    const resetStick = (e) => {
      if (e.pointerId !== activePointerId) return;
      activePointerId = null;
      knob.classList.remove("active");
      knob.style.transform = "translate(-50%, -50%)";
      state[axisXKey] = 0;
      state[axisYKey] = 0;
      sendInput();
    };

    zone.addEventListener("pointerup", resetStick);
    zone.addEventListener("pointercancel", resetStick);
    zone.addEventListener("lostpointercapture", resetStick);
  }

  setupAnalogStick("leftStickZone", "leftStickBase", "leftStickKnob", "lx", "ly");
  setupAnalogStick("rightStickZone", "rightStickBase", "rightStickKnob", "rx", "ry");

  function setPlayerColor(slot) {
    const color = SLOT_COLORS[slot] || "#3b82f6";
    document.documentElement.style.setProperty("--player-accent", color);
  }

  function updateSlotPickerUI(slots) {
    if (!Array.isArray(slots)) return;
    slotPicker.querySelectorAll(".slot-pick-btn").forEach((btn) => {
      const s = Number(btn.dataset.slot);
      const info = slots.find((item) => item.slot === s);
      btn.classList.toggle("selected", s === currentSlot);
      btn.classList.toggle("taken", Boolean(info && info.connected && s !== currentSlot));
      btn.textContent = info && info.connected && s !== currentSlot ? `P${s} (Busy)` : `P${s}`;
    });
  }

  function connect() {
    clearTimeout(reconnectTimer);
    if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
      ws.close();
    }

    const proto = location.protocol === "https:" ? "wss" : "ws";
    ws = new WebSocket(`${proto}://${location.host}/ws`);
    slotLabel.textContent = "Connecting…";

    ws.addEventListener("open", () => {
      ws.send(JSON.stringify({
        type: "join",
        clientId,
        preferredSlot,
      }));

      clearInterval(pingTimer);
      pingTimer = setInterval(() => {
        if (ws && ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ type: "ping", ts: Date.now() }));
        }
      }, 2000);

      clearInterval(heartbeatTimer);
      heartbeatTimer = setInterval(() => sendInput(true), 500);
    });

    ws.addEventListener("message", (event) => {
      let msg;
      try {
        msg = JSON.parse(event.data);
      } catch (_) {
        return;
      }

      if (msg.type === "assigned") {
        currentSlot = msg.slot;
        preferredSlot = msg.slot;
        localStorage.setItem("couchpad_slot", String(msg.slot));
        slotLabel.textContent = `Player ${msg.slot}`;
        setPlayerColor(msg.slot);
        driverBanner.classList.toggle("hidden", Boolean(msg.driverReady));
        updateSlotPickerUI(msg.slots);
        sendInput(true);
      } else if (msg.type === "slots") {
        updateSlotPickerUI(msg.slots);
      } else if (msg.type === "pong") {
        const rtt = Math.max(1, Date.now() - msg.ts);
        pingBadge.textContent = `${rtt} ms`;
      } else if (msg.type === "rumble") {
        const power = Math.max(msg.large || 0, msg.small || 0);
        if (power > 20) {
          vibrate(Math.min(80, Math.round(power / 3)));
        }
      } else if (msg.type === "error") {
        slotLabel.textContent = msg.message || "Error";
      } else if (msg.type === "kicked") {
        currentSlot = null;
        slotLabel.textContent = "Disconnected";
      }
    });

    ws.addEventListener("close", () => {
      clearInterval(pingTimer);
      clearInterval(heartbeatTimer);
      slotLabel.textContent = "Reconnecting…";
      pingBadge.textContent = "-- ms";
      reconnectTimer = setTimeout(connect, 1200);
    });
  }

  // UI controls
  slotBadge.addEventListener("click", () => settingsModal.classList.remove("hidden"));
  settingsBtn.addEventListener("click", () => settingsModal.classList.remove("hidden"));
  closeSettingsBtn.addEventListener("click", () => settingsModal.classList.add("hidden"));

  modeToggleBtn.addEventListener("click", () => {
    proMode = !proMode;
    localStorage.setItem("couchpad_promode", proMode ? "1" : "0");
    applyPreferences();
  });

  proModeToggle.addEventListener("change", () => {
    proMode = proModeToggle.checked;
    localStorage.setItem("couchpad_promode", proMode ? "1" : "0");
    applyPreferences();
  });

  hapticToggle.addEventListener("change", () => {
    hapticEnabled = hapticToggle.checked;
    localStorage.setItem("couchpad_haptic", hapticEnabled ? "1" : "0");
  });

  hintsToggle.addEventListener("change", () => {
    hintsEnabled = hintsToggle.checked;
    localStorage.setItem("couchpad_hints", hintsEnabled ? "1" : "0");
    applyPreferences();
  });

  deadzoneSlider.addEventListener("input", () => {
    deadzone = Number(deadzoneSlider.value);
    localStorage.setItem("couchpad_deadzone", String(deadzone));
    deadzoneVal.textContent = `${deadzone}%`;
  });

  slotPicker.querySelectorAll(".slot-pick-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetSlot = Number(btn.dataset.slot);
      if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: "switch_slot", slot: targetSlot }));
      }
    });
  });

  fullscreenBtn.addEventListener("click", async () => {
    try {
      if (!document.fullscreenElement) {
        await document.documentElement.requestFullscreen();
        if (screen.orientation && screen.orientation.lock) {
          screen.orientation.lock("landscape").catch(() => {});
        }
      } else {
        await document.exitFullscreen();
      }
    } catch (_) {}
  });

  reconnectBtn.addEventListener("click", () => {
    settingsModal.classList.add("hidden");
    connect();
  });

  leaveBtn.addEventListener("click", () => {
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: "leave" }));
    }
    currentSlot = null;
    slotLabel.textContent = "Left";
    settingsModal.classList.add("hidden");
  });

  applyPreferences();
  checkOrientation();
  connect();
})();
