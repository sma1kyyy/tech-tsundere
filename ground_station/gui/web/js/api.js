/* ============================================================================
   TSUNDERE FLIGHT DECK · ground_station/gui/web/js/api.js
   Боевой HTTP API-клиент, реактивный Store и Auto-Heal менеджер MJPEG-потоков.
   100% совместимость с маршрутами ground_station/gui/server.py.
   ============================================================================ */

const LIVE_STATE_TIMEOUT_MS = 4500;
const DEFAULT_HTTP_TIMEOUT_MS = 20000;
const CONNECT_HTTP_TIMEOUT_MS = 65000;
const STITCH_HTTP_TIMEOUT_MS = 130000;
const DETECT_HTTP_TIMEOUT_MS = 310000;
const STREAM_HEAL_COOLDOWN_MS = 3500;
const TOAST_TTL_MS = 4500;
const MAX_TOASTS = 6;

const VALID_TOAST_LEVELS = new Set(['info', 'ok', 'warn', 'err']);

function normalizeToastLevel(level) {
  const raw = String(level || 'info').trim().toLowerCase();
  if (VALID_TOAST_LEVELS.has(raw)) return raw;
  if (raw === 'success') return 'ok';
  if (raw === 'warning') return 'warn';
  if (raw === 'error' || raw === 'danger') return 'err';
  return 'info';
}

function normalizeLedTuple(r, g, b) {
  let rv = r;
  let gv = g;
  let bv = b;
  if (typeof r === 'object' && r !== null) {
    rv = r.r;
    gv = r.g;
    bv = r.b;
  }
  const nr = Number(rv) || 0;
  const ng = Number(gv) || 0;
  const nb = Number(bv) || 0;
  const scale = Math.max(nr, ng, nb) > 1.0 ? 1 / 255 : 1;
  const clamp01 = (v) => Math.max(0, Math.min(1, Number((v * scale).toFixed(4))));
  return { r: clamp01(nr), g: clamp01(ng), b: clamp01(nb) };
}

async function httpJson(url, { method = 'GET', body = undefined, signal = undefined, timeoutMs = DEFAULT_HTTP_TIMEOUT_MS } = {}) {
  const controller = new AbortController();
  let timedOut = false;
  let externalAbortHandler = null;

  if (signal) {
    if (signal.aborted) {
      return { ok: false, _aborted: true, error: 'Запрос отменён' };
    }
    externalAbortHandler = () => controller.abort();
    signal.addEventListener('abort', externalAbortHandler, { once: true });
  }

  const timer = timeoutMs > 0
    ? setTimeout(() => {
        timedOut = true;
        controller.abort();
      }, timeoutMs)
    : null;

  try {
    const headers = { Accept: 'application/json' };
    const fetchOpts = {
      method,
      headers,
      cache: 'no-store',
      signal: controller.signal
    };

    if (body !== undefined && method !== 'GET' && method !== 'HEAD') {
      headers['Content-Type'] = 'application/json';
      fetchOpts.body = JSON.stringify(body);
    }

    const resp = await fetch(url, fetchOpts);
    const text = await resp.text();
    let data = {};
    if (text) {
      try {
        const parsed = JSON.parse(text);
        data = (parsed !== null && typeof parsed === 'object') ? parsed : { ok: resp.ok, value: parsed };
      } catch {
        data = { ok: resp.ok, error: text.slice(0, 240).trim() || `HTTP ${resp.status}` };
      }
    }

    if (!resp.ok) {
      if (data.ok === undefined) data.ok = false;
      if (!data.error) data.error = `HTTP ${resp.status}`;
    }
    Object.defineProperty(data, '_status', {
      value: resp.status,
      enumerable: false,
      configurable: true
    });
    return data;
  } catch (err) {
    const isAbort = Boolean(err && (err.name === 'AbortError' || controller.signal.aborted));
    return {
      ok: false,
      _networkError: !isAbort || timedOut,
      _aborted: isAbort && !timedOut,
      _timedOut: timedOut,
      error: timedOut
        ? `Превышен интервал ожидания (${Math.round(timeoutMs / 1000)} с)`
        : (isAbort ? 'Запрос прерван' : (err && err.message ? err.message : 'Сетевая ошибка связи со станцией'))
    };
  } finally {
    if (timer !== null) clearTimeout(timer);
    if (signal && externalAbortHandler) {
      signal.removeEventListener('abort', externalAbortHandler);
    }
  }
}

