(() => {
  const STORAGE_KEY = 'paneliq_pico_simulator_v1';

  const els = {
    linkStatusPill: document.getElementById('linkStatusPill'),
    linkStatusText: document.getElementById('linkStatusText'),
    togglePowerBtn: document.getElementById('togglePowerBtn'),
    singleCycleBtn: document.getElementById('singleCycleBtn'),
    heartbeatBtn: document.getElementById('heartbeatBtn'),
    pollNowBtn: document.getElementById('pollNowBtn'),

    backendUrlInput: document.getElementById('backendUrlInput'),
    deviceUidInput: document.getElementById('deviceUidInput'),
    deviceTokenInput: document.getElementById('deviceTokenInput'),
    toggleTokenBtn: document.getElementById('toggleTokenBtn'),
    ratedPowerInput: document.getElementById('ratedPowerInput'),
    telemetryIntervalInput: document.getElementById('telemetryIntervalInput'),
    pollIntervalInput: document.getElementById('pollIntervalInput'),

    pollCountdown: document.getElementById('pollCountdown'),
    telemetryCountdown: document.getElementById('telemetryCountdown'),
    heartbeatCountdown: document.getElementById('heartbeatCountdown'),
    packetCounter: document.getElementById('packetCounter'),

    activeScenarioBadge: document.getElementById('activeScenarioBadge'),
    presetButtons: document.querySelectorAll('.preset-btn[data-scenario]'),
    injectNegativeBtn: document.getElementById('injectNegativeBtn'),

    ch1Voltage: document.getElementById('ch1Voltage'),
    ch1Current: document.getElementById('ch1Current'),
    ch1Temp: document.getElementById('ch1Temp'),
    ch1Humidity: document.getElementById('ch1Humidity'),
    ch1Ldr: document.getElementById('ch1Ldr'),
    ch1VoltageOut: document.getElementById('ch1VoltageOut'),
    ch1CurrentOut: document.getElementById('ch1CurrentOut'),
    ch1PowerOut: document.getElementById('ch1PowerOut'),
    ch1LdrOut: document.getElementById('ch1LdrOut'),
    ch1VLabel: document.getElementById('ch1VLabel'),
    ch1ILabel: document.getElementById('ch1ILabel'),
    ch1TLabel: document.getElementById('ch1TLabel'),
    ch1HLabel: document.getElementById('ch1HLabel'),
    ch1LdrLabel: document.getElementById('ch1LdrLabel'),

    ch2Voltage: document.getElementById('ch2Voltage'),
    ch2Current: document.getElementById('ch2Current'),
    ch2Temp: document.getElementById('ch2Temp'),
    ch2Humidity: document.getElementById('ch2Humidity'),
    ch2Ldr: document.getElementById('ch2Ldr'),
    ch2VoltageOut: document.getElementById('ch2VoltageOut'),
    ch2CurrentOut: document.getElementById('ch2CurrentOut'),
    ch2PowerOut: document.getElementById('ch2PowerOut'),
    ch2LdrOut: document.getElementById('ch2LdrOut'),
    ch2VLabel: document.getElementById('ch2VLabel'),
    ch2ILabel: document.getElementById('ch2ILabel'),
    ch2TLabel: document.getElementById('ch2TLabel'),
    ch2HLabel: document.getElementById('ch2HLabel'),
    ch2LdrLabel: document.getElementById('ch2LdrLabel'),

    relay2Box: document.getElementById('relay2Box'),
    relay2StateText: document.getElementById('relay2StateText'),
    forceFailAckCheckbox: document.getElementById('forceFailAckCheckbox'),
    localRelay2ToggleBtn: document.getElementById('localRelay2ToggleBtn'),

    cmdTableBody: document.getElementById('cmdTableBody'),
    clearCmdsBtn: document.getElementById('clearCmdsBtn'),
    serialConsole: document.getElementById('serialConsole'),
    clearConsoleBtn: document.getElementById('clearConsoleBtn'),
    noiseCheckbox: document.getElementById('noiseCheckbox'),
  };

  const state = {
    poweredOn: false,
    relay2On: true,
    scenario: 'healthy',
    packetCount: 0,
    waveTick: 0,
    lastPollMs: 0,
    lastTelemetryMs: 0,
    lastHeartbeatMs: 0,
    tickInFlight: false,
    commands: [],
    loopTimerId: null,
  };

  function loadSavedConfig() {
    try {
      const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || '{}');
      if (saved.backendUrl) els.backendUrlInput.value = saved.backendUrl;
      if (saved.deviceUid) els.deviceUidInput.value = saved.deviceUid;
      if (saved.deviceToken) els.deviceTokenInput.value = saved.deviceToken;
      if (saved.ratedPower) els.ratedPowerInput.value = saved.ratedPower;
      if (saved.telemetryInterval) els.telemetryIntervalInput.value = saved.telemetryInterval;
      if (saved.pollInterval) els.pollIntervalInput.value = saved.pollInterval;
    } catch (_) {
      // ignore storage parse failures
    }
  }

  function saveConfig() {
    try {
      localStorage.setItem(
        STORAGE_KEY,
        JSON.stringify({
          backendUrl: els.backendUrlInput.value.trim(),
          deviceUid: els.deviceUidInput.value.trim(),
          deviceToken: els.deviceTokenInput.value.trim(),
          ratedPower: els.ratedPowerInput.value,
          telemetryInterval: els.telemetryIntervalInput.value,
          pollInterval: els.pollIntervalInput.value,
        })
      );
    } catch (_) {
      // ignore storage errors
    }
  }

  function logSerial(message, level = 'info') {
    const now = new Date();
    const ts = now.toTimeString().split(' ')[0];
    const line = document.createElement('div');
    line.className = 'log-line';

    const timeSpan = document.createElement('span');
    timeSpan.className = 'log-time';
    timeSpan.textContent = `[${ts}]`;

    const msgSpan = document.createElement('span');
    msgSpan.className = `log-${level}`;
    msgSpan.textContent = message;

    line.appendChild(timeSpan);
    line.appendChild(msgSpan);
    els.serialConsole.appendChild(line);

    while (els.serialConsole.children.length > 250) {
      els.serialConsole.removeChild(els.serialConsole.firstChild);
    }
    els.serialConsole.scrollTop = els.serialConsole.scrollHeight;
  }

  function setLinkStatus(kind, text) {
    els.linkStatusPill.className = `status-pill status-${kind}`;
    els.linkStatusText.textContent = text;
  }

  function updateRelay2UI() {
    if (state.relay2On) {
      els.relay2Box.className = 'relay-box relay-on';
      els.relay2StateText.textContent = 'ON • CIRCUIT CLOSED';
    } else {
      els.relay2Box.className = 'relay-box relay-off';
      els.relay2StateText.textContent = 'OFF • OPEN CIRCUIT';
    }
    updateChannelReadouts();
  }

  function getChannelValues(ch, withNoise = false) {
    const vRaw = parseFloat(ch === 1 ? els.ch1Voltage.value : els.ch2Voltage.value) || 0;
    const iRaw = parseFloat(ch === 1 ? els.ch1Current.value : els.ch2Current.value) || 0;
    const tRaw = parseFloat(ch === 1 ? els.ch1Temp.value : els.ch2Temp.value) || 0;
    const hRaw = parseFloat(ch === 1 ? els.ch1Humidity.value : els.ch2Humidity.value) || 0;
    const ldrRaw = parseFloat(ch === 1 ? els.ch1Ldr.value : els.ch2Ldr.value) || 0;

    let voltage = vRaw;
    let current = iRaw;
    let temp = tRaw;
    let humidity = hRaw;
    let ldr = ldrRaw;

    if (withNoise && els.noiseCheckbox.checked) {
      const j = () => (Math.random() - 0.5) * 2;
      voltage = Math.max(0, voltage + j() * 0.15);
      current = Math.max(0, current + j() * 0.05);
      temp = temp + j() * 0.25;
      humidity = Math.min(100, Math.max(0, humidity + j() * 0.8));
      ldr = Math.min(65535, Math.max(0, ldr + j() * 600));
    }

    // Physical Relay 2 behavior: when OFF, CH2 is open circuit (Voc ~21.1V, I=0, P=0)
    if (ch === 2 && !state.relay2On) {
      voltage = vRaw > 1 ? 21.1 + (withNoise ? (Math.random() - 0.5) * 0.15 : 0) : 0;
      current = 0;
    }

    const power = voltage * current;

    return {
      voltage: Number(voltage.toFixed(3)),
      current: Number(current.toFixed(3)),
      power: Number(power.toFixed(3)),
      temperature: Number(temp.toFixed(2)),
      humidity: Number(humidity.toFixed(2)),
      light_intensity: Number(ldr.toFixed(1)),
    };
  }

  function updateChannelReadouts() {
    const c1 = getChannelValues(1, false);
    els.ch1VLabel.textContent = `${Number(els.ch1Voltage.value).toFixed(1)} V`;
    els.ch1ILabel.textContent = `${Number(els.ch1Current.value).toFixed(2)} A`;
    els.ch1TLabel.textContent = `${Number(els.ch1Temp.value).toFixed(1)} °C`;
    els.ch1HLabel.textContent = `${Number(els.ch1Humidity.value).toFixed(0)} %`;
    els.ch1LdrLabel.textContent = `${Math.round(Number(els.ch1Ldr.value))}`;

    els.ch1VoltageOut.textContent = `${c1.voltage.toFixed(2)} V`;
    els.ch1CurrentOut.textContent = `${c1.current.toFixed(2)} A`;
    els.ch1PowerOut.textContent = `${c1.power.toFixed(2)} W`;
    els.ch1LdrOut.textContent = `${Math.round(c1.light_intensity)}`;

    const c2 = getChannelValues(2, false);
    els.ch2VLabel.textContent = `${Number(els.ch2Voltage.value).toFixed(1)} V`;
    els.ch2ILabel.textContent = `${Number(els.ch2Current.value).toFixed(2)} A`;
    els.ch2TLabel.textContent = `${Number(els.ch2Temp.value).toFixed(1)} °C`;
    els.ch2HLabel.textContent = `${Number(els.ch2Humidity.value).toFixed(0)} %`;
    els.ch2LdrLabel.textContent = `${Math.round(Number(els.ch2Ldr.value))}`;

    els.ch2VoltageOut.textContent = `${c2.voltage.toFixed(2)} V`;
    els.ch2CurrentOut.textContent = `${c2.current.toFixed(2)} A`;
    els.ch2PowerOut.textContent = `${c2.power.toFixed(2)} W`;
    els.ch2LdrOut.textContent = `${Math.round(c2.light_intensity)}`;
  }

  function applyScenario(scenario) {
    state.scenario = scenario;
    els.presetButtons.forEach((b) => {
      b.classList.toggle('active', b.dataset.scenario === scenario);
    });
    const labels = {
      healthy: 'HEALTHY SUN',
      shading: 'CH2 LOCAL SHADING',
      thermal: 'THERMAL STRESS (45°C)',
      underperforming: 'CH2 UNEXPLAINED DROP',
      night: 'NIGHT / ZERO SOLAR',
      fluctuating: 'FLUCTUATING CLOUDS',
    };
    els.activeScenarioBadge.textContent = `ACTIVE: ${labels[scenario] || scenario.toUpperCase()}`;

    const rated = Math.max(5, parseFloat(els.ratedPowerInput.value) || 50);
    const nomV = 18.2;
    const nomI = Math.min(6, (rated * 0.92) / nomV);

    if (scenario === 'healthy') {
      setSliders(1, nomV, nomI, 29.5, 48, 46000);
      setSliders(2, nomV, nomI, 29.5, 48, 46000);
    } else if (scenario === 'shading') {
      setSliders(1, nomV, nomI, 29.5, 48, 46000);
      setSliders(2, 16.4, nomI * 0.25, 29.0, 50, 16500);
    } else if (scenario === 'thermal') {
      setSliders(1, 16.5, nomI * 0.45, 45.0, 35, 47000);
      setSliders(2, 16.5, nomI * 0.45, 45.5, 35, 47000);
    } else if (scenario === 'underperforming') {
      setSliders(1, nomV, nomI, 29.5, 48, 46000);
      setSliders(2, 17.0, nomI * 0.28, 29.5, 48, 45800);
    } else if (scenario === 'night') {
      setSliders(1, 0.2, 0.0, 21.0, 68, 1200);
      setSliders(2, 0.2, 0.0, 21.0, 68, 1200);
    } else if (scenario === 'fluctuating') {
      tickFluctuatingWave();
    }

    updateChannelReadouts();
    logSerial(`Scenario switched -> ${labels[scenario] || scenario}`, 'warn');
  }

  function setSliders(ch, v, i, t, h, ldr) {
    if (ch === 1) {
      els.ch1Voltage.value = v.toFixed(1);
      els.ch1Current.value = i.toFixed(2);
      els.ch1Temp.value = t.toFixed(1);
      els.ch1Humidity.value = h.toFixed(0);
      els.ch1Ldr.value = Math.round(ldr);
    } else {
      els.ch2Voltage.value = v.toFixed(1);
      els.ch2Current.value = i.toFixed(2);
      els.ch2Temp.value = t.toFixed(1);
      els.ch2Humidity.value = h.toFixed(0);
      els.ch2Ldr.value = Math.round(ldr);
    }
  }

  function tickFluctuatingWave() {
    state.waveTick += 1;
    const rated = Math.max(5, parseFloat(els.ratedPowerInput.value) || 50);
    const wave = 0.55 + 0.40 * Math.sin(state.waveTick * 0.5);
    const nomV = 18.0;
    const cur = Math.min(6, (rated * wave) / nomV);
    const ldr = 22000 + 26000 * wave;
    setSliders(1, nomV, cur, 30.0, 48, ldr);
    setSliders(2, nomV, cur * 0.96, 30.2, 48, ldr * 0.97);
    updateChannelReadouts();
  }

  async function apiRequest(method, path, payload = null) {
    const targetBackend = els.backendUrlInput.value.trim() || 'http://127.0.0.1:8000';
    const token = els.deviceTokenInput.value.trim();

    const headers = {
      'Content-Type': 'application/json',
      'X-Device-Token': token,
      'X-Target-Backend': targetBackend,
    };

    const opts = { method, headers };
    if (payload !== null) {
      opts.body = JSON.stringify(payload);
    }

    const res = await fetch(`/api/v1${path}`, opts);
    const data = await res.json().catch(() => ({}));
    return { status: res.status, ok: res.ok, data };
  }

  function renderCommandsTable() {
    if (state.commands.length === 0) {
      els.cmdTableBody.innerHTML =
        '<tr><td colspan="5" class="empty-cell">Waiting for commands from PanelIQ Hardware Control...</td></tr>';
      return;
    }

    els.cmdTableBody.innerHTML = state.commands
      .slice(0, 30)
      .map((cmd) => {
        const badgeClass = cmd.ackStatus === 'ACKNOWLEDGED' ? 'badge-ok' : 'badge-fail';
        return `
          <tr>
            <td>#${cmd.id}</td>
            <td>CH${cmd.channel}</td>
            <td>${cmd.action}</td>
            <td><span class="badge ${badgeClass}">${cmd.ackStatus}</span></td>
            <td>${cmd.time}</td>
          </tr>
        `;
      })
      .join('');
  }

  async function sendHeartbeat() {
    try {
      const res = await apiRequest('POST', '/iot/heartbeat');
      if (res.ok) {
        setLinkStatus('online', 'ONLINE');
        logSerial(`POST /iot/heartbeat -> HTTP ${res.status} (${res.data.message || 'OK'})`, 'ok');
      } else {
        setLinkStatus('error', `HTTP ${res.status}`);
        logSerial(`POST /iot/heartbeat -> HTTP ${res.status}: ${res.data.detail || 'Failed'}`, 'err');
      }
    } catch (err) {
      setLinkStatus('error', 'NET ERROR');
      logSerial(`HEARTBEAT ERROR: ${err.message}`, 'err');
    }
  }

  async function ackCommand(cmdId, ackStatus, errorMessage = null) {
    const payload = { status: ackStatus };
    if (ackStatus === 'FAILED' && errorMessage) {
      payload.error_message = errorMessage;
    }
    const uid = encodeURIComponent(els.deviceUidInput.value.trim() || 'PICO-W-01');
    const res = await apiRequest('POST', `/iot/devices/${uid}/commands/${cmdId}/ack`, payload);
    if (res.ok) {
      logSerial(`POST .../commands/${cmdId}/ack (${ackStatus}) -> HTTP ${res.status}`, 'ok');
    } else {
      logSerial(
        `ACK FAILED for #${cmdId} -> HTTP ${res.status}: ${res.data.detail || 'Error'}`,
        'err'
      );
    }
  }

  async function pollCommands() {
    const uid = encodeURIComponent(els.deviceUidInput.value.trim() || 'PICO-W-01');
    try {
      const res = await apiRequest('GET', `/iot/devices/${uid}/commands?status=PENDING`);
      if (!res.ok) {
        setLinkStatus('error', `HTTP ${res.status}`);
        logSerial(`CMD POLL FAILED -> HTTP ${res.status}: ${res.data.detail || 'Error'}`, 'err');
        return;
      }
      setLinkStatus('online', 'ONLINE');

      const cmds = Array.isArray(res.data) ? res.data : [];
      if (cmds.length === 0) return;

      logSerial(`CMD POLL -> ${cmds.length} pending command(s) received`, 'warn');

      for (const cmd of cmds) {
        const cmdId = cmd.id;
        const channel = cmd.panel_id;
        const action = cmd.command;
        const timeStr = new Date().toTimeString().split(' ')[0];

        if (channel !== 2) {
          logSerial(`SAFETY LOCK: Rejected command #${cmdId} targeting CH${channel}`, 'err');
          await ackCommand(cmdId, 'FAILED', 'Only CH2 / Relay 2 is remotely controllable.');
          state.commands.unshift({
            id: cmdId,
            channel,
            action,
            ackStatus: 'FAILED',
            time: timeStr,
          });
          continue;
        }

        if (els.forceFailAckCheckbox.checked) {
          logSerial(`SIMULATED FAULT: Relay 2 jammed, acknowledging #${cmdId} as FAILED`, 'err');
          await ackCommand(cmdId, 'FAILED', 'Simulated relay hardware fault.');
          state.commands.unshift({
            id: cmdId,
            channel,
            action,
            ackStatus: 'FAILED',
            time: timeStr,
          });
          continue;
        }

        if (action === 'RELAY_ON') {
          state.relay2On = true;
          updateRelay2UI();
          logSerial(`RELAY 2 (GP15) -> ON (Command #${cmdId})`, 'ok');
          await ackCommand(cmdId, 'ACKNOWLEDGED');
          state.commands.unshift({
            id: cmdId,
            channel,
            action,
            ackStatus: 'ACKNOWLEDGED',
            time: timeStr,
          });
        } else if (action === 'RELAY_OFF') {
          state.relay2On = false;
          updateRelay2UI();
          logSerial(`RELAY 2 (GP15) -> OFF (Command #${cmdId})`, 'warn');
          await ackCommand(cmdId, 'ACKNOWLEDGED');
          state.commands.unshift({
            id: cmdId,
            channel,
            action,
            ackStatus: 'ACKNOWLEDGED',
            time: timeStr,
          });
        } else {
          logSerial(`UNKNOWN COMMAND: ${action}`, 'err');
          await ackCommand(cmdId, 'FAILED', 'Unsupported relay command.');
          state.commands.unshift({
            id: cmdId,
            channel,
            action,
            ackStatus: 'FAILED',
            time: timeStr,
          });
        }
      }

      renderCommandsTable();
    } catch (err) {
      setLinkStatus('error', 'NET ERROR');
      logSerial(`CMD POLL ERROR: ${err.message}`, 'err');
    }
  }

  async function sendTelemetryCycle() {
    if (state.scenario === 'fluctuating') {
      tickFluctuatingWave();
    }

    const deviceUid = els.deviceUidInput.value.trim() || 'PICO-W-01';
    const ts = new Date().toISOString().replace(/\.\d{3}Z$/, 'Z');

    for (const ch of [1, 2]) {
      const m = getChannelValues(ch, true);
      const payload = {
        device_id: deviceUid,
        channel_number: ch,
        voltage: m.voltage,
        current: m.current,
        power: m.power,
        temperature: m.temperature,
        humidity: m.humidity,
        light_intensity: m.light_intensity,
        timestamp: ts,
      };

      try {
        const res = await apiRequest('POST', '/iot/readings', payload);
        if (res.ok) {
          state.packetCount += 1;
          els.packetCounter.textContent = String(state.packetCount);
          setLinkStatus('online', 'ONLINE');
          logSerial(
            `CH${ch} POST /iot/readings -> HTTP ${res.status} | V=${m.voltage}V I=${m.current}A P=${m.power}W T=${m.temperature}C LDR=${m.light_intensity}`,
            'ok'
          );
        } else {
          setLinkStatus('error', `HTTP ${res.status}`);
          logSerial(
            `CH${ch} TELEMETRY REJECTED -> HTTP ${res.status}: ${JSON.stringify(res.data.detail || res.data)}`,
            'err'
          );
        }
      } catch (err) {
        setLinkStatus('error', 'NET ERROR');
        logSerial(`CH${ch} TELEMETRY ERROR: ${err.message}`, 'err');
      }
    }
  }

  async function injectInvalidReading() {
    const deviceUid = els.deviceUidInput.value.trim() || 'PICO-W-01';
    const payload = {
      device_id: deviceUid,
      channel_number: 1,
      voltage: -5.0,
      current: 1.2,
      power: 0.0,
      temperature: 29.0,
      humidity: 50.0,
      light_intensity: 40000,
      timestamp: new Date().toISOString().replace(/\.\d{3}Z$/, 'Z'),
    };
    logSerial('Injecting negative voltage (-5.0V) to test Pydantic 422 rejection...', 'warn');
    try {
      const res = await apiRequest('POST', '/iot/readings', payload);
      logSerial(
        `Validation Test Response -> HTTP ${res.status}: ${JSON.stringify(res.data.detail || res.data)}`,
        res.status === 422 ? 'ok' : 'warn'
      );
    } catch (err) {
      logSerial(`Validation Test Error: ${err.message}`, 'err');
    }
  }

  function updateCountdowns(nowMs) {
    if (!state.poweredOn) {
      els.pollCountdown.textContent = 'PAUSED';
      els.telemetryCountdown.textContent = 'PAUSED';
      els.heartbeatCountdown.textContent = 'PAUSED';
      return;
    }

    const pollMs = Math.max(1000, (parseFloat(els.pollIntervalInput.value) || 2) * 1000);
    const telMs = Math.max(2000, (parseFloat(els.telemetryIntervalInput.value) || 10) * 1000);
    const hbMs = 30000;

    const rem = (last, interval) => Math.max(0, Math.ceil((interval - (nowMs - last)) / 1000));
    els.pollCountdown.textContent = `${rem(state.lastPollMs, pollMs)}s`;
    els.telemetryCountdown.textContent = `${rem(state.lastTelemetryMs, telMs)}s`;
    els.heartbeatCountdown.textContent = `${rem(state.lastHeartbeatMs, hbMs)}s`;
  }

  async function firmwareTick() {
    if (!state.poweredOn || state.tickInFlight) return;
    state.tickInFlight = true;
    try {
      const now = Date.now();
      const pollMs = Math.max(1000, (parseFloat(els.pollIntervalInput.value) || 2) * 1000);
      const telMs = Math.max(2000, (parseFloat(els.telemetryIntervalInput.value) || 10) * 1000);
      const hbMs = 30000;

      if (now - state.lastPollMs >= pollMs) {
        state.lastPollMs = now;
        await pollCommands();
      }
      if (now - state.lastTelemetryMs >= telMs) {
        state.lastTelemetryMs = now;
        await sendTelemetryCycle();
      }
      if (now - state.lastHeartbeatMs >= hbMs) {
        state.lastHeartbeatMs = now;
        await sendHeartbeat();
      }
      updateCountdowns(Date.now());
    } finally {
      state.tickInFlight = false;
    }
  }

  function togglePower() {
    state.poweredOn = !state.poweredOn;
    if (state.poweredOn) {
      els.togglePowerBtn.textContent = 'Power Off (Go Offline)';
      els.togglePowerBtn.classList.add('is-running');
      setLinkStatus('online', 'BOOTING...');
      logSerial('================================================', 'info');
      logSerial('PANELIQ PICO W FIRMWARE LOOP STARTED', 'ok');
      logSerial(`Device UID: ${els.deviceUidInput.value.trim()} | Relay 1: OFF(NC) | Relay 2: ${state.relay2On ? 'ON' : 'OFF'}`, 'info');

      state.lastPollMs = 0;
      state.lastTelemetryMs = 0;
      state.lastHeartbeatMs = 0;
      firmwareTick();
      state.loopTimerId = setInterval(firmwareTick, 500);
    } else {
      clearInterval(state.loopTimerId);
      state.loopTimerId = null;
      els.togglePowerBtn.textContent = 'Power On Firmware';
      els.togglePowerBtn.classList.remove('is-running');
      setLinkStatus('idle', 'OFFLINE / STANDBY');
      updateCountdowns(Date.now());
      logSerial('Pico W firmware loop paused (device will go offline after timeout).', 'warn');
    }
  }

  // Wire UI Events
  els.togglePowerBtn.addEventListener('click', togglePower);
  els.singleCycleBtn.addEventListener('click', async () => {
    logSerial('Running single hardware cycle...', 'info');
    await sendHeartbeat();
    await pollCommands();
    await sendTelemetryCycle();
  });
  els.heartbeatBtn.addEventListener('click', sendHeartbeat);
  els.pollNowBtn.addEventListener('click', pollCommands);
  els.injectNegativeBtn.addEventListener('click', injectInvalidReading);

  els.toggleTokenBtn.addEventListener('click', () => {
    const isPwd = els.deviceTokenInput.type === 'password';
    els.deviceTokenInput.type = isPwd ? 'text' : 'password';
    els.toggleTokenBtn.textContent = isPwd ? 'Hide' : 'Show';
  });

  els.localRelay2ToggleBtn.addEventListener('click', () => {
    state.relay2On = !state.relay2On;
    updateRelay2UI();
    logSerial(`Manual bench toggle: RELAY 2 -> ${state.relay2On ? 'ON' : 'OFF'}`, 'warn');
  });

  els.presetButtons.forEach((btn) => {
    btn.addEventListener('click', () => applyScenario(btn.dataset.scenario));
  });

  [
    els.ch1Voltage, els.ch1Current, els.ch1Temp, els.ch1Humidity, els.ch1Ldr,
    els.ch2Voltage, els.ch2Current, els.ch2Temp, els.ch2Humidity, els.ch2Ldr,
  ].forEach((input) => input.addEventListener('input', updateChannelReadouts));

  [
    els.backendUrlInput, els.deviceUidInput, els.deviceTokenInput,
    els.ratedPowerInput, els.telemetryIntervalInput, els.pollIntervalInput,
  ].forEach((input) => input.addEventListener('change', saveConfig));

  els.clearConsoleBtn.addEventListener('click', () => {
    els.serialConsole.innerHTML = '';
  });
  els.clearCmdsBtn.addEventListener('click', () => {
    state.commands = [];
    renderCommandsTable();
  });

  // Init
  loadSavedConfig();
  updateRelay2UI();
  updateCountdowns(Date.now());
  logSerial('Pico W Hardware Bench Twin initialized. Click "Power On Firmware" to begin.', 'info');
})();