/* --------------------------------------------------------------------------
   Реактивный Store состояния наземной станции
   -------------------------------------------------------------------------- */

const _listeners = new Set();
const _toastTimers = new Map();
let _toastSeq = 0;

export const store = {
  state: {
    mode: 'offline', // 'direct' | 'relay' | 'simulator' | 'offline'
    host: '10.42.0.1',
    simEnabled: false,
    relayActive: false,
    relay: null,
    publicUrls: [],
    drone: null,
    vision: null,
    preflight: null,
    explorer: null,
    wifiCurrent: null,
    wifiNetworks: [],
    wifiScanning: false,
    runs: [],
    selectedRunId: '',
    selectedRunData: null,
    gsdData: null,
    liveSync3D: true,
    cameraViewMode: 'single', // 'single' | 'split' | 'pip'
    toasts: [],
    lastUpdated: 0
  },

  _pollTimer: null,
  _pollingActive: false,
  _liveInFlight: null,
  _liveAbortController: null,
  _wifiInFlight: null,
  _consecutiveStateFailures: 0,

  subscribe(listener) {
    if (typeof listener !== 'function') {
      return () => {};
    }
    _listeners.add(listener);
    return () => {
      _listeners.delete(listener);
    };
  },

  notify() {
    const snapshot = Array.from(_listeners);
    for (let i = 0; i < snapshot.length; i += 1) {
      try {
        snapshot[i](this.state);
      } catch (err) {
        console.error('[store.notify] Ошибка подписчика:', err);
      }
    }
  },

  patch(partial) {
    if (partial && typeof partial === 'object') {
      Object.assign(this.state, partial);
      this.notify();
    }
    return this.state;
  },

  dismissToast(toastId) {
    const timer = _toastTimers.get(toastId);
    if (timer) {
      clearTimeout(timer);
      _toastTimers.delete(toastId);
    }
    const prevLen = this.state.toasts.length;
    const next = this.state.toasts.filter((t) => t.id !== toastId);
    if (next.length !== prevLen) {
      this.state.toasts = next;
      this.notify();
    }
  },

  toast(msg, level = 'info') {
    const text = String(msg ?? '').trim();
    if (!text) return null;
    _toastSeq += 1;
    const id = `toast_${Date.now()}_${_toastSeq}`;
    const entry = {
      id,
      msg: text,
      level: normalizeToastLevel(level),
      ts: Date.now()
    };

    const trimmed = this.state.toasts.length >= MAX_TOASTS
      ? this.state.toasts.slice(this.state.toasts.length - MAX_TOASTS + 1)
      : this.state.toasts.slice();

    if (this.state.toasts.length >= MAX_TOASTS) {
      const evicted = this.state.toasts[0];
      if (evicted && _toastTimers.has(evicted.id)) {
        clearTimeout(_toastTimers.get(evicted.id));
        _toastTimers.delete(evicted.id);
      }
    }

    trimmed.push(entry);
    this.state.toasts = trimmed;
    this.notify();

    const timer = setTimeout(() => {
      _toastTimers.delete(id);
      this.dismissToast(id);
    }, TOAST_TTL_MS);
    _toastTimers.set(id, timer);
    return id;
  },

  startPolling(intervalMs = 950) {
    this.stopPolling();
    const period = Math.max(250, Number(intervalMs) || 950);
    this._pollingActive = true;
    this.refreshState();
    this._pollTimer = setInterval(() => {
      if (!this._pollingActive) return;
      this.refreshState();
    }, period);
  },

  stopPolling() {
    this._pollingActive = false;
    if (this._pollTimer !== null) {
      clearInterval(this._pollTimer);
      this._pollTimer = null;
    }
    if (this._liveAbortController) {
      this._liveAbortController.abort();
      this._liveAbortController = null;
    }
    this._liveInFlight = null;
  },

  refreshState() {
    if (this._liveInFlight) {
      return this._liveInFlight;
    }

    const controller = new AbortController();
    this._liveAbortController = controller;

    const promise = (async () => {
      try {
        const data = await Api.getLiveState({ signal: controller.signal });
        if (!data || data._aborted) {
          return null;
        }
        if (data._networkError || typeof data.mode !== 'string') {
          this._consecutiveStateFailures += 1;
          if (this._consecutiveStateFailures >= 2 && this.state.mode !== 'offline') {
            this.state.mode = 'offline';
            this.state.simEnabled = false;
            this.state.relayActive = false;
            this.state.drone = null;
            this.state.lastUpdated = Date.now();
            this.notify();
          }
          return null;
        }

        this._consecutiveStateFailures = 0;
        const pubUrls = Array.isArray(data.public_urls)
          ? data.public_urls
          : (data.public_url ? [String(data.public_url)] : []);

        this.state.mode = data.mode || 'offline';
        this.state.host = data.host || this.state.host || '10.42.0.1';
        this.state.simEnabled = Boolean(data.sim_enabled ?? (data.sim && data.sim.enabled));
        this.state.relayActive = Boolean(data.relay_active ?? (data.relay && data.relay.receiving));
        this.state.relay = data.relay || null;
        this.state.publicUrls = pubUrls;
        this.state.drone = data.drone || null;
        this.state.vision = data.vision || null;
        this.state.preflight = data.preflight || null;
        this.state.explorer = data.explorer || null;
        this.state.lastUpdated = Date.now();

        this.notify();
        return data;
      } finally {
        if (this._liveAbortController === controller) {
          this._liveAbortController = null;
        }
        if (this._liveInFlight === promise) {
          this._liveInFlight = null;
        }
      }
    })();

    this._liveInFlight = promise;
    return promise;
  },

  async refreshWifi(force = false) {
    if (this._wifiInFlight && !force) {
      return this._wifiInFlight;
    }

    this.patch({ wifiScanning: true });

    const task = (async () => {
      try {
        const [curRes, scanRes] = await Promise.all([
          Api.getWifiCurrent(),
          Api.scanWifi(Boolean(force))
        ]);

        const nextPatch = { wifiScanning: false };
        if (curRes && !curRes._networkError && !curRes._aborted) {
          nextPatch.wifiCurrent = curRes;
          if (Array.isArray(curRes.public_urls) && curRes.public_urls.length > 0 && this.state.publicUrls.length === 0) {
            nextPatch.publicUrls = curRes.public_urls;
          }
        }
        if (scanRes && Array.isArray(scanRes.networks)) {
          nextPatch.wifiNetworks = scanRes.networks;
        }
        this.patch(nextPatch);
        return {
          current: this.state.wifiCurrent,
          networks: this.state.wifiNetworks
        };
      } catch {
        this.patch({ wifiScanning: false });
        return {
          current: this.state.wifiCurrent,
          networks: this.state.wifiNetworks
        };
      } finally {
        if (this._wifiInFlight === task) {
          this._wifiInFlight = null;
        }
      }
    })();

    this._wifiInFlight = task;
    return task;
  },

  async refreshRuns() {
    const res = await Api.listRuns();
    if (res && Array.isArray(res.runs)) {
      this.state.runs = res.runs;
      this.notify();
    }
    return this.state.runs;
  },

  async selectRun(runId) {
    const cleanId = String(runId ?? '').trim();
    if (!cleanId) {
      this.patch({ selectedRunId: '', selectedRunData: null });
      return null;
    }

    this.patch({ selectedRunId: cleanId });
    const data = await Api.getRun(cleanId);
    if (this.state.selectedRunId !== cleanId) {
      return null;
    }

    const valid = (data && !data._networkError && !data._aborted && !data.error && data.ok !== false)
      ? data
      : null;
    this.patch({ selectedRunData: valid });
    return valid;
  }
};

/* --------------------------------------------------------------------------
   Auto-Heal MJPEG Stream Manager (без утечек HTTP-сокетов и без моргания)
   -------------------------------------------------------------------------- */

const _activeStreams = new Map();

function getStreamBaseUrl(kind) {
  return kind === 'opt' ? '/stream/opt' : '/stream/main';
}

function isBackendStreamLive(kind, st) {
  if (!st) return false;
  if (st.simEnabled) return true;
  const v = st.vision;
  if (!v) return false;
  if (kind === 'opt') {
    return Boolean(v.opt_connected || v.opt_stream_connected || (st.drone && st.drone.opt_camera_ok));
  }
  return Boolean(v.main_connected || v.stream_connected || (st.drone && st.drone.camera_ok));
}

function syncFeedContainerClass(imgEl, isHealthy) {
  if (!imgEl || typeof imgEl.closest !== 'function') return;
  const feedEl = imgEl.closest('.feed, .cam-feed, .hud-feed');
  if (feedEl) {
    feedEl.classList.toggle('dead', !isHealthy);
    feedEl.classList.toggle('live', Boolean(isHealthy));
  }
}

function connectStreamEntry(entry, now = Date.now()) {
  entry.lastConnectTs = now;
  entry.failed = false;
  entry.imgEl.dataset.streamKind = entry.kind;
  entry.imgEl.src = `${entry.baseUrl}?t=${now}${location.protocol === 'https:' ? '&compact=1' : ''}`;
}

function evaluateStreamsOnStoreUpdate(st) {
  if (_activeStreams.size === 0) return;
  const now = Date.now();

  for (const [imgEl, entry] of Array.from(_activeStreams.entries())) {
    if (imgEl.isConnected) {
      entry.wasMounted = true;
    } else if (entry.wasMounted) {
      // Элемент был удалён из DOM без ручного detach — освобождаем сокет
      Api.detachMjpegStream(imgEl);
      continue;
    }

    const backendLive = isBackendStreamLive(entry.kind, st);
    const transitionedToLive = !entry.prevBackendLive && backendLive;
    entry.prevBackendLive = backendLive;

    const frameMissing = imgEl.naturalWidth === 0;
    const needsHeal = backendLive && (entry.failed || frameMissing || transitionedToLive);

    if (needsHeal && (now - entry.lastConnectTs) >= STREAM_HEAL_COOLDOWN_MS) {
      connectStreamEntry(entry, now);
    }

    syncFeedContainerClass(imgEl, !entry.failed && imgEl.naturalWidth > 0 && backendLive);
  }
}

store.subscribe(evaluateStreamsOnStoreUpdate);

/* --------------------------------------------------------------------------
   Боевой API-клиент станции (ground_station/gui/server.py)
   -------------------------------------------------------------------------- */

export const Api = {
  exportGeoJsonUrl: '/api/vision/export.geojson',
  exportCsvUrl: '/api/vision/export.csv',

  getLiveState(opts = {}) {
    return httpJson('/api/live/state', {
      method: 'GET',
      signal: opts.signal,
      timeoutMs: opts.timeoutMs || LIVE_STATE_TIMEOUT_MS
    });
  },

  getHealth() {
    return httpJson('/api/health', { method: 'GET', timeoutMs: 6000 });
  },

  getWifiCurrent() {
    return httpJson('/api/wifi/current', { method: 'GET', timeoutMs: 12000 });
  },

  scanWifi(force = true) {
    const path = force ? '/api/wifi/scan?force=1' : '/api/wifi/scan';
    return httpJson(path, { method: 'GET', timeoutMs: 25000 });
  },

  connectWifi(ssid, password = '') {
    let targetSsid = ssid;
    let targetPass = password;
    if (typeof ssid === 'object' && ssid !== null) {
      targetSsid = ssid.ssid;
      targetPass = ssid.password ?? '';
    }
    return httpJson('/api/wifi/connect', {
      method: 'POST',
      body: {
        ssid: String(targetSsid || '').trim(),
        password: String(targetPass || '')
      },
      timeoutMs: CONNECT_HTTP_TIMEOUT_MS
    });
  },

  connectDrone(host = '10.42.0.1', ssh_user = 'pioneermini', ssh_pass = 'geoscan123') {
    let payload;
    if (typeof host === 'object' && host !== null) {
      payload = {
        host: String(host.host || '10.42.0.1').trim(),
        ssh_user: String(host.ssh_user || 'pioneermini').trim(),
        ssh_pass: String(host.ssh_pass ?? 'geoscan123')
      };
    } else {
      payload = {
        host: String(host || '10.42.0.1').trim(),
        ssh_user: String(ssh_user || 'pioneermini').trim(),
        ssh_pass: String(ssh_pass ?? 'geoscan123')
      };
    }
    return httpJson('/api/drone/connect', {
      method: 'POST',
      body: payload,
      timeoutMs: CONNECT_HTTP_TIMEOUT_MS
    });
  },

  quickReconnect(ssid = '', wifi_pass = 'geoscan123', ssh_pass = 'geoscan123') {
    let payload;
    if (typeof ssid === 'object' && ssid !== null) {
      payload = {
        ssid: String(ssid.ssid || '').trim(),
        wifi_pass: String(ssid.wifi_pass || 'geoscan123'),
        ssh_pass: String(ssid.ssh_pass || 'geoscan123')
      };
    } else {
      payload = {
        ssid: String(ssid || '').trim(),
        wifi_pass: String(wifi_pass ?? ''),
        ssh_pass: String(ssh_pass || 'geoscan123')
      };
    }
    return httpJson('/api/drone/quick_reconnect', {
      method: 'POST',
      body: payload,
      timeoutMs: CONNECT_HTTP_TIMEOUT_MS
    });
  },

  toggleSim(enabled) {
    const flag = (typeof enabled === 'object' && enabled !== null)
      ? Boolean(enabled.enabled)
      : Boolean(enabled);
    return httpJson('/api/sim/toggle', {
      method: 'POST',
      body: { enabled: flag }
    });
  },

  configureRelay(enabled, server_url = '') {
    let payload;
    if (typeof enabled === 'object' && enabled !== null) {
      payload = {
        enabled: Boolean(enabled.enabled),
        server_url: String(enabled.server_url || '').trim()
      };
    } else {
      payload = {
        enabled: Boolean(enabled),
        server_url: String(server_url || '').trim()
      };
    }
    return httpJson('/api/relay/client', {
      method: 'POST',
      body: payload
    });
  },

  setLed(r, g, b) {
    return httpJson('/api/drone/led', {
      method: 'POST',
      body: normalizeLedTuple(r, g, b)
    });
  },

  setGimbal(angle) {
    const raw = (typeof angle === 'object' && angle !== null) ? angle.angle : angle;
    const deg = Math.round(Number(raw));
    return httpJson('/api/drone/gimbal', {
      method: 'POST',
      body: { angle: Number.isFinite(deg) ? Math.max(-80, Math.min(30, deg)) : 10 }
    });
  },

  sweepGimbal() {
    return httpJson('/api/drone/gimbal/sweep', {
      method: 'POST',
      body: {},
      timeoutMs: 25000
    });
  },

  setStartPoint(fwd, right) {
    let f = fwd;
    let r = right;
    if (typeof fwd === 'object' && fwd !== null) {
      const src = fwd.start_pos && typeof fwd.start_pos === 'object' ? fwd.start_pos : fwd;
      f = src.fwd ?? src.y ?? 0;
      r = src.right ?? src.x ?? 0;
    }
    return httpJson('/api/drone/flight/start_point', {
      method: 'POST',
      body: {
        start_pos: {
          fwd: Number(f) || 0,
          right: Number(r) || 0
        }
      }
    });
  },

  takeoff(altitude_m = 1.25, start_pos = null) {
    let alt = altitude_m;
    let sp = start_pos;
    if (typeof altitude_m === 'object' && altitude_m !== null) {
      alt = altitude_m.altitude_m ?? 1.25;
      sp = altitude_m.start_pos ?? null;
    }
    const body = { altitude_m: Number(alt) || 1.25 };
    if (sp && typeof sp === 'object') {
      body.start_pos = sp;
    }
    return httpJson('/api/drone/flight/takeoff', {
      method: 'POST',
      body,
      timeoutMs: 30000
    });
  },

  nudge({ fwd_m = 0, right_m = 0, up_m = 0, yaw_deg = 0 } = {}) {
    return httpJson('/api/drone/flight/nudge', {
      method: 'POST',
      body: {
        fwd_m: Number(fwd_m) || 0,
        right_m: Number(right_m) || 0,
        up_m: Number(up_m) || 0,
        yaw_deg: Number(yaw_deg) || 0
      }
    });
  },

  obstacleBrake(reason = 'Остановка оператором HUD') {
    const text = (typeof reason === 'object' && reason !== null)
      ? String(reason.reason || 'Остановка оператором HUD')
      : String(reason || 'Остановка оператором HUD');
    return httpJson('/api/drone/flight/obstacle_brake', {
      method: 'POST',
      body: { reason: text }
    });
  },

  startMission({ zones, altitude_m, hover_s, gimbal_deg, start_pos, nose_first = true } = {}) {
    const body = { nose_first: Boolean(nose_first) };
    if (Array.isArray(zones)) body.zones = zones;
    if (altitude_m !== undefined && altitude_m !== null) body.altitude_m = Number(altitude_m);
    if (hover_s !== undefined && hover_s !== null) body.hover_s = Number(hover_s);
    if (gimbal_deg !== undefined && gimbal_deg !== null) body.gimbal_deg = Number(gimbal_deg);
    if (start_pos && typeof start_pos === 'object') body.start_pos = start_pos;
    return httpJson('/api/drone/mission/start', {
      method: 'POST',
      body,
      timeoutMs: 30000
    });
  },

  stopMission() {
    return httpJson('/api/drone/mission/stop', {
      method: 'POST',
      body: {},
      timeoutMs: 30000
    });
  },

  startVisionExplore(opts = {}) {
    return httpJson('/api/explore/start', {
      method: 'POST',
      body: opts,
      timeoutMs: 15000
    });
  },

  stopVisionExplore() {
    return httpJson('/api/explore/stop', {
      method: 'POST',
      body: {}
    });
  },

  getExploreStatus() {
    return httpJson('/api/explore/status');
  },

  configureVision(cfg = {}) {
    return httpJson('/api/vision/config', {
      method: 'POST',
      body: cfg && typeof cfg === 'object' ? cfg : {}
    });
  },

  pinDetection(camera = 'auto') {
    const cam = (typeof camera === 'object' && camera !== null)
      ? String(camera.camera || 'auto')
      : String(camera || 'auto');
    return httpJson('/api/vision/pin', {
      method: 'POST',
      body: { camera: cam }
    });
  },

  clearMap() {
    return httpJson('/api/vision/clear', {
      method: 'POST',
      body: {}
    });
  },

  async calcGsd(altitude_m = 1.5, gimbal_deg = -80) {
    let alt = altitude_m;
    let gim = gimbal_deg;
    if (typeof altitude_m === 'object' && altitude_m !== null) {
      alt = altitude_m.altitude_m ?? 1.5;
      gim = altitude_m.gimbal_deg ?? -80;
    }
    const res = await httpJson('/api/calibration/gsd', {
      method: 'POST',
      body: {
        altitude_m: Number(alt) || 1.5,
        gimbal_deg: Number.isFinite(Number(gim)) ? Number(gim) : -80
      }
    });
    if (res && res.ok !== false && !res._networkError && !res._aborted) {
      store.patch({ gsdData: res });
    }
    return res;
  },

  listRuns() {
    return httpJson('/api/runs', { method: 'GET' });
  },

  async configureReplay(source = 'none') {
    const res = await httpJson('/api/replay/config', {
      method: 'POST',
      body: { source: String(source || 'none') }
    });
    if (res && res.ok !== false) {
      store.patch({ simEnabled: Boolean(res.sim_enabled) });
      store.refreshState().catch(() => {});
    }
    return res;
  },

  getRun(runId) {
    return httpJson(`/api/runs/${encodeURIComponent(String(runId ?? '').trim())}`, {
      method: 'GET'
    });
  },

  stitchRun(runId) {
    const clean = (typeof runId === 'object' && runId !== null)
      ? String(runId.run || '').trim()
      : String(runId ?? '').trim();
    return httpJson('/api/stitch', {
      method: 'POST',
      body: { run: clean },
      timeoutMs: STITCH_HTTP_TIMEOUT_MS
    });
  },

  detectRun({ run, weights, device, mode = 'auto', conf, gimbal } = {}) {
    const body = {
      run: String(run || '').trim(),
      mode: String(mode || 'auto')
    };
    if (weights) body.weights = String(weights).trim();
    if (device) body.device = String(device).trim();
    if (conf !== undefined && conf !== null && conf !== '') body.conf = Number(conf);
    if (gimbal !== undefined && gimbal !== null && gimbal !== '') body.gimbal = Number(gimbal);
    return httpJson('/api/detect', {
      method: 'POST',
      body,
      timeoutMs: DETECT_HTTP_TIMEOUT_MS
    });
  },

  extractDatasetFrames({ video, out = 'datasets/raw_frames', min_sharpness = 120.0, min_diff = 12.0, stride = 10 } = {}) {
    return httpJson('/api/studio/extract', {
      method: 'POST',
      body: {
        video: String(video || '').trim(),
        out: String(out || 'datasets/raw_frames').trim(),
        min_sharpness: Number(min_sharpness) || 120.0,
        min_diff: Number(min_diff) || 12.0,
        stride: Math.max(1, Math.round(Number(stride) || 10))
      },
      timeoutMs: 180000
    });
  },

  /* ---------------- MJPEG Auto-Heal Stream Lifecycle ---------------- */

  attachMjpegStream(imgEl, kind = 'main') {
    if (!imgEl) return () => {};
    const normKind = kind === 'opt' ? 'opt' : 'main';

    const existing = _activeStreams.get(imgEl);
    if (existing) {
      if (existing.kind === normKind && !existing.failed && imgEl.getAttribute('src')) {
        return () => this.detachMjpegStream(imgEl);
      }
      this.detachMjpegStream(imgEl);
    }

    const entry = {
      imgEl,
      kind: normKind,
      baseUrl: getStreamBaseUrl(normKind),
      lastConnectTs: 0,
      failed: false,
      wasMounted: Boolean(imgEl.isConnected),
      prevBackendLive: isBackendStreamLive(normKind, store.state),
      onLoad: null,
      onError: null
    };

    entry.onLoad = () => {
      entry.failed = false;
      syncFeedContainerClass(imgEl, imgEl.naturalWidth > 0 && isBackendStreamLive(normKind, store.state));
    };

    entry.onError = () => {
      entry.failed = true;
      syncFeedContainerClass(imgEl, false);
      const now = Date.now();
      if (isBackendStreamLive(normKind, store.state) && (now - entry.lastConnectTs) >= STREAM_HEAL_COOLDOWN_MS) {
        connectStreamEntry(entry, now);
      }
    };

    imgEl.addEventListener('load', entry.onLoad);
    imgEl.addEventListener('error', entry.onError);
    _activeStreams.set(imgEl, entry);

    connectStreamEntry(entry, Date.now());
    return () => this.detachMjpegStream(imgEl);
  },

  detachMjpegStream(imgEl) {
    if (!imgEl) return;
    const entry = _activeStreams.get(imgEl);
    if (entry) {
      imgEl.removeEventListener('load', entry.onLoad);
      imgEl.removeEventListener('error', entry.onError);
      _activeStreams.delete(imgEl);
    }
    syncFeedContainerClass(imgEl, false);
    try {
      imgEl.removeAttribute('src');
      imgEl.src = '';
    } catch {
      // Игнорируем в средах без полноценного HTMLImageElement
    }
  },

  refreshAllStreams() {
    const now = Date.now();
    for (const [imgEl, entry] of Array.from(_activeStreams.entries())) {
      if (imgEl.isConnected) {
        entry.wasMounted = true;
      } else if (entry.wasMounted) {
        this.detachMjpegStream(imgEl);
        continue;
      }
      entry.prevBackendLive = isBackendStreamLive(entry.kind, store.state);
      connectStreamEntry(entry, now);
    }
  }
};
