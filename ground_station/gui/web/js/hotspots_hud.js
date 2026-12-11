/* ============================================================================
   TSUNDERE FLIGHT DECK · ground_station/gui/web/js/hotspots_hud.js
   Диегетические 1px SVG-выноски (LeaderOverlay) с защитой от коллизий по Y,
   интерактивной Hover Quick-Card (Hover-Bridge 260 мс, 0 Layout Thrashing)
   и многооконный менеджер тактической ОС (HudWindowManager, 120 FPS) поверх 3D-сцены.
   ============================================================================ */

const SVG_NS = 'http://www.w3.org/2000/svg';
const HOVER_BRIDGE_HOLD_MS = 260;
const METRIC_THROTTLE_MS = 500;
const HOVER_CARD_UPDATE_THROTTLE_MS = 240;

function nowMs() {
  return (typeof performance !== 'undefined' && typeof performance.now === 'function')
    ? performance.now()
    : Date.now();
}

function escapeHtml(raw) {
  return String(raw ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function pluralizeRu(count, one, few, many) {
  const n = Math.abs(Math.trunc(Number(count) || 0));
  const mod100 = n % 100;
  if (mod100 >= 11 && mod100 <= 19) return many;
  const mod10 = n % 10;
  if (mod10 === 1) return one;
  if (mod10 >= 2 && mod10 <= 4) return few;
  return many;
}

function formatModeCode(storeState) {
  const raw = String((storeState && storeState.mode) || 'offline').toLowerCase();
  if (raw === 'direct') return 'DIRECT';
  if (raw === 'relay') return 'RELAY';
  if (raw === 'simulator') return 'SIM';
  return 'OFFLINE';
}

function formatSignedDeg(val) {
  const num = Number(val);
  if (!Number.isFinite(num)) return '--°';
  const rounded = Math.round(num);
  if (rounded > 0) return `+${rounded}°`;
  if (rounded < 0) return `−${Math.abs(rounded)}°`;
  return '0°';
}

function formatYoloModelTag(vision) {
  if (!vision) return 'YOLO26';
  const raw = String(vision.yolo_weights || 'YOLO26').trim();
  if (!raw) return 'YOLO26';
  const lower = raw.toLowerCase();
  let tag = 'YOLO26';
  const match = lower.match(/yolo26([nsmlx])?/i);
  if (match) {
    tag = `YOLO26${match[1] ? match[1].toUpperCase() : ''}`;
  }
  if (lower.includes('int8')) {
    tag += ' INT8';
  }
  if (vision.yolo_enabled === false) {
    tag += ' OFF';
  }
  return tag;
}

function isCameraFeedLive(kind, storeState) {
  if (!storeState) return false;
  if (storeState.simEnabled || String(storeState.mode || '').toLowerCase() === 'simulator') {
    return true;
  }
  const v = storeState.vision;
  const d = storeState.drone;
  if (kind === 'opt') {
    return Boolean((v && (v.opt_connected || v.opt_stream_connected)) || (d && d.opt_camera_ok));
  }
  return Boolean((v && (v.main_connected || v.stream_connected)) || (d && d.camera_ok));
}

async function quickApiCall(url, { method = 'POST', body = undefined, timeoutMs = 15000 } = {}) {
  const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
  const timer = (ctrl && timeoutMs > 0)
    ? setTimeout(() => ctrl.abort(), timeoutMs)
    : null;
  try {
    const headers = { Accept: 'application/json' };
    const opts = {
      method,
      headers,
      cache: 'no-store',
      signal: ctrl ? ctrl.signal : undefined
    };
    if (body !== undefined && method !== 'GET' && method !== 'HEAD') {
      headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    const resp = await fetch(url, opts);
    const text = await resp.text();
    let parsed = {};
    if (text) {
      try {
        parsed = JSON.parse(text);
      } catch {
        parsed = { ok: resp.ok, error: text.slice(0, 140) };
      }
    }
    if (!resp.ok && parsed && typeof parsed === 'object' && parsed.ok === undefined) {
      parsed.ok = false;
    }
    return parsed;
  } catch (err) {
    return {
      ok: false,
      error: (err && err.name === 'AbortError') ? 'Таймаут запроса' : 'Ошибка связи со станцией'
    };
  } finally {
    if (timer !== null) clearTimeout(timer);
  }
}

/* --------------------------------------------------------------------------
   1. HOTSPOT_META — Инженерные метаданные всех 6 узлов БПЛА
   -------------------------------------------------------------------------- */

export const HOTSPOT_ORDER = [
  'power_link',
  'cam_main',
  'cam_opt',
  'motors_front',
  'motors_rear',
  'rk3576_core'
];

export const HOTSPOT_META = {
  power_link: {
    id: 'power_link',
    index: '01',
    key: '1',
    code: 'NODE 01 · PWR/LINK',
    title: 'Связь с бортом',
    short: 'Связь',
    preferredSide: 'left',
    metric(storeState) {
      const modeCode = formatModeCode(storeState);
      const bv = storeState && storeState.drone ? Number(storeState.drone.battery_v) : NaN;
      const battStr = Number.isFinite(bv) && bv > 0 ? `${bv.toFixed(2)} V` : '--.-- V';
      return `${modeCode} · ${battStr}`;
    }
  },

  cam_main: {
    id: 'cam_main',
    index: '02',
    key: '2',
    code: 'NODE 02 · OV13B10',
    title: 'Курсовая камера',
    short: 'Камера',
    preferredSide: 'right',
    metric(storeState) {
      const d = storeState && storeState.drone;
      const v = storeState && storeState.vision;
      const angleStr = d && d.gimbal_deg !== undefined ? formatSignedDeg(d.gimbal_deg) : '--°';
      const rawFps = v && Number.isFinite(Number(v.main_fps))
        ? Number(v.main_fps)
        : (d && Number.isFinite(Number(d.camera_fps)) ? Number(d.camera_fps) : 0);
      const isLive = isCameraFeedLive('main', storeState);
      const fpsStr = `${(isLive ? rawFps : 0).toFixed(1)} FPS`;
      return `${angleStr} · ${fpsStr}`;
    }
  },

  cam_opt: {
    id: 'cam_opt',
    index: '03',
    key: '3',
    code: 'NODE 03 · OV9281/VI5300',
    title: 'Надир −90°',
    short: 'Надир −90°',
    preferredSide: 'right',
    metric(storeState) {
      const d = storeState && storeState.drone;
      const v = storeState && storeState.vision;
      const rawDist = d && d.dist_m !== undefined && d.dist_m !== null
        ? Number(d.dist_m)
        : (d && Array.isArray(d.position) && d.position.length >= 3 ? Number(d.position[2]) : NaN);
      const distStr = Number.isFinite(rawDist) ? `ToF ${rawDist.toFixed(2)} м` : 'ToF --.-- м';
      const rawFps = v && Number.isFinite(Number(v.opt_fps))
        ? Number(v.opt_fps)
        : (d && Number.isFinite(Number(d.opt_camera_fps)) ? Number(d.opt_camera_fps) : 0);
      const isLive = isCameraFeedLive('opt', storeState);
      const fpsStr = `${(isLive ? rawFps : 0).toFixed(1)} FPS`;
      return `${distStr} · ${fpsStr}`;
    }
  },

  motors_front: {
    id: 'motors_front',
    index: '04',
    key: '4',
    code: 'NODE 04 · PROPULSION/AI',
    title: 'Поиск мусора',
    short: 'Поиск мусора',
    preferredSide: 'left',
    metric(storeState) {
      const d = storeState && storeState.drone;
      const v = storeState && storeState.vision;
      const flyState = d && d.fly_state ? String(d.fly_state).toUpperCase() : 'STANDBY';
      const modelTag = formatYoloModelTag(v);
      return `${flyState} · ${modelTag}`;
    }
  },

  motors_rear: {
    id: 'motors_rear',
    index: '05',
    key: '5',
    code: 'NODE 05 · 6-DOF/CAGE',
    title: 'Телеметрия полёта',
    short: 'Полёт',
    preferredSide: 'left',
    metric(storeState) {
      const d = storeState && storeState.drone;
      const navRaw = d && d.nav_status ? String(d.nav_status).trim().toUpperCase() : '';
      const optStatus = navRaw === 'OK' ? 'OK' : 'NO_DATA';
      const netVal = d && d.net_ahead_m !== undefined && d.net_ahead_m !== null
        ? Number(d.net_ahead_m)
        : NaN;
      const netStr = Number.isFinite(netVal) ? `NET ${netVal.toFixed(2)} м` : 'NET --.-- м';
      return `OPT: ${optStatus} · ${netStr}`;
    }
  },

  rk3576_core: {
    id: 'rk3576_core',
    index: '06',
    key: '6',
    code: 'NODE 06 · RK3576 NPU',
    title: 'Карта находок',
    short: 'Карта',
    preferredSide: 'right',
    metric(storeState) {
      const v = storeState && storeState.vision;
      const liveItems = v && Array.isArray(v.live_map_items) ? v.live_map_items : null;
      const runItems = storeState && storeState.selectedRunData && Array.isArray(storeState.selectedRunData.items)
        ? storeState.selectedRunData.items
        : null;
      const count = liveItems ? liveItems.length : (runItems ? runItems.length : 0);
      const word = pluralizeRu(count, 'находка', 'находки', 'находок');
      return `${count} ${word} · Spatial NMS`;
    }
  }
};

/* --------------------------------------------------------------------------
   Встроенные базовые тактические 1px стили (низкий приоритет через prepend,
   чтобы css/app.css мог свободно переопределять токены и темы)
   -------------------------------------------------------------------------- */

let _stylesInjected = false;

function ensureTacticalHudStyles() {
  if (_stylesInjected || typeof document === 'undefined' || !document.head) return;
  _stylesInjected = true;
  if (document.getElementById('tsundere-tactical-hud-base')) return;

  const styleEl = document.createElement('style');
  styleEl.id = 'tsundere-tactical-hud-base';
  styleEl.textContent = `
    .hud-overlay-hidden {
      opacity: 0 !important;
      pointer-events: none !important;
    }

    svg.hud-leader-svg {
      position: absolute;
      inset: 0;
      width: 100%;
      height: 100%;
      overflow: visible;
      pointer-events: none;
      transition: opacity 0.28s cubic-bezier(.22,.61,.24,1);
    }

    .hud-leader-group {
      opacity: 0;
      transition: opacity 0.22s ease;
    }
    .hud-leader-group.is-visible {
      opacity: 1;
    }

    .hud-leader-line,
    .hud-leader-pulse,
    .hud-leader-notch,
    .hud-reticle-orbit,
    .hud-reticle-ring,
    .hud-reticle-cross,
    .hud-reticle-brackets {
      fill: none;
      stroke-width: 1px;
      vector-effect: non-scaling-stroke;
      shape-rendering: geometricPrecision;
    }

    .hud-leader-line {
      stroke: var(--ink, #E6EDF5);
      stroke-opacity: 0.34;
      transition: stroke 0.2s ease, stroke-opacity 0.2s ease;
    }

    /* Деликатный тактический импульс сигнала вдоль 1px линии при наведении / фокусе */
    .hud-leader-pulse {
      stroke: var(--cyan, #38BDF8);
      stroke-width: 1.35px;
      stroke-linecap: butt;
      stroke-dasharray: 16 84;
      stroke-dashoffset: 100;
      opacity: 0;
      transition: opacity 0.2s ease;
    }

    .hud-leader-notch {
      stroke: var(--ink, #E6EDF5);
      stroke-opacity: 0.50;
      transition: stroke 0.2s ease, stroke-opacity 0.2s ease;
    }

    .hud-reticle-orbit {
      stroke: var(--cyan, #38BDF8);
      stroke-dasharray: 5.5 6.5;
      stroke-opacity: 0;
      transform-box: fill-box;
      transform-origin: 50% 50%;
      transform: scale(1.28);
      transition: stroke-opacity 0.24s ease, transform 0.36s cubic-bezier(.22,1,.36,1);
    }

    .hud-reticle-rotor {
      transform-box: fill-box;
      transform-origin: 50% 50%;
      transform: rotate(0deg) scale(1);
      transition: transform 0.38s cubic-bezier(.22,1,.36,1);
    }

    .hud-reticle-ring {
      stroke: var(--ink, #E6EDF5);
      stroke-opacity: 0.55;
      transition: stroke 0.2s ease, stroke-opacity 0.2s ease;
    }
    .hud-reticle-cross {
      stroke: var(--ink, #E6EDF5);
      stroke-opacity: 0.65;
      transition: stroke 0.2s ease, stroke-opacity 0.2s ease;
    }
    .hud-reticle-dot {
      fill: var(--ink, #E6EDF5);
      transition: fill 0.2s ease, transform 0.24s ease;
      transform-box: fill-box;
      transform-origin: 50% 50%;
    }
    .hud-reticle-brackets {
      stroke: var(--accent, #E85D24);
      stroke-opacity: 0;
      transform-box: fill-box;
      transform-origin: 50% 50%;
      transform: scale(1.36);
      transition: stroke-opacity 0.2s ease, transform 0.34s cubic-bezier(.18,.89,.32,1.12);
    }

    @keyframes hudLeaderPulseFlow {
      0%   { stroke-dashoffset: 116; opacity: 0.14; }
      18%  { opacity: 1; }
      82%  { opacity: 0.96; }
      100% { stroke-dashoffset: 0; opacity: 0.10; }
    }

    @keyframes hudReticleOrbitSpin {
      from { transform: scale(1) rotate(0deg); }
      to   { transform: scale(1) rotate(360deg); }
    }

    .hud-leader-group.is-hovered .hud-leader-line,
    .hud-leader-group.is-active .hud-leader-line {
      stroke: var(--accent, #E85D24);
      stroke-opacity: 0.90;
    }

    .hud-leader-group.is-hovered .hud-leader-pulse,
    .hud-leader-group.is-active .hud-leader-pulse {
      opacity: 0.96;
      animation: hudLeaderPulseFlow 1.28s cubic-bezier(.33,.02,.22,1) infinite;
    }
    .hud-leader-group.is-active:not(.is-hovered) .hud-leader-pulse {
      stroke: var(--accent, #E85D24);
      animation-duration: 1.9s;
    }

    .hud-leader-group.is-hovered .hud-leader-notch,
    .hud-leader-group.is-active .hud-leader-notch,
    .hud-leader-group.is-hovered .hud-reticle-ring,
    .hud-leader-group.is-active .hud-reticle-ring,
    .hud-leader-group.is-hovered .hud-reticle-cross,
    .hud-leader-group.is-active .hud-reticle-cross {
      stroke: var(--accent, #E85D24);
      stroke-opacity: 1;
    }

    .hud-leader-group.is-hovered .hud-reticle-rotor {
      transform: rotate(45deg) scale(0.93);
    }
    .hud-leader-group.is-active:not(.is-hovered) .hud-reticle-rotor {
      transform: rotate(90deg) scale(0.95);
    }

    .hud-leader-group.is-hovered .hud-reticle-orbit {
      stroke-opacity: 0.78;
      transform: scale(1);
      animation: hudReticleOrbitSpin 7.5s linear infinite;
    }
    .hud-leader-group.is-active:not(.is-hovered) .hud-reticle-orbit {
      stroke: var(--accent, #E85D24);
      stroke-opacity: 0.48;
      transform: scale(1);
    }

    .hud-leader-group.is-hovered .hud-reticle-dot,
    .hud-leader-group.is-active .hud-reticle-dot {
      fill: var(--accent, #E85D24);
      transform: scale(1.18);
    }
    .hud-leader-group.is-hovered .hud-reticle-brackets,
    .hud-leader-group.is-active .hud-reticle-brackets {
      stroke-opacity: 0.96;
      transform: scale(1);
    }

    .hud-badges-layer {
      transition: opacity 0.28s cubic-bezier(.22,.61,.24,1);
    }

    .hud-node-badge {
      position: absolute;
      left: 0;
      top: 0;
      z-index: 2;
      appearance: none;
      margin: 0;
      padding: 6px 10px 5px;
      background: var(--card-solid, #10151C);
      border: 1px solid var(--line-2, rgba(216, 226, 238, 0.24));
      border-radius: 2px;
      color: var(--ink, #E6EDF5);
      font-family: var(--mono, "IBM Plex Mono", ui-monospace, monospace);
      text-align: left;
      cursor: pointer;
      pointer-events: auto;
      user-select: none;
      box-shadow: var(--shadow, 0 2px 6px rgba(0,0,0,.45), 0 18px 42px -12px rgba(0,0,0,.72));
      opacity: 0;
      will-change: transform, opacity;
      transition: opacity 0.22s ease, border-color 0.18s ease, background-color 0.18s ease, box-shadow 0.18s ease;
      display: flex;
      flex-direction: column;
      gap: 0;
      min-width: 158px;
      max-width: 244px;
    }
    .hud-node-badge.is-visible {
      opacity: 1;
    }
    .hud-node-badge.is-hidden-node {
      opacity: 0 !important;
      pointer-events: none !important;
    }
    .hud-node-badge.is-left {
      text-align: right;
      align-items: flex-end;
    }
    .hud-node-badge.is-right {
      text-align: left;
      align-items: flex-start;
    }
    .hud-node-badge:hover,
    .hud-node-badge.is-hovered,
    .hud-node-badge.is-active {
      z-index: 4;
      border-color: var(--accent, #E85D24);
      background: var(--card-active, #161D27);
    }
    .hud-node-badge.is-active::before {
      content: "";
      position: absolute;
      top: -1px;
      bottom: -1px;
      width: 2px;
      background: var(--accent, #E85D24);
    }
    .hud-node-badge.is-right.is-active::before { left: -1px; }
    .hud-node-badge.is-left.is-active::before { right: -1px; }

    .hud-badge-head {
      display: inline-flex;
      align-items: center;
      gap: 7px;
      font-size: 10px;
      font-weight: 600;
      line-height: 1.15;
      letter-spacing: 0.14em;
      text-transform: uppercase;
      white-space: nowrap;
    }
    .hud-node-badge.is-left .hud-badge-head {
      flex-direction: row-reverse;
    }
    .hud-badge-idx {
      color: var(--accent, #E85D24);
      font-weight: 600;
      letter-spacing: 0.08em;
    }
    .hud-badge-short {
      color: var(--ink, #E6EDF5);
    }
    .hud-badge-pip {
      width: 5px;
      height: 5px;
      border: 1px solid var(--line-2, rgba(216, 226, 238, 0.35));
      background: transparent;
      flex: 0 0 auto;
      transition: background-color 0.18s ease, border-color 0.18s ease;
    }
    .hud-node-badge.is-hovered .hud-badge-pip,
    .hud-node-badge.is-active .hud-badge-pip {
      background: var(--accent, #E85D24);
      border-color: var(--accent, #E85D24);
    }

    .hud-badge-metric {
      font-size: 9.5px;
      font-weight: 500;
      line-height: 1.2;
      letter-spacing: 0.06em;
      color: var(--ink-2, #9AA8BA);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
      max-width: 100%;
      max-height: 0;
      opacity: 0;
      margin-top: 0;
      padding-top: 0;
      border-top: 1px solid transparent;
      transition: max-height 0.2s ease, opacity 0.18s ease, margin-top 0.18s ease, padding-top 0.18s ease, border-color 0.18s ease;
    }
    .hud-node-badge:hover .hud-badge-metric,
    .hud-node-badge.is-hovered .hud-badge-metric,
    .hud-node-badge.is-active .hud-badge-metric {
      max-height: 22px;
      opacity: 1;
      margin-top: 4px;
      padding-top: 4px;
      border-top-color: var(--line, rgba(216, 226, 238, 0.12));
    }

    /* ---------------- DIEGETIC HOVER QUICK-CARD ---------------- */

    .hud-hover-card {
      position: absolute;
      left: 0;
      top: 0;
      z-index: 12;
      width: 360px;
      max-width: calc(100vw - 24px);
      pointer-events: none;
      will-change: transform;
    }
    .hud-hover-card.is-open {
      pointer-events: auto;
    }
    /* Невидимый 12px Hover-Bridge буфер вокруг карточки для бесшовного перехода курсора */
    .hud-hover-card.is-open::before {
      content: "";
      position: absolute;
      inset: -12px;
      z-index: -1;
    }

    .hud-hc-shell {
      position: relative;
      display: flex;
      flex-direction: column;
      background: var(--card-solid, #10151C);
      border: 1px solid var(--line-2, rgba(216, 226, 238, 0.26));
      border-radius: 2px;
      box-shadow: var(--shadow-lg, 0 4px 12px rgba(0,0,0,.55), 0 36px 84px -18px rgba(0,0,0,.86));
      color: var(--ink, #E6EDF5);
      max-height: 70vh;
      overflow-y: auto;
      overflow-x: hidden;
      overscroll-behavior: contain;
      opacity: 0;
      transform: scale(0.96);
      transform-origin: center center;
      transition:
        opacity 0.19s cubic-bezier(.22,.61,.24,1),
        transform 0.24s cubic-bezier(.18,.89,.32,1.08),
        border-color 0.18s ease;
    }
    .hud-hover-card.is-side-left .hud-hc-shell {
      transform-origin: right center;
    }
    .hud-hover-card.is-side-right .hud-hc-shell {
      transform-origin: left center;
    }
    .hud-hover-card.is-open .hud-hc-shell {
      opacity: 1;
      transform: scale(1);
      border-color: rgba(232, 93, 36, 0.62);
    }

    .hud-hc-shell::before {
      content: "";
      position: absolute;
      left: 0;
      right: 0;
      top: 0;
      height: 1px;
      background: var(--accent, #E85D24);
      pointer-events: none;
      z-index: 3;
    }

    .hud-hc-head {
      display: flex;
      align-items: flex-start;
      justify-content: space-between;
      gap: 8px;
      padding: 8px 10px 7px 11px;
      background: var(--paper, #0E1218);
      border-bottom: 1px solid var(--line, rgba(216, 226, 238, 0.12));
      cursor: pointer;
      user-select: none;
    }
    .hud-hc-ident {
      display: flex;
      flex-direction: column;
      gap: 3px;
      min-width: 0;
      flex: 1 1 auto;
    }
    .hud-hc-code-row {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      min-width: 0;
    }
    .hud-hc-code {
      font: 600 9px/1 var(--mono, "IBM Plex Mono", monospace);
      letter-spacing: 0.14em;
      text-transform: uppercase;
      color: var(--accent, #E85D24);
      white-space: nowrap;
    }
    .hud-hc-metric {
      font: 500 9px/1 var(--mono, "IBM Plex Mono", monospace);
      letter-spacing: 0.05em;
      color: var(--cyan, #38BDF8);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .hud-hc-title {
      margin: 0;
      font: 700 11px/1.22 var(--sans, "Manrope", sans-serif);
      letter-spacing: 0.04em;
      text-transform: uppercase;
      color: var(--ink, #E6EDF5);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }

    .hud-hc-body {
      padding: 9px 10px;
      display: flex;
      flex-direction: column;
      gap: 8px;
      max-height: none;
      overflow: visible;
      font-size: 11.5px;
    }

    .hud-hc-foot {
      display: flex;
      align-items: center;
      padding: 6px 10px 8px;
      border-top: 1px solid var(--line, rgba(216, 226, 238, 0.11));
      background: var(--card-solid, #10151C);
      position: sticky;
      bottom: 0;
      z-index: 2;
    }
    .hud-hc-open-btn {
      appearance: none;
      width: 100%;
      height: 28px;
      padding: 0 10px;
      display: inline-flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      background: var(--accent-bg, rgba(232, 93, 36, 0.14));
      border: 1px solid rgba(232, 93, 36, 0.58);
      border-radius: 2px;
      color: var(--ink, #E6EDF5);
      font: 600 9.5px/1 var(--mono, "IBM Plex Mono", monospace);
      letter-spacing: 0.12em;
      text-transform: uppercase;
      cursor: pointer;
      transition: background-color 0.15s ease, border-color 0.15s ease, color 0.15s ease;
    }
    .hud-hc-open-btn:hover {
      background: var(--accent, #E85D24);
      border-color: var(--accent, #E85D24);
      color: #FFFFFF;
    }
    .hud-hc-open-key {
      font-size: 8.5px;
      opacity: 0.78;
      letter-spacing: 0.08em;
    }

    /* Внутренние тактические виджеты встроенной Hover Quick-Card */
    .hud-hc-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 5px;
    }
    .hud-hc-kv {
      display: flex;
      flex-direction: column;
      gap: 2px;
      padding: 5px 7px;
      background: var(--paper-2, #131820);
      border: 1px solid var(--line, rgba(216, 226, 238, 0.10));
      border-radius: 2px;
      min-width: 0;
    }
    .hud-hc-k {
      font: 500 8px/1 var(--mono, "IBM Plex Mono", monospace);
      letter-spacing: 0.12em;
      text-transform: uppercase;
      color: var(--ink-3, #64748B);
      white-space: nowrap;
    }
    .hud-hc-v {
      font: 600 10.5px/1.15 var(--mono, "IBM Plex Mono", monospace);
      letter-spacing: 0.03em;
      color: var(--ink, #E6EDF5);
      font-variant-numeric: tabular-nums;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .hud-hc-v.is-ok   { color: var(--emerald, #22C55E); }
    .hud-hc-v.is-cyan { color: var(--cyan, #38BDF8); }
    .hud-hc-v.is-warn { color: var(--amber, #F59E0B); }
    .hud-hc-v.is-err  { color: var(--crimson, #EF4444); }

    .hud-hc-stream {
      position: relative;
      width: 100%;
      aspect-ratio: 16 / 9.4;
      background: #080B10;
      border: 1px solid var(--line-2, rgba(216, 226, 238, 0.20));
      border-radius: 2px;
      overflow: hidden;
    }
    .hud-hc-stream img {
      width: 100%;
      height: 100%;
      object-fit: cover;
      display: block;
      opacity: 0;
      transition: opacity 0.18s ease;
    }
    .hud-hc-stream.is-live img {
      opacity: 1;
    }
    .hud-hc-stream-hud {
      position: absolute;
      inset: 5px 6px auto 6px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 6px;
      pointer-events: none;
      z-index: 2;
    }
    .hud-hc-tag {
      padding: 2px 5px;
      background: rgba(11, 14, 19, 0.84);
      border: 1px solid var(--line-2, rgba(216, 226, 238, 0.22));
      font: 600 8.5px/1.1 var(--mono, "IBM Plex Mono", monospace);
      letter-spacing: 0.10em;
      color: var(--ink, #E6EDF5);
      text-transform: uppercase;
    }
    .hud-hc-tag.is-live-pill {
      border-color: rgba(34, 197, 94, 0.55);
      color: var(--emerald, #22C55E);
    }
    .hud-hc-stream-empty {
      position: absolute;
      inset: 0;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      gap: 7px;
      padding: 10px;
      text-align: center;
      background: rgba(9, 12, 17, 0.90);
      z-index: 1;
    }
    .hud-hc-stream.is-live .hud-hc-stream-empty {
      display: none;
    }
    .hud-hc-empty-lbl {
      font: 500 9px/1.35 var(--mono, "IBM Plex Mono", monospace);
      letter-spacing: 0.08em;
      color: var(--ink-2, #9AA8BA);
      text-transform: uppercase;
    }

    .hud-hc-actions {
      display: flex;
      flex-wrap: wrap;
      gap: 4px;
    }
    .hud-hc-btn {
      appearance: none;
      flex: 1 1 auto;
      min-height: 25px;
      padding: 0 7px;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 5px;
      background: var(--paper-3, #1A212C);
      border: 1px solid var(--line-2, rgba(216, 226, 238, 0.22));
      border-radius: 2px;
      color: var(--ink-2, #9AA8BA);
      font: 600 9px/1 var(--mono, "IBM Plex Mono", monospace);
      letter-spacing: 0.09em;
      text-transform: uppercase;
      text-decoration: none;
      white-space: nowrap;
      cursor: pointer;
      transition: border-color 0.14s ease, color 0.14s ease, background-color 0.14s ease;
    }
    .hud-hc-btn:hover {
      border-color: var(--ink, #E6EDF5);
      color: var(--ink, #E6EDF5);
      background: #222B38;
    }
    .hud-hc-btn.is-active {
      border-color: var(--cyan, #38BDF8);
      background: var(--cyan-bg, rgba(56, 189, 248, 0.15));
      color: var(--cyan, #38BDF8);
    }
    .hud-hc-btn.is-primary {
      border-color: rgba(34, 197, 94, 0.55);
      background: var(--emerald-bg, rgba(34, 197, 94, 0.14));
      color: var(--emerald, #22C55E);
    }
    .hud-hc-btn.is-primary:hover {
      border-color: var(--emerald, #22C55E);
      background: var(--emerald, #22C55E);
      color: #08110B;
    }
    .hud-hc-btn.is-danger {
      border-color: rgba(239, 68, 68, 0.55);
      background: var(--crimson-bg, rgba(239, 68, 68, 0.15));
      color: #FCA5A5;
    }
    .hud-hc-btn.is-danger:hover {
      border-color: var(--crimson, #EF4444);
      background: var(--crimson, #EF4444);
      color: #FFFFFF;
    }

    .hud-hc-status {
      font: 500 9px/1.25 var(--mono, "IBM Plex Mono", monospace);
      letter-spacing: 0.06em;
      color: var(--ink-2, #9AA8BA);
      padding: 4px 6px;
      background: var(--paper, #0E1218);
      border-left: 2px solid var(--cyan, #38BDF8);
    }
    .hud-hc-status:empty {
      display: none;
    }

    .hud-hc-radar-row {
      display: flex;
      align-items: center;
      gap: 8px;
    }
    .hud-hc-radar-box {
      width: 92px;
      height: 92px;
      flex: 0 0 92px;
      background: #090D13;
      border: 1px solid var(--line-2, rgba(216, 226, 238, 0.22));
      border-radius: 2px;
      display: grid;
      place-items: center;
    }

    .hud-hc-list {
      display: flex;
      flex-direction: column;
      gap: 3px;
    }
    .hud-hc-item {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 6px;
      padding: 4px 6px;
      background: var(--paper-2, #131820);
      border: 1px solid var(--line, rgba(216, 226, 238, 0.09));
      font: 500 9px/1.2 var(--mono, "IBM Plex Mono", monospace);
      color: var(--ink-2, #9AA8BA);
    }
    .hud-hc-item strong {
      color: var(--ink, #E6EDF5);
      font-weight: 600;
    }

    /* ---------------- HUD WINDOW MANAGER (120 FPS NO-BLUR) ---------------- */

    .hud-wm-layer {
      pointer-events: none !important;
    }

    .hud-win {
      position: fixed;
      left: 20px;
      top: 64px;
      display: flex;
      flex-direction: column;
      background: var(--card, rgba(13, 17, 23, 0.96));
      border: 1px solid var(--line-2, rgba(216, 226, 238, 0.26));
      box-shadow: var(--shadow-lg, 0 4px 12px rgba(0,0,0,.55), 0 36px 84px -18px rgba(0,0,0,.86));
      color: var(--ink, #E6EDF5);
      pointer-events: auto;
      overflow: hidden;
      contain: layout style;
      transition: border-color 0.18s ease, box-shadow 0.18s ease;
    }
    .hud-win.is-dragging {
      will-change: left, top;
      transition: none;
    }
    .hud-win.is-focused {
      border-color: rgba(232, 93, 36, 0.68);
    }
    .hud-win::before {
      content: "";
      position: absolute;
      left: 0;
      right: 0;
      top: 0;
      height: 1px;
      background: transparent;
      pointer-events: none;
      z-index: 2;
    }
    .hud-win.is-focused::before {
      background: var(--accent, #E85D24);
    }

    .hud-win-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      padding: 8px 10px 8px 12px;
      border-bottom: 1px solid var(--line, rgba(216, 226, 238, 0.14));
      background: var(--card-solid, #10151C);
      cursor: grab;
      user-select: none;
      touch-action: none;
      flex: 0 0 auto;
    }
    .hud-win-head:active {
      cursor: grabbing;
    }
    .hud-win.is-minimized .hud-win-head {
      border-bottom-color: transparent;
    }

    .hud-win-ident {
      display: flex;
      flex-direction: column;
      gap: 3px;
      min-width: 0;
      flex: 1 1 auto;
    }
    .hud-win-code-row {
      display: flex;
      align-items: center;
      gap: 8px;
      min-width: 0;
    }
    .hud-win-code {
      font: 600 9px/1 var(--mono, "IBM Plex Mono", monospace);
      letter-spacing: 0.14em;
      text-transform: uppercase;
      color: var(--accent, #E85D24);
      white-space: nowrap;
    }
    .hud-win-metric {
      font: 500 9px/1 var(--mono, "IBM Plex Mono", monospace);
      letter-spacing: 0.06em;
      color: var(--ink-3, #64748B);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .hud-win-title {
      margin: 0;
      font: 700 11.5px/1.2 var(--sans, "Manrope", sans-serif);
      letter-spacing: 0.04em;
      text-transform: uppercase;
      color: var(--ink, #E6EDF5);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }

    .hud-win-controls {
      display: inline-flex;
      align-items: center;
      gap: 4px;
      flex: 0 0 auto;
    }
    .hud-win-btn {
      appearance: none;
      width: 24px;
      height: 24px;
      padding: 0;
      margin: 0;
      display: inline-grid;
      place-items: center;
      background: transparent;
      border: 1px solid var(--line, rgba(216, 226, 238, 0.15));
      color: var(--ink-2, #9AA8BA);
      font: 500 13px/1 var(--mono, "IBM Plex Mono", monospace);
      cursor: pointer;
      transition: border-color 0.15s ease, color 0.15s ease, background-color 0.15s ease;
    }
    .hud-win-btn:hover {
      border-color: var(--ink, #E6EDF5);
      color: var(--ink, #E6EDF5);
      background: var(--paper-3, #1A212C);
    }
    .hud-win-close:hover {
      border-color: var(--accent, #E85D24);
      background: var(--accent, #E85D24);
      color: #FFFFFF;
    }

    .hud-win-body {
      flex: 1 1 auto;
      min-height: 0;
      overflow-y: auto;
      overflow-x: hidden;
      overscroll-behavior: contain;
      padding: 14px;
    }
    .hud-win.is-minimized .hud-win-body,
    .hud-win.is-minimized .hud-win-resize {
      display: none !important;
    }

    .hud-win-resize {
      position: absolute;
      right: 0;
      bottom: 0;
      width: 16px;
      height: 16px;
      display: grid;
      place-items: end;
      padding: 2px;
      color: var(--ink-3, #64748B);
      cursor: nwse-resize;
      touch-action: none;
      user-select: none;
      z-index: 3;
    }
    .hud-win-resize:hover {
      color: var(--accent, #E85D24);
    }

    @media (max-width: 700px) {
      .hud-node-badge {
        min-width: 124px;
        max-width: 172px;
        padding: 5px 7px 4px;
      }
      .hud-badge-head {
        font-size: 9px;
        letter-spacing: 0.1em;
      }
      .hud-badge-metric {
        font-size: 8.5px;
      }
      .hud-hover-card {
        width: 284px;
      }
    }
  `;

  document.head.prepend(styleEl);
}

/* --------------------------------------------------------------------------
   Утилиты нормализации входных коллекций без лишних аллокаций на кадр
   -------------------------------------------------------------------------- */

function fillProjectedMap(targetMap, projectedNodes) {
  targetMap.clear();
  if (!projectedNodes) return targetMap;

  if (projectedNodes instanceof Map) {
    for (const [k, val] of projectedNodes.entries()) {
      if (val && typeof val === 'object') {
        targetMap.set(String(k), val);
      }
    }
    return targetMap;
  }

  if (Array.isArray(projectedNodes)) {
    for (let i = 0; i < projectedNodes.length; i += 1) {
      const item = projectedNodes[i];
      if (item && typeof item === 'object' && item.id) {
        targetMap.set(String(item.id), item);
      }
    }
    return targetMap;
  }

  if (typeof projectedNodes === 'object') {
    const keys = Object.keys(projectedNodes);
    for (let i = 0; i < keys.length; i += 1) {
      const key = keys[i];
      const val = projectedNodes[key];
      if (val && typeof val === 'object') {
        targetMap.set(key, val);
      }
    }
  }

  return targetMap;
}

function fillIdSet(targetSet, openWindowIds) {
  targetSet.clear();
  if (!openWindowIds) return targetSet;
  if (openWindowIds instanceof Set) {
    for (const v of openWindowIds) {
      if (v) targetSet.add(String(v));
    }
    return targetSet;
  }
  if (Array.isArray(openWindowIds)) {
    for (let i = 0; i < openWindowIds.length; i += 1) {
      if (openWindowIds[i]) targetSet.add(String(openWindowIds[i]));
    }
    return targetSet;
  }
  if (typeof openWindowIds === 'object') {
    const keys = Object.keys(openWindowIds);
    for (let i = 0; i < keys.length; i += 1) {
      if (openWindowIds[keys[i]]) targetSet.add(keys[i]);
    }
  }
  return targetSet;
}

function createSvgEl(tag, attrs = {}) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) {
    el.setAttribute(k, String(v));
  }
  return el;
}

function extractObservedBoxSize(roEntry) {
  if (!roEntry) return null;
  const bbs = roEntry.borderBoxSize;
  if (bbs) {
    const box = Array.isArray(bbs) ? bbs[0] : bbs;
    if (box && Number(box.inlineSize) > 0 && Number(box.blockSize) > 0) {
      return { w: Number(box.inlineSize), h: Number(box.blockSize) };
    }
  }
  const cr = roEntry.contentRect;
  if (cr && Number(cr.width) > 0 && Number(cr.height) > 0) {
    return { w: Number(cr.width), h: Number(cr.height) };
  }
  return null;
}

function estimateBadgeWidth(shortText, metricText, expanded, isCompact) {
  const minW = isCompact ? 124 : 158;
  const maxW = isCompact ? 172 : 244;
  const headChars = (shortText ? shortText.length : 10) + 5;
  const headEst = headChars * (isCompact ? 6.4 : 7.4) + 34;
  const metricEst = expanded && metricText ? (metricText.length * (isCompact ? 5.6 : 6.2) + 22) : 0;
  return Math.max(minW, Math.min(maxW, Math.max(headEst, metricEst)));
}

function releaseMjpegImages(rootEl) {
  if (!rootEl || typeof rootEl.querySelectorAll !== 'function') return;
  const imgs = rootEl.querySelectorAll('img');
  for (let i = 0; i < imgs.length; i += 1) {
    const img = imgs[i];
    const src = img.getAttribute('src') || '';
    if (src || img.dataset.streamKind) {
      try {
        img.onload = null;
        img.onerror = null;
        img.removeAttribute('src');
        img.src = '';
      } catch {
        // Игнорируем в окружениях без полного DOM
      }
    }
  }
}

function solveVerticalCollisions(items, minY, maxY) {
  const count = items.length;
  if (count === 0) return;

  items.sort((a, b) => a.anchorY - b.anchorY);

  const ys = items.map((it) => Math.max(minY, Math.min(maxY, it.idealY)));

  for (let pass = 0; pass < 3; pass += 1) {
    // Прямой проход сверху вниз
    for (let i = 1; i < count; i += 1) {
      const reqGap = Math.max(items[i - 1].gap, items[i].gap);
      if (ys[i] < ys[i - 1] + reqGap) {
        ys[i] = ys[i - 1] + reqGap;
      }
    }

    // Прижим нижней границы и обратный проход снизу вверх
    if (ys[count - 1] > maxY) {
      ys[count - 1] = maxY;
    }
    for (let i = count - 2; i >= 0; i -= 1) {
      const reqGap = Math.max(items[i].gap, items[i + 1].gap);
      if (ys[i] > ys[i + 1] - reqGap) {
        ys[i] = ys[i + 1] - reqGap;
      }
    }

    // Финальный зажим верхней границы (если экран очень низкий)
    if (ys[0] < minY) {
      ys[0] = minY;
      for (let i = 1; i < count; i += 1) {
        const availGap = Math.min(
          Math.max(items[i - 1].gap, items[i].gap),
          Math.max(30, (maxY - minY) / Math.max(1, count - 1))
        );
        if (ys[i] < ys[i - 1] + availGap) {
          ys[i] = ys[i - 1] + availGap;
        }
      }
    }
  }

  for (let i = 0; i < count; i += 1) {
    items[i].solvedY = ys[i];
  }
}

function buildChamferedLeaderPoints(ax, ay, sx, sy, side) {
  const dir = side === 'right' ? 1 : -1;
  const startOffset = 7.5;
  const dy = sy - ay;
  const absDy = Math.abs(dy);
  const signY = dy >= 0 ? 1 : -1;
  const totalDx = Math.max(16, Math.abs(sx - ax));

  // Излом строго под 45° + горизонтальная полка
  const minShelf = 20;
  const maxDiag = Math.max(0, totalDx - minShelf);

  if (absDy < 1.5) {
    const x0 = ax + dir * startOffset;
    return `${x0.toFixed(1)},${sy.toFixed(1)} ${sx.toFixed(1)},${sy.toFixed(1)}`;
  }

  if (absDy <= maxDiag) {
    const diagStart = Math.min(absDy, startOffset * 0.7071);
    const x0 = ax + dir * diagStart;
    const y0 = ay + signY * diagStart;
    const elbowX = ax + dir * absDy;
    const elbowY = sy;
    return `${x0.toFixed(1)},${y0.toFixed(1)} ${elbowX.toFixed(1)},${elbowY.toFixed(1)} ${sx.toFixed(1)},${sy.toFixed(1)}`;
  }

  // Если вертикальный разнос превышает доступную ширину: вертикальный вынос + фаска 45° + полка
  const diag = Math.max(10, maxDiag);
  const y0 = ay + signY * startOffset;
  const preElbowY = sy - signY * diag;
  const elbowX = ax + dir * diag;
  return `${ax.toFixed(1)},${y0.toFixed(1)} ${ax.toFixed(1)},${preElbowY.toFixed(1)} ${elbowX.toFixed(1)},${sy.toFixed(1)} ${sx.toFixed(1)},${sy.toFixed(1)}`;
}

/* --------------------------------------------------------------------------
   Встроенный рендерер тактических Hover Quick-Cards для всех 6 узлов БПЛА
   (используется по умолчанию, если внешний renderHoverCard не передан)
   -------------------------------------------------------------------------- */

function buildDefaultNodeHoverCard(hotspotId, bodyEl, initialStoreState) {
  let disposed = false;
  let streamImg = null;
  let activeStreamSrc = '';

  const detachStream = () => {
    if (streamImg) {
      try {
        streamImg.onload = null;
        streamImg.onerror = null;
        streamImg.removeAttribute('src');
        streamImg.src = '';
      } catch {
        // Игнорируем
      }
      activeStreamSrc = '';
    }
  };

  if (hotspotId === 'power_link') {
    bodyEl.innerHTML = `
      <div class="hud-hc-grid">
        <div class="hud-hc-kv">
          <span class="hud-hc-k">КАНАЛ СВЯЗИ</span>
          <span class="hud-hc-v" data-hc="mode">STANDBY</span>
        </div>
        <div class="hud-hc-kv">
          <span class="hud-hc-k">ПИТАНИЕ 2S</span>
          <span class="hud-hc-v" data-hc="batt">--.-- В</span>
        </div>
        <div class="hud-hc-kv">
          <span class="hud-hc-k">WI-FI СЕТЬ</span>
          <span class="hud-hc-v" data-hc="ssid">НЕ ПОДКЛЮЧЕН</span>
        </div>
        <div class="hud-hc-kv">
          <span class="hud-hc-k">БОРТ / IP</span>
          <span class="hud-hc-v" data-hc="host">10.42.0.1</span>
        </div>
      </div>
      <div class="hud-hc-actions">
        <button type="button" class="hud-hc-btn" data-act="sim">3D-СИМУЛЯТОР</button>
        <button type="button" class="hud-hc-btn" data-act="ping">ПРОВЕРКА WI-FI</button>
        <button type="button" class="hud-hc-btn is-primary" data-act="connect">ПОДКЛ. БОРТ</button>
      </div>
      <div class="hud-hc-status" data-hc="status"></div>
    `;

    const modeEl = bodyEl.querySelector('[data-hc="mode"]');
    const battEl = bodyEl.querySelector('[data-hc="batt"]');
    const ssidEl = bodyEl.querySelector('[data-hc="ssid"]');
    const hostEl = bodyEl.querySelector('[data-hc="host"]');
    const statusEl = bodyEl.querySelector('[data-hc="status"]');
    const simBtn = bodyEl.querySelector('[data-act="sim"]');
    const pingBtn = bodyEl.querySelector('[data-act="ping"]');
    const connBtn = bodyEl.querySelector('[data-act="connect"]');
    let latestState = initialStoreState;

    const setStatus = (msg) => {
      if (!disposed && statusEl) statusEl.textContent = msg;
    };

    const sync = (st) => {
      latestState = st;
      const d = st && st.drone;
      const isSim = Boolean((st && st.simEnabled) || String((st && st.mode) || '').toLowerCase() === 'simulator');
      const isRelay = Boolean((st && st.relayActive) || String((st && st.mode) || '').toLowerCase() === 'relay');
      const hasTele = Boolean(d && d.fly_state);

      if (modeEl) {
        if (isSim) {
          modeEl.textContent = '3D SIMULATOR';
          modeEl.className = 'hud-hc-v is-cyan';
        } else if (isRelay && hasTele) {
          modeEl.textContent = 'CLOUD RELAY';
          modeEl.className = 'hud-hc-v is-cyan';
        } else if (hasTele) {
          modeEl.textContent = 'DIRECT LINK';
          modeEl.className = 'hud-hc-v is-ok';
        } else {
          modeEl.textContent = 'STANDBY';
          modeEl.className = 'hud-hc-v is-warn';
        }
      }

      const bv = d ? Number(d.battery_v) : NaN;
      if (battEl) {
        if (Number.isFinite(bv) && bv > 0) {
          battEl.textContent = `${bv.toFixed(2)} В`;
          battEl.className = `hud-hc-v ${bv < 7.42 ? 'is-err' : (bv < 7.6 ? 'is-warn' : 'is-ok')}`;
        } else {
          battEl.textContent = '--.-- В';
          battEl.className = 'hud-hc-v';
        }
      }

      const ssid = st && st.wifiCurrent && st.wifiCurrent.ssid
        ? String(st.wifiCurrent.ssid)
        : (Array.isArray(st && st.wifiNetworks) && st.wifiNetworks.length > 0
          ? `${st.wifiNetworks.length} СЕТЕЙ`
          : 'ОЖИДАНИЕ');
      if (ssidEl) ssidEl.textContent = ssid;
      if (hostEl) hostEl.textContent = String((st && st.host) || '10.42.0.1');
      if (simBtn) {
        simBtn.classList.toggle('is-active', isSim);
        simBtn.textContent = isSim ? '3D-СИМ: ВКЛ' : 'ВКЛ 3D-СИМ';
      }
    };

    if (simBtn) {
      simBtn.addEventListener('click', async (ev) => {
        ev.stopPropagation();
        const next = !(latestState && latestState.simEnabled);
        setStatus(next ? 'Запуск двухкамерного 3D-симулятора...' : 'Остановка 3D-симулятора...');
        const res = await quickApiCall('/api/sim/toggle', { body: { enabled: next } });
        setStatus(res && res.ok !== false
          ? (next ? '3D-Симулятор активирован (MAIN + OPT)' : '3D-Симулятор отключён')
          : `Ошибка: ${(res && res.error) || 'не удалось переключить'}`);
      });
    }

    if (pingBtn) {
      pingBtn.addEventListener('click', async (ev) => {
        ev.stopPropagation();
        setStatus('Диагностика связи и сканирование Wi-Fi эфира...');
        const [health, wifi] = await Promise.all([
          quickApiCall('/api/health', { method: 'GET', timeoutMs: 6000 }),
          quickApiCall('/api/wifi/scan?force=1', { method: 'GET', timeoutMs: 14000 })
        ]);
        const nets = (wifi && Array.isArray(wifi.networks)) ? wifi.networks.length : 0;
        const okHealth = health && health.ok !== false;
        setStatus(okHealth
          ? `Станция ONLINE · Найдено Wi-Fi сетей: ${nets}`
          : 'Станция недоступна — проверьте сервер');
      });
    }

    if (connBtn) {
      connBtn.addEventListener('click', async (ev) => {
        ev.stopPropagation();
        const host = (latestState && latestState.host) || '10.42.0.1';
        setStatus(`Подключение к борту ${host}...`);
        const res = await quickApiCall('/api/drone/connect', {
          body: { host },
          timeoutMs: 25000
        });
        setStatus(res && res.ok !== false
          ? `Связь с бортом ${host} установлена`
          : `${(res && res.error) || 'Борт не отвечает — проверьте Wi-Fi Pioneer'}`);
      });
    }

    sync(initialStoreState);
    return {
      update: sync,
      cleanup() {
        disposed = true;
      }
    };
  }

  if (hotspotId === 'cam_main' || hotspotId === 'cam_opt') {
    const isOpt = hotspotId === 'cam_opt';
    const streamEndpoint = isOpt ? '/stream/opt' : '/stream/main';
    const sensorLabel = isOpt ? 'OV9281 · НАДИР −90°' : 'OV13B10 · ПОДВЕС';

    bodyEl.innerHTML = `
      <div class="hud-hc-stream" data-hc="viewport">
        <img alt="${escapeHtml(sensorLabel)}" data-stream-kind="${isOpt ? 'opt' : 'main'}" />
        <div class="hud-hc-stream-hud">
          <span class="hud-hc-tag">${escapeHtml(sensorLabel)}</span>
          <span class="hud-hc-tag" data-hc="fps">0.0 FPS</span>
        </div>
        <div class="hud-hc-stream-empty">
          <span class="hud-hc-empty-lbl">${isOpt ? 'КАНАЛ OPT −90° ОЖИДАЕТ ПОТОК' : 'КАНАЛ MAIN ОЖИДАЕТ ПОТОК'}</span>
          <button type="button" class="hud-hc-btn is-active" data-act="enable-sim">ВКЛЮЧИТЬ 3D-СИМУЛЯТОР</button>
        </div>
      </div>
      ${isOpt ? `
        <div class="hud-hc-grid">
          <div class="hud-hc-kv">
            <span class="hud-hc-k">ДАЛЬНОМЕР TOF</span>
            <span class="hud-hc-v is-cyan" data-hc="tof">--.-- М</span>
          </div>
          <div class="hud-hc-kv">
            <span class="hud-hc-k">OPTICAL FLOW</span>
            <span class="hud-hc-v" data-hc="optflow">NO_DATA</span>
          </div>
        </div>
        <div class="hud-hc-actions">
          <button type="button" class="hud-hc-btn is-primary" data-act="pin-opt">ЗАКРЕПИТЬ ЦЕЛЬ НАДИР</button>
        </div>
      ` : `
        <div class="hud-hc-actions" data-hc="gimbal-bar">
          <button type="button" class="hud-hc-btn" data-gimbal="-80">−80° НАДИР</button>
          <button type="button" class="hud-hc-btn" data-gimbal="-45">−45° ПОИСК</button>
          <button type="button" class="hud-hc-btn" data-gimbal="0">0° ГОРИЗ</button>
          <button type="button" class="hud-hc-btn" data-gimbal="15">+15° ОБЗОР</button>
        </div>
      `}
      <div class="hud-hc-status" data-hc="status"></div>
    `;

    const viewportEl = bodyEl.querySelector('[data-hc="viewport"]');
    streamImg = viewportEl ? viewportEl.querySelector('img') : null;
    const fpsEl = bodyEl.querySelector('[data-hc="fps"]');
    const statusEl = bodyEl.querySelector('[data-hc="status"]');
    const simBtn = bodyEl.querySelector('[data-act="enable-sim"]');
    const tofEl = bodyEl.querySelector('[data-hc="tof"]');
    const optFlowEl = bodyEl.querySelector('[data-hc="optflow"]');
    const pinOptBtn = bodyEl.querySelector('[data-act="pin-opt"]');
    const gimbalBtns = Array.from(bodyEl.querySelectorAll('[data-gimbal]'));

    const connectPreviewStream = (force = false) => {
      if (disposed || !streamImg) return;
      if (activeStreamSrc && !force) return;
      activeStreamSrc = `${streamEndpoint}?t=${Date.now()}`;
      streamImg.onload = () => {
        if (!disposed && viewportEl && streamImg.naturalWidth > 0) {
          viewportEl.classList.add('is-live');
        }
      };
      streamImg.onerror = () => {
        if (!disposed && viewportEl) {
          viewportEl.classList.remove('is-live');
        }
      };
      streamImg.src = activeStreamSrc;
    };

    if (simBtn) {
      simBtn.addEventListener('click', async (ev) => {
        ev.stopPropagation();
        if (statusEl) statusEl.textContent = 'Запуск видеопотока 3D-симулятора...';
        const res = await quickApiCall('/api/sim/toggle', { body: { enabled: true } });
        if (!disposed && res && res.ok !== false) {
          if (statusEl) statusEl.textContent = 'Видеопоток активирован';
          setTimeout(() => connectPreviewStream(true), 160);
        }
      });
    }

    for (let i = 0; i < gimbalBtns.length; i += 1) {
      const btn = gimbalBtns[i];
      btn.addEventListener('click', async (ev) => {
        ev.stopPropagation();
        const deg = Number(btn.getAttribute('data-gimbal'));
        if (statusEl) statusEl.textContent = `Поворот сервоподвеса ${formatSignedDeg(deg)}...`;
        const res = await quickApiCall('/api/drone/gimbal', { body: { angle: deg } });
        if (!disposed && statusEl) {
          statusEl.textContent = res && res.ok !== false
            ? `Угол подвеса установлен: ${formatSignedDeg(deg)}`
            : `${(res && res.error) || 'Нет связи с сервоприводом'}`;
        }
      });
    }

    if (pinOptBtn) {
      pinOptBtn.addEventListener('click', async (ev) => {
        ev.stopPropagation();
        const res = await quickApiCall('/api/vision/pin', { body: { camera: 'opt' } });
        if (!disposed && statusEl) {
          statusEl.textContent = res && res.ok !== false
            ? 'Координаты цели под дроном зафиксированы на карте'
            : `${(res && res.error) || 'Не удалось зафиксировать цель'}`;
        }
      });
    }

    const sync = (st) => {
      const d = st && st.drone;
      const v = st && st.vision;
      const live = isCameraFeedLive(isOpt ? 'opt' : 'main', st);

      if (live) {
        connectPreviewStream(false);
      } else if (activeStreamSrc) {
        detachStream();
        if (viewportEl) viewportEl.classList.remove('is-live');
      }

      const rawFps = isOpt
        ? Number((v && v.opt_fps) ?? (d && d.opt_camera_fps) ?? 0)
        : Number((v && v.main_fps) ?? (d && d.camera_fps) ?? 0);
      if (fpsEl) {
        const val = live ? (Number.isFinite(rawFps) ? rawFps : 0) : 0;
        fpsEl.textContent = live ? `LIVE · ${val.toFixed(1)} FPS` : 'STANDBY';
        fpsEl.classList.toggle('is-live-pill', live);
      }

      if (isOpt) {
        const dist = d && d.dist_m != null
          ? Number(d.dist_m)
          : (d && Array.isArray(d.position) ? Number(d.position[2]) : NaN);
        if (tofEl) tofEl.textContent = Number.isFinite(dist) ? `${dist.toFixed(2)} М` : '--.-- М';
        const navRaw = d && d.nav_status ? String(d.nav_status).toUpperCase() : 'NO_DATA';
        if (optFlowEl) {
          optFlowEl.textContent = navRaw;
          optFlowEl.className = `hud-hc-v ${navRaw === 'OK' ? 'is-ok' : 'is-warn'}`;
        }
      } else {
        const curDeg = d && Number.isFinite(Number(d.gimbal_deg)) ? Math.round(Number(d.gimbal_deg)) : null;
        for (let i = 0; i < gimbalBtns.length; i += 1) {
          const targetDeg = Number(gimbalBtns[i].getAttribute('data-gimbal'));
          gimbalBtns[i].classList.toggle('is-active', curDeg !== null && Math.abs(curDeg - targetDeg) <= 4);
        }
      }
    };

    sync(initialStoreState);
    return {
      update: sync,
      cleanup() {
        disposed = true;
        detachStream();
      }
    };
  }

  if (hotspotId === 'motors_front') {
    bodyEl.innerHTML = `
      <div class="hud-hc-grid">
        <div class="hud-hc-kv">
          <span class="hud-hc-k">СТАТУС ПОЛЁТА</span>
          <span class="hud-hc-v" data-hc="fly">STANDBY</span>
        </div>
        <div class="hud-hc-kv">
          <span class="hud-hc-k">ВЫСОТА TOF</span>
          <span class="hud-hc-v is-cyan" data-hc="alt">0.00 М</span>
        </div>
        <div class="hud-hc-kv">
          <span class="hud-hc-k">НЕЙРОСЕТЬ</span>
          <span class="hud-hc-v is-cyan" data-hc="yolo">YOLO26</span>
        </div>
        <div class="hud-hc-kv">
          <span class="hud-hc-k">ИНФЕРЕНС</span>
          <span class="hud-hc-v" data-hc="ms">-- МС</span>
        </div>
      </div>
      <div class="hud-hc-actions">
        <button type="button" class="hud-hc-btn is-primary" data-act="takeoff">ВЗЛЁТ 1.25 М</button>
        <button type="button" class="hud-hc-btn" data-act="patrol">СТАРТ МИССИИ</button>
        <button type="button" class="hud-hc-btn is-danger" data-act="land">ПОСАДКА</button>
      </div>
      <div class="hud-hc-status" data-hc="status"></div>
    `;

    const flyEl = bodyEl.querySelector('[data-hc="fly"]');
    const altEl = bodyEl.querySelector('[data-hc="alt"]');
    const yoloEl = bodyEl.querySelector('[data-hc="yolo"]');
    const msEl = bodyEl.querySelector('[data-hc="ms"]');
    const statusEl = bodyEl.querySelector('[data-hc="status"]');

    const takeoffBtn = bodyEl.querySelector('[data-act="takeoff"]');
    const patrolBtn = bodyEl.querySelector('[data-act="patrol"]');
    const landBtn = bodyEl.querySelector('[data-act="land"]');

    if (takeoffBtn) {
      takeoffBtn.addEventListener('click', async (ev) => {
        ev.stopPropagation();
        if (statusEl) statusEl.textContent = 'Команда взлёта на 1.25 м...';
        const res = await quickApiCall('/api/drone/flight/takeoff', { body: { altitude_m: 1.25 } });
        if (!disposed && statusEl) {
          statusEl.textContent = res && res.ok !== false
            ? 'Взлёт на 1.25 м выполняется'
            : `${(res && res.error) || 'Включите борт или 3D-симулятор'}`;
        }
      });
    }

    if (patrolBtn) {
      patrolBtn.addEventListener('click', async (ev) => {
        ev.stopPropagation();
        if (statusEl) statusEl.textContent = 'Запуск патрульной миссии (6 секторов)...';
        const res = await quickApiCall('/api/drone/mission/start', {
          body: {
            zones: ['F', 'FR', 'BR', 'BL', 'FL', 'C'],
            altitude_m: 1.35,
            hover_s: 2.0,
            nose_first: true
          }
        });
        if (!disposed && statusEl) {
          statusEl.textContent = res && res.ok !== false
            ? 'Автономная миссия запущена'
            : `${(res && res.error) || 'Не удалось запустить миссию'}`;
        }
      });
    }

    if (landBtn) {
      landBtn.addEventListener('click', async (ev) => {
        ev.stopPropagation();
        if (statusEl) statusEl.textContent = 'Двухступенчатая мягкая посадка...';
        const res = await quickApiCall('/api/drone/mission/stop', { body: {} });
        if (!disposed && statusEl) {
          statusEl.textContent = res && res.ok !== false
            ? 'Мягкая посадка инициирована (без дизарма в воздухе)'
            : `${(res && res.error) || 'Ошибка команды посадки'}`;
        }
      });
    }

    const sync = (st) => {
      const d = st && st.drone;
      const v = st && st.vision;
      const fs = d && d.fly_state ? String(d.fly_state).toUpperCase() : 'STANDBY';
      if (flyEl) {
        flyEl.textContent = fs;
        flyEl.className = `hud-hc-v ${fs === 'ON_LAND' || fs === 'STANDBY' ? '' : 'is-ok'}`;
      }
      const dist = d && d.dist_m != null
        ? Number(d.dist_m)
        : (d && Array.isArray(d.position) ? Number(d.position[2]) : 0);
      if (altEl) altEl.textContent = `${(Number.isFinite(dist) ? dist : 0).toFixed(2)} М`;
      if (yoloEl) yoloEl.textContent = formatYoloModelTag(v);
      const ms = v && Number(v.yolo_ms) > 0 ? `${Math.round(Number(v.yolo_ms))} МС` : '-- МС';
      if (msEl) msEl.textContent = ms;
    };

    sync(initialStoreState);
    return {
      update: sync,
      cleanup() {
        disposed = true;
      }
    };
  }

  if (hotspotId === 'motors_rear') {
    bodyEl.innerHTML = `
      <div class="hud-hc-radar-row">
        <div class="hud-hc-radar-box">
          <svg width="84" height="84" viewBox="-50 -50 100 100" aria-label="Мини-радар куба 3x3 м">
            <rect x="-42" y="-42" width="84" height="84" fill="none" stroke="rgba(232,93,36,0.48)" stroke-width="1" stroke-dasharray="3 2"/>
            <rect x="-28" y="-28" width="56" height="56" fill="none" stroke="rgba(216,226,238,0.14)" stroke-width="1"/>
            <line x1="-44" y1="0" x2="44" y2="0" stroke="rgba(216,226,238,0.14)" stroke-width="1"/>
            <line x1="0" y1="-44" x2="0" y2="44" stroke="rgba(216,226,238,0.14)" stroke-width="1"/>
            <line data-hc="heading" x1="0" y1="0" x2="0" y2="-13" stroke="#38BDF8" stroke-width="1.4"/>
            <circle data-hc="pip" cx="0" cy="0" r="3.4" fill="#E85D24" stroke="#E6EDF5" stroke-width="1"/>
          </svg>
        </div>
        <div class="hud-hc-grid" style="flex:1 1 auto;">
          <div class="hud-hc-kv">
            <span class="hud-hc-k">X / Y (КУБ)</span>
            <span class="hud-hc-v" data-hc="xy">0.00 · 0.00</span>
          </div>
          <div class="hud-hc-kv">
            <span class="hud-hc-k">ДО СЕТКИ</span>
            <span class="hud-hc-v" data-hc="net">--.-- М</span>
          </div>
          <div class="hud-hc-kv">
            <span class="hud-hc-k">КУРС YAW</span>
            <span class="hud-hc-v" data-hc="yaw">0°</span>
          </div>
          <div class="hud-hc-kv">
            <span class="hud-hc-k">АРХИВ</span>
            <span class="hud-hc-v is-cyan" data-hc="runs">0 ВЫЛЕТОВ</span>
          </div>
        </div>
      </div>
      <div class="hud-hc-actions">
        <button type="button" class="hud-hc-btn" data-act="brake">УДЕРЖАНИЕ ПОЗИЦИИ (ТОРМОЗ)</button>
      </div>
      <div class="hud-hc-status" data-hc="status"></div>
    `;

    const pipEl = bodyEl.querySelector('[data-hc="pip"]');
    const headLineEl = bodyEl.querySelector('[data-hc="heading"]');
    const xyEl = bodyEl.querySelector('[data-hc="xy"]');
    const netEl = bodyEl.querySelector('[data-hc="net"]');
    const yawEl = bodyEl.querySelector('[data-hc="yaw"]');
    const runsEl = bodyEl.querySelector('[data-hc="runs"]');
    const brakeBtn = bodyEl.querySelector('[data-act="brake"]');
    const statusEl = bodyEl.querySelector('[data-hc="status"]');

    if (brakeBtn) {
      brakeBtn.addEventListener('click', async (ev) => {
        ev.stopPropagation();
        const res = await quickApiCall('/api/drone/flight/obstacle_brake', {
          body: { reason: 'Удержание позиции из Hover HUD' }
        });
        if (!disposed && statusEl) {
          statusEl.textContent = res && res.ok !== false
            ? 'Удержание текущей точки активировано'
            : `${(res && res.error) || 'Борт на земле'}`;
        }
      });
    }

    const sync = (st) => {
      const d = st && st.drone;
      const pos = (d && Array.isArray(d.position)) ? d.position : [0, 0, 0];
      const px = Number(pos[0]) || 0;
      const py = Number(pos[1]) || 0;
      const yawDeg = d && Number.isFinite(Number(d.yaw_deg ?? (d.attitude && d.attitude[2])))
        ? Number(d.yaw_deg ?? d.attitude[2])
        : 0;

      // Отображение в кубе 3.0 x 3.0 м (масштаб: 1.5 м -> 42 px)
      const rx = Math.max(-40, Math.min(40, (py / 1.5) * 42));
      const ry = Math.max(-40, Math.min(40, -(px / 1.5) * 42));
      const rad = (yawDeg * Math.PI) / 180;
      const hx = rx + Math.sin(rad) * 12;
      const hy = ry - Math.cos(rad) * 12;

      if (pipEl) {
        pipEl.setAttribute('cx', rx.toFixed(1));
        pipEl.setAttribute('cy', ry.toFixed(1));
      }
      if (headLineEl) {
        headLineEl.setAttribute('x1', rx.toFixed(1));
        headLineEl.setAttribute('y1', ry.toFixed(1));
        headLineEl.setAttribute('x2', hx.toFixed(1));
        headLineEl.setAttribute('y2', hy.toFixed(1));
      }

      if (xyEl) xyEl.textContent = `${px.toFixed(2)} · ${py.toFixed(2)}`;
      const netVal = d && d.net_ahead_m != null ? Number(d.net_ahead_m) : NaN;
      if (netEl) {
        netEl.textContent = Number.isFinite(netVal) ? `${netVal.toFixed(2)} М` : '--.-- М';
        netEl.className = `hud-hc-v ${Number.isFinite(netVal) && netVal < 0.55 ? 'is-warn' : 'is-ok'}`;
      }
      if (yawEl) yawEl.textContent = formatSignedDeg(yawDeg);
      const runCount = st && Array.isArray(st.runs) ? st.runs.length : 0;
      if (runsEl) {
        runsEl.textContent = `${runCount} ${pluralizeRu(runCount, 'ВЫЛЕТ', 'ВЫЛЕТА', 'ВЫЛЕТОВ')}`;
      }
    };

    sync(initialStoreState);
    return {
      update: sync,
      cleanup() {
        disposed = true;
      }
    };
  }

  // NODE 06: rk3576_core — Карта мусора, Spatial NMS и экспорт GeoJSON
  bodyEl.innerHTML = `
    <div class="hud-hc-grid">
      <div class="hud-hc-kv">
        <span class="hud-hc-k">SPATIAL NMS</span>
        <span class="hud-hc-v is-ok" data-hc="count">0 НАХОДОК</span>
      </div>
      <div class="hud-hc-kv">
        <span class="hud-hc-k"> МОДЕЛЬ NPU</span>
        <span class="hud-hc-v is-cyan" data-hc="model">YOLO26</span>
      </div>
    </div>
    <div class="hud-hc-list" data-hc="items"></div>
    <div class="hud-hc-actions">
      <button type="button" class="hud-hc-btn is-primary" data-act="pin">ЗАФИКСИРОВАТЬ ЦЕЛЬ</button>
      <a class="hud-hc-btn" href="/api/vision/export.geojson" download="tsundere_live_map.geojson" data-act="geojson">GEOJSON ↓</a>
    </div>
    <div class="hud-hc-status" data-hc="status"></div>
  `;

  const countEl = bodyEl.querySelector('[data-hc="count"]');
  const modelEl = bodyEl.querySelector('[data-hc="model"]');
  const listEl = bodyEl.querySelector('[data-hc="items"]');
  const pinBtn = bodyEl.querySelector('[data-act="pin"]');
  const geoBtn = bodyEl.querySelector('[data-act="geojson"]');
  const statusEl = bodyEl.querySelector('[data-hc="status"]');

  if (pinBtn) {
    pinBtn.addEventListener('click', async (ev) => {
      ev.stopPropagation();
      const res = await quickApiCall('/api/vision/pin', { body: { camera: 'auto' } });
      if (!disposed && statusEl) {
        statusEl.textContent = res && res.ok !== false
          ? 'Находка добавлена на карту Spatial NMS'
          : `${(res && res.error) || 'Объекты в кадре не обнаружены'}`;
      }
    });
  }
  if (geoBtn) {
    geoBtn.addEventListener('click', (ev) => ev.stopPropagation());
  }

  let lastListSig = '';
  const sync = (st) => {
    const v = st && st.vision;
    const liveItems = v && Array.isArray(v.live_map_items) ? v.live_map_items : null;
    const runItems = st && st.selectedRunData && Array.isArray(st.selectedRunData.items)
      ? st.selectedRunData.items
      : null;
    const items = liveItems || runItems || [];
    const count = items.length;

    if (countEl) {
      countEl.textContent = `${count} ${pluralizeRu(count, 'НАХОДКА', 'НАХОДКИ', 'НАХОДОК')}`;
    }
    if (modelEl) {
      modelEl.textContent = formatYoloModelTag(v);
    }
    if (listEl) {
      const tail = items.slice(-3).reverse();
      const sig = `${count}:${tail.map((it) => `${it.label || it.cls || ''}_${it.x}_${it.y}`).join('|')}`;
      if (sig !== lastListSig) {
        lastListSig = sig;
        if (tail.length === 0) {
          listEl.innerHTML = `<div class="hud-hc-item"><span>СПИСОК НАХОДОК ПУСТ</span><span>ОЖИДАНИЕ ДЕТЕКЦИИ</span></div>`;
        } else {
          listEl.innerHTML = tail.map((it) => {
            const lbl = escapeHtml(String(it.label_ru || it.label || it.cls || 'ОБЪЕКТ').toUpperCase());
            const x = Number(it.x ?? it.world_x ?? 0);
            const y = Number(it.y ?? it.world_y ?? 0);
            const conf = Number(it.conf ?? it.confidence ?? 0);
            const confStr = conf > 0 ? ` · ${Math.round(conf * 100)}%` : '';
            return `<div class="hud-hc-item"><strong>${lbl}</strong><span>(${x.toFixed(2)}, ${y.toFixed(2)} м)${confStr}</span></div>`;
          }).join('');
        }
      }
    }
  };

  sync(initialStoreState);
  return {
    update: sync,
    cleanup() {
      disposed = true;
    }
  };
}

/* --------------------------------------------------------------------------
   2. LeaderOverlay — Диегетические 1px SVG-выноски, бейджи и Hover Quick-Card
   -------------------------------------------------------------------------- */

export class LeaderOverlay {
  constructor(
    svgEl,
    badgesContainerEl,
    { onHoverNode = null, onSelectNode = null, renderHoverCard = null } = {}
  ) {
    ensureTacticalHudStyles();

    this.svgEl = svgEl || null;
    this.badgesContainerEl = badgesContainerEl || null;
    this.onHoverNode = typeof onHoverNode === 'function' ? onHoverNode : null;
    this.onSelectNode = typeof onSelectNode === 'function' ? onSelectNode : null;
    this.renderHoverCard = typeof renderHoverCard === 'function' ? renderHoverCard : null;

    this._visible = true;
    this._localHoverId = null; // наведение на .hud-node-badge
    this._cardHoverId = null;  // наведение внутрь .hud-hover-card
    this._lastDirectHoverId = null;
    this._lastSceneHoverId = null;
    this._holdHoverId = null;
    this._holdUntilTs = 0;
    this._holdTimer = null;

    this._nodes = new Map();
    this._elToNode = new Map();
    this._projMap = new Map();
    this._openSet = new Set();
    this._lastStoreState = null;

    this._vw = typeof window !== 'undefined' ? Math.max(320, window.innerWidth || 1280) : 1280;
    this._vh = typeof window !== 'undefined' ? Math.max(240, window.innerHeight || 800) : 800;
    this._lastVw = 0;
    this._lastVh = 0;

    // Кэшируемые размеры Hover Quick-Card (обновляются только через ResizeObserver, 0 reflow в update)
    this._hoverCardEl = null;
    this._hoverCardShellEl = null;
    this._hoverCardHeadEl = null;
    this._hoverCardCodeEl = null;
    this._hoverCardMetricEl = null;
    this._hoverCardTitleEl = null;
    this._hoverCardBodyEl = null;
    this._hoverCardFootEl = null;
    this._hoverCardOpenBtn = null;
    this._hoverCardOpenLblEl = null;
    this._hoverCardOpenKeyEl = null;

    this._hoverCardW = 312;
    this._hoverCardH = 228;
    this._activeCardId = null;
    this._hoverCardSide = 'right';
    this._cardPosInitialized = false;
    this._cardSmoothX = 0;
    this._cardSmoothY = 0;
    this._lastCardTx = -1e4;
    this._lastCardTy = -1e4;
    this._hoverCardCleanup = null;
    this._hoverCardUpdater = null;
    this._hoverCardUpdaterIsWindowSig = false;
    this._lastCardMetric = '';
    this._lastCardUpdateTs = 0;
    this._lastCardModeKey = '';

    // Единый асинхронный ResizeObserver для всех бейджей и Hover Quick-Card (0 синхронных reflow!)
    this._resizeObserver = null;
    if (typeof ResizeObserver !== 'undefined') {
      this._resizeObserver = new ResizeObserver((entries) => {
        for (let i = 0; i < entries.length; i += 1) {
          const roEntry = entries[i];
          const box = extractObservedBoxSize(roEntry);
          if (!box) continue;
          if (roEntry.target === this._hoverCardEl) {
            this._hoverCardW = box.w;
            this._hoverCardH = box.h;
          } else {
            const nodeEntry = this._elToNode.get(roEntry.target);
            if (nodeEntry) {
              nodeEntry.badgeW = box.w;
              nodeEntry.badgeH = box.h;
              nodeEntry.hasMeasuredSize = true;
            }
          }
        }
      });
    }

    this._onWindowResize = () => {
      if (typeof window !== 'undefined') {
        this._vw = Math.max(320, window.innerWidth || 1280);
        this._vh = Math.max(240, window.innerHeight || 800);
      }
    };
    if (typeof window !== 'undefined') {
      window.addEventListener('resize', this._onWindowResize, { passive: true });
    }

    if (this.svgEl) {
      this.svgEl.classList.add('hud-leader-svg');
      this.svgEl.innerHTML = '';
    }
    if (this.badgesContainerEl) {
      this.badgesContainerEl.classList.add('hud-badges-layer');
      this.badgesContainerEl.innerHTML = '';
    }

    this._mountNodes();
    this._mountHoverCard();
  }

  _mountNodes() {
    const isCompact = this._vw < 700;

    for (let i = 0; i < HOTSPOT_ORDER.length; i += 1) {
      const id = HOTSPOT_ORDER[i];
      const meta = HOTSPOT_META[id];
      if (!meta) continue;

      // SVG примитивы узла (1px полилиния + импульс сигнала + засечка + вращающийся прицельный ретикул)
      const groupEl = createSvgEl('g', {
        class: 'hud-leader-group',
        'data-node-id': id
      });

      const lineEl = createSvgEl('polyline', {
        class: 'hud-leader-line',
        points: '0,0 0,0'
      });

      const pulseLineEl = createSvgEl('polyline', {
        class: 'hud-leader-pulse',
        pathLength: '100',
        points: '0,0 0,0'
      });

      const notchEl = createSvgEl('path', {
        class: 'hud-leader-notch',
        d: 'M0 0'
      });

      const reticleEl = createSvgEl('g', {
        class: 'hud-reticle'
      });
      const orbitEl = createSvgEl('circle', {
        class: 'hud-reticle-orbit',
        cx: '0',
        cy: '0',
        r: '11'
      });
      const rotorEl = createSvgEl('g', {
        class: 'hud-reticle-rotor'
      });
      const ringEl = createSvgEl('circle', {
        class: 'hud-reticle-ring',
        cx: '0',
        cy: '0',
        r: '5.5'
      });
      const crossEl = createSvgEl('path', {
        class: 'hud-reticle-cross',
        d: 'M -9.5 0 L -3.5 0 M 3.5 0 L 9.5 0 M 0 -9.5 L 0 -3.5 M 0 3.5 L 0 9.5'
      });
      rotorEl.appendChild(ringEl);
      rotorEl.appendChild(crossEl);

      const bracketsEl = createSvgEl('path', {
        class: 'hud-reticle-brackets',
        d: 'M -8 -4.5 L -8 -8 L -4.5 -8 M 4.5 -8 L 8 -8 L 8 -4.5 M 8 4.5 L 8 8 L 4.5 8 M -4.5 8 L -8 8 L -8 4.5'
      });
      const dotEl = createSvgEl('circle', {
        class: 'hud-reticle-dot',
        cx: '0',
        cy: '0',
        r: '1.75'
      });

      reticleEl.appendChild(orbitEl);
      reticleEl.appendChild(rotorEl);
      reticleEl.appendChild(bracketsEl);
      reticleEl.appendChild(dotEl);

      groupEl.appendChild(lineEl);
      groupEl.appendChild(pulseLineEl);
      groupEl.appendChild(notchEl);
      groupEl.appendChild(reticleEl);

      if (this.svgEl) {
        this.svgEl.appendChild(groupEl);
      }

      // Интерактивный технический бейдж
      const badgeEl = document.createElement('button');
      badgeEl.type = 'button';
      badgeEl.className = `hud-node-badge is-${meta.preferredSide}`;
      badgeEl.dataset.nodeId = id;
      badgeEl.dataset.hotkey = meta.key;
      badgeEl.setAttribute('aria-label', `[${meta.index}] ${meta.title}`);

      const headEl = document.createElement('span');
      headEl.className = 'hud-badge-head';

      const idxEl = document.createElement('span');
      idxEl.className = 'hud-badge-idx';
      idxEl.textContent = `[${meta.index}]`;

      const shortEl = document.createElement('span');
      shortEl.className = 'hud-badge-short';
      shortEl.textContent = meta.short;

      const pipEl = document.createElement('span');
      pipEl.className = 'hud-badge-pip';

      headEl.appendChild(idxEl);
      headEl.appendChild(shortEl);
      headEl.appendChild(pipEl);

      const initialMetric = meta.metric(null);
      const metricEl = document.createElement('span');
      metricEl.className = 'hud-badge-metric';
      metricEl.textContent = initialMetric;

      badgeEl.appendChild(headEl);
      badgeEl.appendChild(metricEl);

      badgeEl.addEventListener('pointerenter', () => {
        this._clearHoverBridgeTimer();
        this._holdHoverId = null;
        this._localHoverId = id;
        if (this.onHoverNode) this.onHoverNode(id, meta);
      });
      badgeEl.addEventListener('pointerleave', () => {
        if (this._localHoverId === id) {
          this._localHoverId = null;
          if (!this._cardHoverId) {
            if (this.onHoverNode) this.onHoverNode(null, null);
            this._armHoverBridge(id);
          }
        }
      });
      badgeEl.addEventListener('focus', () => {
        this._clearHoverBridgeTimer();
        this._holdHoverId = null;
        this._localHoverId = id;
        if (this.onHoverNode) this.onHoverNode(id, meta);
      });
      badgeEl.addEventListener('blur', () => {
        if (this._localHoverId === id) {
          this._localHoverId = null;
          if (!this._cardHoverId) {
            if (this.onHoverNode) this.onHoverNode(null, null);
            this._armHoverBridge(id);
          }
        }
      });
      badgeEl.addEventListener('pointerdown', (ev) => {
        ev.stopPropagation();
      });
      badgeEl.addEventListener('click', (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        this._selectFromHoverOrBadge(id);
      });

      if (this.badgesContainerEl) {
        this.badgesContainerEl.appendChild(badgeEl);
      }

      const nodeEntry = {
        id,
        meta,
        groupEl,
        lineEl,
        pulseLineEl,
        notchEl,
        reticleEl,
        badgeEl,
        metricEl,
        side: meta.preferredSide,
        badgeW: estimateBadgeWidth(meta.short, initialMetric, false, isCompact),
        badgeH: isCompact ? 26 : 29,
        hasMeasuredSize: false,
        smoothShelfX: 0,
        smoothShelfY: 0,
        initialized: false,
        lastMetric: initialMetric,
        lastMetricTs: 0,
        isVisibleNode: false,
        isHovered: false,
        isActive: false,
        lastAx: NaN,
        lastAy: NaN,
        lastSx: NaN,
        lastSy: NaN,
        lastBx: NaN,
        lastBy: NaN,
        lastMeasuredFlag: false,
        lastDrawnSide: ''
      };

      this._nodes.set(id, nodeEntry);
      this._elToNode.set(badgeEl, nodeEntry);

      if (this._resizeObserver) {
        this._resizeObserver.observe(badgeEl);
      }
    }
  }

  _mountHoverCard() {
    if (!this.badgesContainerEl || typeof document === 'undefined') return;

    const cardEl = document.createElement('aside');
    cardEl.className = 'hud-hover-card is-side-right';
    cardEl.setAttribute('role', 'region');
    cardEl.setAttribute('aria-label', 'Быстрый предпросмотр узла БПЛА');
    cardEl.setAttribute('aria-hidden', 'true');

    const shellEl = document.createElement('div');
    shellEl.className = 'hud-hc-shell';

    const headEl = document.createElement('header');
    headEl.className = 'hud-hc-head';
    headEl.title = 'Открыть полное окно узла';

    const identEl = document.createElement('div');
    identEl.className = 'hud-hc-ident';

    const codeRowEl = document.createElement('div');
    codeRowEl.className = 'hud-hc-code-row';

    const codeEl = document.createElement('span');
    codeEl.className = 'hud-hc-code';

    const metricEl = document.createElement('span');
    metricEl.className = 'hud-hc-metric';

    codeRowEl.appendChild(codeEl);
    codeRowEl.appendChild(metricEl);

    const titleEl = document.createElement('h4');
    titleEl.className = 'hud-hc-title';

    identEl.appendChild(codeRowEl);
    identEl.appendChild(titleEl);
    headEl.appendChild(identEl);

    const bodyEl = document.createElement('div');
    bodyEl.className = 'hud-hc-body';

    const footEl = document.createElement('footer');
    footEl.className = 'hud-hc-foot';

    const openBtn = document.createElement('button');
    openBtn.type = 'button';
    openBtn.className = 'hud-hc-open-btn';

    const openLblEl = document.createElement('span');
    openLblEl.textContent = 'ОТКРЫТЬ ПОЛНОЕ ОКНО ↗';

    const openKeyEl = document.createElement('span');
    openKeyEl.className = 'hud-hc-open-key';

    openBtn.appendChild(openLblEl);
    openBtn.appendChild(openKeyEl);
    footEl.appendChild(openBtn);

    shellEl.appendChild(headEl);
    shellEl.appendChild(bodyEl);
    shellEl.appendChild(footEl);
    cardEl.appendChild(shellEl);

    // События удержания Hover-Bridge при наведении курсора внутрь .hud-hover-card
    cardEl.addEventListener('pointerenter', () => {
      if (!this._activeCardId) return;
      this._clearHoverBridgeTimer();
      this._holdHoverId = null;
      this._cardHoverId = this._activeCardId;
      const meta = HOTSPOT_META[this._activeCardId] || null;
      if (this.onHoverNode) this.onHoverNode(this._activeCardId, meta);
    });

    cardEl.addEventListener('pointerleave', () => {
      const prevId = this._cardHoverId || this._activeCardId;
      this._cardHoverId = null;
      if (!this._localHoverId) {
        if (this.onHoverNode) this.onHoverNode(null, null);
        if (prevId) this._armHoverBridge(prevId);
      }
    });

    cardEl.addEventListener('pointerdown', (ev) => {
      ev.stopPropagation();
    });
    cardEl.addEventListener('click', (ev) => {
      ev.stopPropagation();
    });

    headEl.addEventListener('click', (ev) => {
      if (ev.target && ev.target.closest('button, a, input, select')) return;
      ev.preventDefault();
      ev.stopPropagation();
      if (this._activeCardId) {
        this._selectFromHoverOrBadge(this._activeCardId);
      }
    });

    openBtn.addEventListener('click', (ev) => {
      ev.preventDefault();
      ev.stopPropagation();
      if (this._activeCardId) {
        this._selectFromHoverOrBadge(this._activeCardId);
      }
    });

    this.badgesContainerEl.appendChild(cardEl);

    this._hoverCardEl = cardEl;
    this._hoverCardShellEl = shellEl;
    this._hoverCardHeadEl = headEl;
    this._hoverCardCodeEl = codeEl;
    this._hoverCardMetricEl = metricEl;
    this._hoverCardTitleEl = titleEl;
    this._hoverCardBodyEl = bodyEl;
    this._hoverCardFootEl = footEl;
    this._hoverCardOpenBtn = openBtn;
    this._hoverCardOpenLblEl = openLblEl;
    this._hoverCardOpenKeyEl = openKeyEl;

    if (this._resizeObserver) {
      this._resizeObserver.observe(cardEl);
    }
  }

  _clearHoverBridgeTimer() {
    if (this._holdTimer !== null) {
      clearTimeout(this._holdTimer);
      this._holdTimer = null;
    }
  }

  _armHoverBridge(hotspotId) {
    if (!hotspotId || !this._visible || this._openSet.has(hotspotId)) return;
    if (this._activeCardId !== hotspotId) return;

    this._clearHoverBridgeTimer();
    this._holdHoverId = hotspotId;
    this._holdUntilTs = nowMs() + HOVER_BRIDGE_HOLD_MS;

    this._holdTimer = setTimeout(() => {
      this._holdTimer = null;
      if (!this._localHoverId && !this._cardHoverId && !this._lastSceneHoverId) {
        const expiredId = this._holdHoverId;
        this._holdHoverId = null;
        if (expiredId) {
          const entry = this._nodes.get(expiredId);
          if (entry && entry.isHovered) {
            entry.isHovered = false;
            entry.groupEl.classList.remove('is-hovered');
            entry.badgeEl.classList.remove('is-hovered');
          }
        }
        this._setHoverCardNode(null, this._lastStoreState);
      }
    }, HOVER_BRIDGE_HOLD_MS + 10);
  }

  _selectFromHoverOrBadge(hotspotId) {
    const meta = HOTSPOT_META[hotspotId] || null;
    const hadLocalOrCardHover = (this._cardHoverId === hotspotId || this._localHoverId === hotspotId);

    this._clearHoverBridgeTimer();
    this._holdHoverId = null;
    this._cardHoverId = null;
    this._localHoverId = null;
    this._lastDirectHoverId = null;

    // Сразу освобождаем MJPEG-превью Hover-карточки перед открытием полноценного HUD-окна
    this._setHoverCardNode(null, this._lastStoreState);

    if (hadLocalOrCardHover && this.onHoverNode) {
      this.onHoverNode(null, null);
    }
    if (this.onSelectNode) {
      this.onSelectNode(hotspotId, meta);
    }
  }

  _cleanupActiveHoverCard() {
    if (typeof this._hoverCardCleanup === 'function') {
      try {
        this._hoverCardCleanup(this._hoverCardBodyEl);
      } catch (err) {
        console.error('[LeaderOverlay.hoverCardCleanup]', err);
      }
    }
    this._hoverCardCleanup = null;
    this._hoverCardUpdater = null;
    this._hoverCardUpdaterIsWindowSig = false;

    if (this._hoverCardBodyEl) {
      releaseMjpegImages(this._hoverCardBodyEl);
      this._hoverCardBodyEl.innerHTML = '';
    }
  }

  _computeCardModeKey(storeState) {
    if (!storeState) return 'null';
    const mode = String(storeState.mode || 'offline');
    const sim = Boolean(storeState.simEnabled);
    return `${mode}:${sim ? 1 : 0}`;
  }

  _mountHoverCardContent(hotspotId, meta, storeState) {
    if (!this._hoverCardBodyEl) return;
    this._cleanupActiveHoverCard();

    const useCustomRenderer = typeof this.renderHoverCard === 'function';
    const cardApi = {
      id: hotspotId,
      meta,
      openWindow: () => this._selectFromHoverOrBadge(hotspotId),
      openFullWindow: () => this._selectFromHoverOrBadge(hotspotId),
      close: () => this.closeHoverCard()
    };

    let res = null;
    if (useCustomRenderer) {
      try {
        res = this.renderHoverCard(hotspotId, this._hoverCardBodyEl, storeState, cardApi);
      } catch (err) {
        console.error(`[LeaderOverlay.renderHoverCard:${hotspotId}]`, err);
      }
    } else {
      res = buildDefaultNodeHoverCard(hotspotId, this._hoverCardBodyEl, storeState);
    }

    if (typeof res === 'function') {
      this._hoverCardCleanup = res;
    } else if (typeof res === 'string') {
      if (!this._hoverCardBodyEl.innerHTML) {
        this._hoverCardBodyEl.innerHTML = res;
      }
    } else if (typeof Node !== 'undefined' && res instanceof Node) {
      if (!this._hoverCardBodyEl.contains(res)) {
        this._hoverCardBodyEl.appendChild(res);
      }
    } else if (res && typeof res === 'object') {
      if (typeof res.onUpdate === 'function') {
        this._hoverCardUpdater = res.onUpdate;
        this._hoverCardUpdaterIsWindowSig = true;
      } else if (typeof res.update === 'function') {
        this._hoverCardUpdater = res.update;
        this._hoverCardUpdaterIsWindowSig = false;
      }
      const cleanupCandidate = res.cleanup || res.onUnmount || res.destroy || null;
      if (typeof cleanupCandidate === 'function') {
        this._hoverCardCleanup = cleanupCandidate.bind(res);
      }
    }

    // Умная дедупликация шапки/футера, если кастомный renderHoverCard отрисовал собственные элементы
    if (this._hoverCardFootEl && this._hoverCardOpenLblEl) {
      this._hoverCardOpenLblEl.textContent = useCustomRenderer
        ? 'ОТКРЫТЬ ПОЛНОЕ ОКНО ↗'
        : 'ОТКРЫТЬ ПАНЕЛЬ УЗЛА ↗';

      let hasCustomOpenBtn = false;
      if (useCustomRenderer) {
        if (this._hoverCardBodyEl.querySelector('[data-open-window], [data-open-full], .hud-hc-custom-open')) {
          hasCustomOpenBtn = true;
        } else {
          const btns = this._hoverCardBodyEl.querySelectorAll('button');
          for (let i = 0; i < btns.length; i += 1) {
            const txt = (btns[i].textContent || '').toUpperCase();
            if (txt.includes('ОТКРЫТЬ ПОЛНОЕ') || txt.includes('ОТКРЫТЬ ПАНЕЛЬ') || txt.includes('ПОЛНОЕ ОКНО')) {
              hasCustomOpenBtn = true;
              break;
            }
          }
        }
      }
      this._hoverCardFootEl.style.display = hasCustomOpenBtn ? 'none' : '';
    }

    if (this._hoverCardHeadEl) {
      const hasCustomHead = Boolean(
        useCustomRenderer &&
        this._hoverCardBodyEl.querySelector('[data-custom-head], .hud-hc-custom-head')
      );
      this._hoverCardHeadEl.style.display = hasCustomHead ? 'none' : '';
    }

    this._lastCardModeKey = this._computeCardModeKey(storeState);
    this._lastCardUpdateTs = nowMs();
  }

  _setHoverCardNode(nextId, storeState) {
    if (!this._hoverCardEl) return;

    if (this._activeCardId === nextId) {
      if (!nextId) return;

      const now = nowMs();
      const meta = HOTSPOT_META[nextId];
      if (meta && this._hoverCardMetricEl && (now - this._lastCardUpdateTs >= HOVER_CARD_UPDATE_THROTTLE_MS)) {
        const nextMetric = meta.metric(storeState);
        if (nextMetric !== this._lastCardMetric) {
          this._lastCardMetric = nextMetric;
          this._hoverCardMetricEl.textContent = nextMetric;
        }
      }

      if (this._hoverCardUpdater && (now - this._lastCardUpdateTs >= HOVER_CARD_UPDATE_THROTTLE_MS)) {
        this._lastCardUpdateTs = now;
        try {
          if (this._hoverCardUpdaterIsWindowSig) {
            this._hoverCardUpdater(this._hoverCardBodyEl, storeState);
          } else {
            this._hoverCardUpdater(storeState, this._hoverCardBodyEl);
          }
        } catch (err) {
          console.error(`[LeaderOverlay.hoverCardUpdate:${nextId}]`, err);
        }
      } else if (!this._hoverCardUpdater && typeof this.renderHoverCard === 'function') {
        // Если внешний колбэк не вернул updater, но переключился режим станции / симулятора — обновляем контент
        const nextModeKey = this._computeCardModeKey(storeState);
        if (nextModeKey !== this._lastCardModeKey) {
          this._mountHoverCardContent(nextId, meta, storeState);
        }
      }
      return;
    }

    // Закрытие карточки
    if (!nextId || !HOTSPOT_META[nextId]) {
      this._activeCardId = null;
      this._cardHoverId = null;
      this._cardPosInitialized = false;
      this._hoverCardEl.classList.remove('is-open');
      this._hoverCardEl.removeAttribute('data-node-id');
      this._hoverCardEl.setAttribute('aria-hidden', 'true');
      this._cleanupActiveHoverCard();
      return;
    }

    // Переключение на новый активный узел
    const meta = HOTSPOT_META[nextId];
    this._activeCardId = nextId;
    this._cardPosInitialized = false;

    if (this._hoverCardCodeEl) this._hoverCardCodeEl.textContent = meta.code;
    const metricStr = meta.metric(storeState);
    this._lastCardMetric = metricStr;
    if (this._hoverCardMetricEl) this._hoverCardMetricEl.textContent = metricStr;
    if (this._hoverCardTitleEl) this._hoverCardTitleEl.textContent = meta.title;
    if (this._hoverCardOpenKeyEl) this._hoverCardOpenKeyEl.textContent = `[${meta.key}]`;

    this._mountHoverCardContent(nextId, meta, storeState);

    this._hoverCardEl.dataset.nodeId = nextId;
    this._hoverCardEl.setAttribute('aria-hidden', 'false');
    this._hoverCardEl.classList.add('is-open');
  }

  _updateHoverCardPosition(activeItem, vw, vh) {
    if (!this._hoverCardEl || !activeItem || !this._activeCardId) return;

    const { entry } = activeItem;

    /* Карточка встаёт рядом с САМОЙ ДЕТАЛЬЮ (3D-якорь), а не у подписи:
       подпись специально отодвигается в сторону, чтобы не закрывать дрон,
       и карточка уезжала вместе с ней в угол экрана. */
    const ax = typeof entry.anchorX === 'number' ? entry.anchorX : entry.smoothShelfX;
    const ay = typeof entry.anchorY === 'number' ? entry.anchorY : entry.smoothShelfY;

    const cardW = Math.min(vw - 24, this._hoverCardW > 40 ? this._hoverCardW : (vw < 700 ? 284 : 312));
    const cardH = this._hoverCardH > 40 ? this._hoverCardH : 228;

    const padX = 14;
    const topSafe = 74;
    const botSafe = 64;
    const gap = 26;

    const roomRight = (vw - padX) - (ax + gap) - cardW;
    const roomLeft = (ax - gap) - padX - cardW;

    let rawX;
    let rawY = ay - cardH * 0.34;

    if (roomRight >= 0 && roomRight >= roomLeft) {
      rawX = ax + gap;
    } else if (roomLeft >= 0) {
      rawX = ax - gap - cardW;
    } else {
      rawX = Math.max(padX, Math.min(vw - padX - cardW, ax - cardW * 0.5));
      rawY = ay + gap + 26;
    }

    const maxX = Math.max(padX, vw - cardW - padX);
    const maxY = Math.max(topSafe, vh - cardH - botSafe);
    const clampedX = Math.max(padX, Math.min(maxX, rawX));
    const clampedY = Math.max(topSafe, Math.min(maxY, rawY));

    const side = rawX >= ax ? 'right' : 'left';

    if (this._hoverCardSide !== side) {
      this._hoverCardSide = side;
      this._hoverCardEl.classList.toggle('is-side-left', side === 'left');
      this._hoverCardEl.classList.toggle('is-side-right', side === 'right');
    }

    if (!this._cardPosInitialized) {
      this._cardSmoothX = clampedX;
      this._cardSmoothY = clampedY;
      this._cardPosInitialized = true;
    } else if (this._cardHoverId === this._activeCardId) {
      // Пока курсор находится внутри карточки — фиксируем её координаты против 3D-параллакса мыши
      this._cardSmoothX = Math.max(padX, Math.min(maxX, this._cardSmoothX));
      this._cardSmoothY = Math.max(topSafe, Math.min(maxY, this._cardSmoothY));
    } else {
      this._cardSmoothX += (clampedX - this._cardSmoothX) * 0.32;
      this._cardSmoothY += (clampedY - this._cardSmoothY) * 0.32;
    }

    if (
      !Number.isFinite(this._lastCardTx) ||
      !Number.isFinite(this._lastCardTy) ||
      Math.abs(this._cardSmoothX - this._lastCardTx) >= 0.05 ||
      Math.abs(this._cardSmoothY - this._lastCardTy) >= 0.05
    ) {
      this._lastCardTx = this._cardSmoothX;
      this._lastCardTy = this._cardSmoothY;
      this._hoverCardEl.style.transform = `translate3d(${this._cardSmoothX.toFixed(1)}px, ${this._cardSmoothY.toFixed(1)}px, 0)`;
    }
  }

  closeHoverCard() {
    this._clearHoverBridgeTimer();
    this._holdHoverId = null;
    const hadCardHover = Boolean(this._cardHoverId);
    this._cardHoverId = null;
    this._setHoverCardNode(null, this._lastStoreState);
    if (hadCardHover && !this._localHoverId && this.onHoverNode) {
      this.onHoverNode(null, null);
    }
  }

  updateHoverCard(storeState) {
    this._lastStoreState = storeState;
    if (this._activeCardId) {
      this._setHoverCardNode(this._activeCardId, storeState);
    }
  }

  setVisible(visible) {
    const next = Boolean(visible);
    if (this._visible === next) return;
    this._visible = next;
    if (this.svgEl) {
      this.svgEl.classList.toggle('hud-overlay-hidden', !next);
    }
    if (this.badgesContainerEl) {
      this.badgesContainerEl.classList.toggle('hud-overlay-hidden', !next);
    }
    if (!next) {
      this._clearHoverBridgeTimer();
      this._holdHoverId = null;
      this._lastDirectHoverId = null;
      const hadLocal = this._localHoverId !== null || this._cardHoverId !== null;
      this._localHoverId = null;
      this._cardHoverId = null;
      this._setHoverCardNode(null, this._lastStoreState);
      if (hadLocal && this.onHoverNode) {
        this.onHoverNode(null, null);
      }
    }
  }

  destroy() {
    this._clearHoverBridgeTimer();
    this._setHoverCardNode(null, null);
    if (this._resizeObserver) {
      this._resizeObserver.disconnect();
      this._resizeObserver = null;
    }
    if (typeof window !== 'undefined' && this._onWindowResize) {
      window.removeEventListener('resize', this._onWindowResize);
    }
  }

  update(projectedNodes, storeState, openWindowIds = null, hoveredId = null) {
    if (!this.svgEl || !this.badgesContainerEl) return;

    this._lastStoreState = storeState;

    const vw = this._vw;
    const vh = this._vh;

    if (vw !== this._lastVw || vh !== this._lastVh) {
      this._lastVw = vw;
      this._lastVh = vh;
      this.svgEl.setAttribute('viewBox', `0 0 ${vw} ${vh}`);
    }

    if (!this._visible) return;

    const now = nowMs();
    const projMap = fillProjectedMap(this._projMap, projectedNodes);
    const openSet = fillIdSet(this._openSet, openWindowIds);

    this._lastSceneHoverId = hoveredId || null;

    // Hover-Bridge (260 мс): приоритет у живого наведения на карточку / бейдж / 3D-узел, затем у таймера моста
    const directHoverId = this._cardHoverId || this._localHoverId || hoveredId || null;

    if (directHoverId) {
      if (this._holdHoverId && this._holdHoverId !== directHoverId) {
        this._holdHoverId = null;
      }
      this._clearHoverBridgeTimer();
      this._lastDirectHoverId = directHoverId;
    } else {
      if (this._lastDirectHoverId && !openSet.has(this._lastDirectHoverId)) {
        this._armHoverBridge(this._lastDirectHoverId);
      }
      this._lastDirectHoverId = null;

      if (this._holdHoverId && (now >= this._holdUntilTs || openSet.has(this._holdHoverId))) {
        this._holdHoverId = null;
        this._clearHoverBridgeTimer();
      }
    }

    const effectiveHoverId = directHoverId || this._holdHoverId || null;
    const isCompact = vw < 700;

    const activeItems = [];
    let sumX = 0;
    let sumY = 0;
    let minNodeX = Infinity;
    let maxNodeX = -Infinity;

    for (let i = 0; i < HOTSPOT_ORDER.length; i += 1) {
      const id = HOTSPOT_ORDER[i];
      const entry = this._nodes.get(id);
      if (!entry) continue;

      const proj = projMap.get(id);
      const nodeVisible = Boolean(
        proj &&
        proj.visible !== false &&
        Number.isFinite(Number(proj.x)) &&
        Number.isFinite(Number(proj.y)) &&
        Number(proj.x) >= -40 &&
        Number(proj.x) <= vw + 40 &&
        Number(proj.y) >= -40 &&
        Number(proj.y) <= vh + 40
      );

      const isHovered = effectiveHoverId === id;
      const isActive = openSet.has(id);
      const stateFlipped = (entry.isHovered !== isHovered) || (entry.isActive !== isActive);

      // Обновление текста метрики не чаще 1 раза в 500 мс (или мгновенно при смене hover/active)
      if (stateFlipped || entry.lastMetricTs === 0 || (now - entry.lastMetricTs >= METRIC_THROTTLE_MS)) {
        entry.lastMetricTs = now;
        const metricText = entry.meta.metric(storeState);
        if (metricText !== entry.lastMetric) {
          entry.lastMetric = metricText;
          entry.metricEl.textContent = metricText;
          if (!entry.hasMeasuredSize) {
            entry.badgeW = estimateBadgeWidth(entry.meta.short, metricText, isHovered || isActive, isCompact);
          }
        }
      }

      if (entry.isHovered !== isHovered) {
        entry.isHovered = isHovered;
        entry.groupEl.classList.toggle('is-hovered', isHovered);
        entry.badgeEl.classList.toggle('is-hovered', isHovered);
      }
      if (entry.isActive !== isActive) {
        entry.isActive = isActive;
        entry.groupEl.classList.toggle('is-active', isActive);
        entry.badgeEl.classList.toggle('is-active', isActive);
      }

      if (!entry.hasMeasuredSize && stateFlipped) {
        entry.badgeW = estimateBadgeWidth(entry.meta.short, entry.lastMetric, isHovered || isActive, isCompact);
        entry.badgeH = (isHovered || isActive) ? (isCompact ? 42 : 47) : (isCompact ? 26 : 29);
      }

      if (!nodeVisible) {
        if (entry.isVisibleNode) {
          entry.isVisibleNode = false;
          entry.groupEl.classList.remove('is-visible');
          entry.badgeEl.classList.remove('is-visible');
          entry.badgeEl.classList.add('is-hidden-node');
        }
        continue;
      }

      if (!entry.isVisibleNode) {
        entry.isVisibleNode = true;
        entry.groupEl.classList.add('is-visible');
        entry.badgeEl.classList.add('is-visible');
        entry.badgeEl.classList.remove('is-hidden-node');
      }

      const ax = Number(proj.x);
      const ay = Number(proj.y);
      sumX += ax;
      sumY += ay;
      if (ax < minNodeX) minNodeX = ax;
      if (ax > maxNodeX) maxNodeX = ax;

      const minGap = (isHovered || isActive) ? 58 : 44;
      activeItems.push({
        entry,
        anchorX: ax,
        anchorY: ay,
        projSide: proj.side === 'left' || proj.side === 'right' ? proj.side : null,
        gap: Math.max(minGap, entry.badgeH + 10),
        side: entry.side,
        idealY: ay,
        solvedY: ay
      });
    }

    if (activeItems.length === 0) {
      if (this._activeCardId) {
        this._setHoverCardNode(null, storeState);
      }
      return;
    }

    const cx = sumX / activeItems.length;
    const cy = sumY / activeItems.length;

    // Распределение узлов на левую и правую колонки с гистерезисом ±18px вокруг центра дрона
    const leftGroup = [];
    const rightGroup = [];

    for (let i = 0; i < activeItems.length; i += 1) {
      const it = activeItems[i];
      let side = it.entry.side;
      const dx = it.anchorX - cx;
      if (it.projSide) {
        side = it.projSide;
      } else if (dx < -18) {
        side = 'left';
      } else if (dx > 18) {
        side = 'right';
      } else {
        side = it.entry.side || it.entry.meta.preferredSide;
      }
      it.side = side;
      if (side === 'left') leftGroup.push(it);
      else rightGroup.push(it);
    }

    // Балансировка: не более 4 бейджей на одной стороне, чтобы исключить тесноту при любом ракурсе
    while (leftGroup.length > 4) {
      leftGroup.sort((a, b) => a.anchorX - b.anchorX);
      const moved = leftGroup.pop();
      moved.side = 'right';
      rightGroup.push(moved);
    }
    while (rightGroup.length > 4) {
      rightGroup.sort((a, b) => b.anchorX - a.anchorX);
      const moved = rightGroup.pop();
      moved.side = 'left';
      leftGroup.push(moved);
    }

    // Расчёт вертикального выноса (веер от центра дрона) и разведение коллизий по оси Y
    const topBound = Math.max(66, Math.min(96, vh * 0.10));
    const bottomBound = Math.max(topBound + 120, vh - 76);

    for (let i = 0; i < activeItems.length; i += 1) {
      const it = activeItems[i];
      const relY = it.anchorY - cy;
      it.idealY = it.anchorY + relY * 0.32;
    }

    solveVerticalCollisions(leftGroup, topBound, bottomBound);
    solveVerticalCollisions(rightGroup, topBound, bottomBound);

    // Расчёт X-координат полок для левой и правой стороны в чистой памяти с учётом кэша badgeW
    const badgeReserveW = isCompact ? 152 : 220;
    const droneSpread = isCompact ? 76 : 138;

    const baseLeftShelfX = Math.max(
      badgeReserveW,
      Math.min(cx - droneSpread, minNodeX - (isCompact ? 42 : 76))
    );
    const baseRightShelfX = Math.min(
      vw - badgeReserveW,
      Math.max(cx + droneSpread, maxNodeX + (isCompact ? 42 : 76))
    );

    const damping = 0.28;
    let hoveredCardItem = null;

    for (let i = 0; i < activeItems.length; i += 1) {
      const it = activeItems[i];
      const { entry, anchorX, anchorY, side, solvedY } = it;

      if (entry.side !== side) {
        entry.side = side;
        entry.badgeEl.classList.toggle('is-left', side === 'left');
        entry.badgeEl.classList.toggle('is-right', side === 'right');
      }

      const absDy = Math.abs(solvedY - anchorY);
      const minEdgeReserve = Math.max(isCompact ? 132 : 186, Math.ceil(entry.badgeW) + 18);
      let targetShelfX;
      if (side === 'left') {
        const desiredLeft = Math.min(baseLeftShelfX, anchorX - Math.min(115, absDy + 26));
        targetShelfX = Math.max(minEdgeReserve, Math.min(anchorX - 28, desiredLeft));
      } else {
        const desiredRight = Math.max(baseRightShelfX, anchorX + Math.min(115, absDy + 26));
        targetShelfX = Math.min(vw - minEdgeReserve, Math.max(anchorX + 28, desiredRight));
      }

      if (!entry.initialized) {
        entry.smoothShelfX = targetShelfX;
        entry.smoothShelfY = solvedY;
        entry.initialized = true;
      } else {
        entry.smoothShelfX += (targetShelfX - entry.smoothShelfX) * damping;
        entry.smoothShelfY += (solvedY - entry.smoothShelfY) * damping;
      }

      const sx = entry.smoothShelfX;
      const sy = entry.smoothShelfY;
      const dir = side === 'right' ? 1 : -1;

      const svgChanged = (
        Math.abs(anchorX - entry.lastAx) >= 0.05 ||
        Math.abs(anchorY - entry.lastAy) >= 0.05 ||
        Math.abs(sx - entry.lastSx) >= 0.05 ||
        Math.abs(sy - entry.lastSy) >= 0.05 ||
        side !== entry.lastDrawnSide
      );

      if (svgChanged) {
        entry.lastAx = anchorX;
        entry.lastAy = anchorY;
        entry.lastSx = sx;
        entry.lastSy = sy;
        entry.lastDrawnSide = side;
        entry.anchorX = anchorX;
        entry.anchorY = anchorY;

        // 1. Точное позиционирование ретикула на 3D-проекции узла
        entry.reticleEl.setAttribute('transform', `translate(${anchorX.toFixed(1)} ${anchorY.toFixed(1)})`);

        // 2. Обновление 1px полилинии и сигнального импульса с изломом 45° и горизонтальной полкой
        const pts = buildChamferedLeaderPoints(anchorX, anchorY, sx, sy, side);
        entry.lineEl.setAttribute('points', pts);
        entry.pulseLineEl.setAttribute('points', pts);

        // 3. Угловая тактическая засечка у стыка полки с бейджем
        const notchBackX = (sx - dir * 5).toFixed(1);
        const sxStr = sx.toFixed(1);
        const nyTop = (sy - 6).toFixed(1);
        const nyBot = (sy + 6).toFixed(1);
        entry.notchEl.setAttribute(
          'd',
          `M ${notchBackX} ${nyTop} L ${sxStr} ${nyTop} L ${sxStr} ${nyBot} L ${notchBackX} ${nyBot}`
        );
      }

      // 4. Аппаратное перемещение бейджа ТОЛЬКО через чистую математику в памяти и translate3d(...)
      const badgeAnchorX = side === 'right' ? sx + 6 : sx - 6;
      if (entry.hasMeasuredSize) {
        const bx = side === 'left' ? (badgeAnchorX - entry.badgeW) : badgeAnchorX;
        const by = sy - entry.badgeH * 0.5;
        if (
          !entry.lastMeasuredFlag ||
          Math.abs(bx - entry.lastBx) >= 0.05 ||
          Math.abs(by - entry.lastBy) >= 0.05
        ) {
          entry.lastMeasuredFlag = true;
          entry.lastBx = bx;
          entry.lastBy = by;
          entry.badgeEl.style.transform = `translate3d(${bx.toFixed(1)}px, ${by.toFixed(1)}px, 0)`;
        }
      } else if (
        entry.lastMeasuredFlag ||
        Math.abs(badgeAnchorX - entry.lastBx) >= 0.05 ||
        Math.abs(sy - entry.lastBy) >= 0.05
      ) {
        entry.lastMeasuredFlag = false;
        entry.lastBx = badgeAnchorX;
        entry.lastBy = sy;
        const xShiftPct = side === 'left' ? '-100%' : '0%';
        entry.badgeEl.style.transform = `translate3d(${badgeAnchorX.toFixed(1)}px, ${sy.toFixed(1)}px, 0) translate(${xShiftPct}, -50%)`;
      }

      if (effectiveHoverId === entry.id && !openSet.has(entry.id)) {
        hoveredCardItem = it;
      }
    }

    // 5. Обновление и позиционирование интерактивной Hover Quick-Card (если полное окно узла не открыто)
    if (hoveredCardItem) {
      this._setHoverCardNode(hoveredCardItem.entry.id, storeState);
      this._updateHoverCardPosition(hoveredCardItem, vw, vh);
    } else if (this._activeCardId) {
      if (this._cardHoverId && openSet.has(this._cardHoverId)) {
        this._cardHoverId = null;
        if (!this._localHoverId && this.onHoverNode) {
          this.onHoverNode(null, null);
        }
      }
      this._setHoverCardNode(null, storeState);
    }
  }
}

/* --------------------------------------------------------------------------
   3. HudWindowManager — Многооконный менеджер тактической ОС (120 FPS)
   -------------------------------------------------------------------------- */

function rectOverlapArea(a, b) {
  const xOverlap = Math.max(0, Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x));
  const yOverlap = Math.max(0, Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y));
  return xOverlap * yOverlap;
}

export class HudWindowManager {
  constructor(containerEl, { onFocusWindow = null, onCloseWindow = null } = {}) {
    ensureTacticalHudStyles();

    this.containerEl = containerEl || document.body;
    this.onFocusWindow = typeof onFocusWindow === 'function' ? onFocusWindow : null;
    this.onCloseWindow = typeof onCloseWindow === 'function' ? onCloseWindow : null;

    this._windows = new Map();
    this._elToWin = new Map();
    this._zCounter = 120;
    this._focusedId = null;
    this._lastStoreState = null;

    this._resizeObserver = null;
    if (typeof ResizeObserver !== 'undefined') {
      this._resizeObserver = new ResizeObserver((entries) => {
        for (let i = 0; i < entries.length; i += 1) {
          const box = extractObservedBoxSize(entries[i]);
          const winEntry = this._elToWin.get(entries[i].target);
          if (box && winEntry) {
            winEntry.cachedW = box.w;
            winEntry.cachedH = box.h;
          }
        }
      });
    }

    if (this.containerEl && this.containerEl !== document.body) {
      this.containerEl.classList.add('hud-wm-layer');
      this.containerEl.classList.remove('on');
    }

    this._onViewportResize = () => this._clampAllToViewport();
    if (typeof window !== 'undefined') {
      window.addEventListener('resize', this._onViewportResize);
    }
  }

  static syncControlValue(controlEl, nextValue) {
    if (!controlEl) return;
    if (typeof document !== 'undefined' && document.activeElement === controlEl) return;
    const str = String(nextValue ?? '');
    if (controlEl.value !== str) {
      controlEl.value = str;
    }
  }

  isOpen(id) {
    return this._windows.has(String(id));
  }

  getOpenIds() {
    return Array.from(this._windows.keys());
  }

  toggleWindow(id, spec = {}) {
    const key = String(id);
    if (this.isOpen(key)) {
      this.closeWindow(key);
      return false;
    }
    this.openWindow(key, spec);
    return true;
  }

  focusWindow(id) {
    const key = String(id);
    const target = this._windows.get(key);
    if (!target) return null;

    this._zCounter += 1;
    target.zIndex = this._zCounter;
    target.winEl.style.zIndex = String(target.zIndex);
    this._focusedId = key;

    for (const [winId, entry] of this._windows.entries()) {
      entry.winEl.classList.toggle('is-focused', winId === key);
    }

    if (this.onFocusWindow) {
      this.onFocusWindow(key);
    }
    return target.winEl;
  }

  openWindow(id, spec = {}) {
    const key = String(id);
    const meta = HOTSPOT_META[key] || null;
    const existing = this._windows.get(key);

    if (existing) {
      if (spec && typeof spec === 'object') {
        if (typeof spec.onUpdate === 'function') existing.spec.onUpdate = spec.onUpdate;
        if (typeof spec.onUnmount === 'function') existing.spec.onUnmount = spec.onUnmount;
      }
      if (existing.minimized) {
        this._setMinimized(existing, false);
      }
      this.focusWindow(key);
      return existing.winEl;
    }

    const vw = Math.max(320, window.innerWidth || 1280);
    const vh = Math.max(240, window.innerHeight || 800);

    const minWidth = Math.max(240, Math.min(vw - 16, Number(spec.minWidth) || 310));
    const minHeight = Math.max(150, Math.min(vh - 64, Number(spec.minHeight) || 190));
    // Окно: ширина — по панели, но не шире экрана минус поля; высота — не выше 76 % экрана
    const maxWinHeight = Math.max(minHeight, Math.round(vh * 0.76));
    const initWidth = Math.max(minWidth, Math.min(vw - 48, Number(spec.width) || 396));
    const hasExplicitHeight = Number.isFinite(Number(spec.height)) && Number(spec.height) > 0;
    const estHeight = hasExplicitHeight
      ? Math.min(maxWinHeight, Math.max(minHeight, Number(spec.height)))
      : Math.min(maxWinHeight, 430);

    // Первое размещение: половина экрана, где больше свободного места
    const preferredSide = spec.side || (meta && meta.preferredSide) || 'left';
    const pos = this._pickSidePlacement(initWidth, estHeight, preferredSide);

    const codeText = String(spec.code || (meta && meta.code) || `NODE · ${key.toUpperCase()}`);
    const titleText = String(spec.title || (meta && meta.title) || key.toUpperCase());

    const winEl = document.createElement('section');
    winEl.className = 'hud-win';
    winEl.dataset.winId = key;
    winEl.setAttribute('role', 'dialog');
    winEl.setAttribute('aria-label', titleText);
    winEl.style.left = `${pos.x}px`;
    winEl.style.top = `${pos.y}px`;
    winEl.style.width = `${initWidth}px`;
    if (hasExplicitHeight) {
      winEl.style.height = `${estHeight}px`;
    }
    winEl.style.maxHeight = `${Math.max(minHeight, vh - pos.y - 14)}px`;

    // Шапка окна 1px
    const headEl = document.createElement('header');
    headEl.className = 'hud-win-head';

    const identEl = document.createElement('div');
    identEl.className = 'hud-win-ident';

    const codeRowEl = document.createElement('div');
    codeRowEl.className = 'hud-win-code-row';

    const codeEl = document.createElement('span');
    codeEl.className = 'hud-win-code';
    codeEl.textContent = codeText;

    const metricEl = document.createElement('span');
    metricEl.className = 'hud-win-metric';
    const metricFn = typeof spec.metric === 'function' ? spec.metric : (meta && meta.metric);
    metricEl.textContent = metricFn ? metricFn(this._lastStoreState) : '';

    codeRowEl.appendChild(codeEl);
    codeRowEl.appendChild(metricEl);

    const titleEl = document.createElement('h3');
    titleEl.className = 'hud-win-title';
    titleEl.textContent = titleText;

    identEl.appendChild(codeRowEl);
    identEl.appendChild(titleEl);

    const controlsEl = document.createElement('div');
    controlsEl.className = 'hud-win-controls';

    const minBtn = document.createElement('button');
    minBtn.type = 'button';
    minBtn.className = 'hud-win-btn hud-win-min';
    minBtn.title = 'Свернуть окно';
    minBtn.setAttribute('aria-label', 'Свернуть окно');
    minBtn.textContent = '_';

    const closeBtn = document.createElement('button');
    closeBtn.type = 'button';
    closeBtn.className = 'hud-win-btn hud-win-close';
    closeBtn.title = 'Закрыть окно';
    closeBtn.setAttribute('aria-label', 'Закрыть окно');
    closeBtn.textContent = '×';

    controlsEl.appendChild(minBtn);
    controlsEl.appendChild(closeBtn);

    headEl.appendChild(identEl);
    headEl.appendChild(controlsEl);

    // Тело окна (поддержка как spec.renderContent(bodyEl), так и spec.html)
    const bodyEl = document.createElement('div');
    bodyEl.className = 'hud-win-body';
    if (typeof spec.renderContent === 'function') {
      const rendered = spec.renderContent(bodyEl);
      if (typeof rendered === 'string' && !bodyEl.innerHTML) {
        bodyEl.innerHTML = rendered;
      } else if (typeof Node !== 'undefined' && rendered instanceof Node && !bodyEl.contains(rendered)) {
        bodyEl.appendChild(rendered);
      }
    } else if (typeof spec.html === 'string' && spec.html) {
      bodyEl.innerHTML = spec.html;
    }

    // Уголок масштабирования (vector 1px grip)
    const resizeEl = document.createElement('div');
    resizeEl.className = 'hud-win-resize';
    resizeEl.title = 'Изменить размер';
    resizeEl.setAttribute('aria-hidden', 'true');

    const gripSvg = createSvgEl('svg', {
      viewBox: '0 0 12 12',
      width: '12',
      height: '12'
    });
    const gripPath = createSvgEl('path', {
      d: 'M 11 2.5 L 11 11 L 2.5 11 M 11 6.5 L 6.5 11',
      fill: 'none',
      stroke: 'currentColor',
      'stroke-width': '1'
    });
    gripSvg.appendChild(gripPath);
    resizeEl.appendChild(gripSvg);

    winEl.appendChild(headEl);
    winEl.appendChild(bodyEl);
    winEl.appendChild(resizeEl);

    const entry = {
      id: key,
      spec: { ...spec },
      meta,
      metricFn,
      lastMetric: metricEl.textContent,
      winEl,
      headEl,
      bodyEl,
      metricEl,
      minBtn,
      resizeEl,
      x: pos.x,
      y: pos.y,
      width: initWidth,
      cachedW: initWidth,
      cachedH: estHeight,
      explicitHeight: hasExplicitHeight ? estHeight : null,
      savedHeight: hasExplicitHeight ? estHeight : null,
      minWidth,
      minHeight,
      minimized: false,
      zIndex: 0,
      api: null
    };

    entry.api = {
      id: key,
      close: () => this.closeWindow(key),
      focus: () => this.focusWindow(key),
      hasFocusedControl: () => {
        const active = typeof document !== 'undefined' ? document.activeElement : null;
        return Boolean(active && bodyEl.contains(active) && /^(INPUT|SELECT|TEXTAREA)$/.test(active.tagName));
      }
    };

    // Подъём z-index по клику в любую точку окна
    winEl.addEventListener('pointerdown', () => {
      if (this._focusedId !== key) {
        this.focusWindow(key);
      }
    }, { capture: true });

    // Кнопки управления в шапке
    minBtn.addEventListener('pointerdown', (ev) => ev.stopPropagation());
    closeBtn.addEventListener('pointerdown', (ev) => ev.stopPropagation());

    minBtn.addEventListener('click', (ev) => {
      ev.preventDefault();
      ev.stopPropagation();
      this._setMinimized(entry, !entry.minimized);
    });

    closeBtn.addEventListener('click', (ev) => {
      ev.preventDefault();
      ev.stopPropagation();
      this.closeWindow(key);
    });

    headEl.addEventListener('dblclick', (ev) => {
      if (ev.target && ev.target.closest('.hud-win-controls')) return;
      this._setMinimized(entry, !entry.minimized);
    });

    this._bindDrag(entry);
    this._bindResize(entry);

    this._windows.set(key, entry);
    this._elToWin.set(winEl, entry);
    this.containerEl.appendChild(winEl);
    if (this._resizeObserver) {
      this._resizeObserver.observe(winEl);
    }
    this.focusWindow(key);
    this._scheduleDroneCheck(entry);

    if (typeof entry.spec.onMount === 'function') {
      try {
        entry.spec.onMount(bodyEl, entry.api);
      } catch (err) {
        console.error(`[HudWindowManager.onMount:${key}]`, err);
      }
    }

    if (this._lastStoreState && typeof entry.spec.onUpdate === 'function') {
      try {
        entry.spec.onUpdate(bodyEl, this._lastStoreState, entry.api);
      } catch (err) {
        console.error(`[HudWindowManager.onUpdate:${key}]`, err);
      }
    }

    return winEl;
  }

  closeWindow(id) {
    const key = String(id);
    const entry = this._windows.get(key);
    if (!entry) return false;

    if (typeof entry.spec.onUnmount === 'function') {
      try {
        entry.spec.onUnmount(entry.bodyEl, entry.api);
      } catch (err) {
        console.error(`[HudWindowManager.onUnmount:${key}]`, err);
      }
    }

    // Гарантированное освобождение любых MJPEG-сокетов внутри закрываемого окна
    releaseMjpegImages(entry.bodyEl);

    if (this._resizeObserver) {
      this._resizeObserver.unobserve(entry.winEl);
    }
    this._elToWin.delete(entry.winEl);
    entry.winEl.remove();
    this._windows.delete(key);

    if (this._focusedId === key) {
      this._focusedId = null;
      let topId = null;
      let topZ = -1;
      for (const [candId, cand] of this._windows.entries()) {
        if (cand.zIndex > topZ) {
          topZ = cand.zIndex;
          topId = candId;
        }
      }
      if (topId) {
        this.focusWindow(topId);
      }
    }

    if (this.onCloseWindow) {
      this.onCloseWindow(key);
    }
    return true;
  }

  closeAll() {
    const ids = Array.from(this._windows.keys());
    for (let i = 0; i < ids.length; i += 1) {
      this.closeWindow(ids[i]);
    }
  }

  updateAll(storeState) {
    this._lastStoreState = storeState;
    for (const [key, entry] of this._windows.entries()) {
      if (entry.metricFn) {
        const nextMetric = entry.metricFn(storeState);
        if (nextMetric !== entry.lastMetric) {
          entry.lastMetric = nextMetric;
          entry.metricEl.textContent = nextMetric;
        }
      }

      if (typeof entry.spec.onUpdate === 'function') {
        const active = typeof document !== 'undefined' ? document.activeElement : null;
        const hasFocus = Boolean(
          active &&
          entry.bodyEl.contains(active) &&
          /^(INPUT|SELECT|TEXTAREA)$/.test(active.tagName)
        );
        entry.bodyEl.dataset.hasFocusedInput = hasFocus ? '1' : '0';
        try {
          entry.spec.onUpdate(entry.bodyEl, storeState, entry.api);
        } catch (err) {
          console.error(`[HudWindowManager.updateAll:${key}]`, err);
        }
      }
    }
  }

  _setMinimized(entry, flag) {
    const next = Boolean(flag);
    if (entry.minimized === next) return;
    entry.minimized = next;
    entry.winEl.classList.toggle('is-minimized', next);
    entry.minBtn.setAttribute('aria-expanded', String(!next));

    if (next) {
      entry.savedHeight = entry.explicitHeight;
      entry.winEl.style.height = 'auto';
    } else {
      const vh = Math.max(240, window.innerHeight || 800);
      if (entry.savedHeight) {
        const restored = Math.min(entry.savedHeight, Math.max(entry.minHeight, vh - entry.y - 12));
        entry.explicitHeight = restored;
        entry.winEl.style.height = `${restored}px`;
      } else {
        entry.winEl.style.height = '';
      }
      entry.winEl.style.maxHeight = `${Math.max(entry.minHeight, vh - entry.y - 12)}px`;
    }
  }

  /* Габариты дрона на экране: берём 3D-якоря узлов из SVG-выносков.
     Нужны, чтобы окно не наезжало на модель. */
  _measureDroneBounds() {
    if (typeof document === 'undefined') return null;
    const svg = document.getElementById('leader-svg');
    if (!svg || typeof svg.querySelectorAll !== 'function') return null;
    const lines = svg.querySelectorAll('g.hud-leader-group[data-node-id] polyline.hud-leader-line');
    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity, count = 0;
    for (let i = 0; i < lines.length; i += 1) {
      const raw = (lines[i].getAttribute('points') || '').trim().split(/\s+/)[0] || '';
      const parts = raw.split(',');
      const x = parseFloat(parts[0]);
      const y = parseFloat(parts[1]);
      if (!Number.isFinite(x) || !Number.isFinite(y)) continue;
      if (x < minX) minX = x;
      if (x > maxX) maxX = x;
      if (y < minY) minY = y;
      if (y > maxY) maxY = y;
      count += 1;
    }
    if (!count) return null;
    const padX = Math.max(36, (maxX - minX) * 0.10);
    const padY = Math.max(28, (maxY - minY) * 0.12);
    return {
      x: minX - padX,
      y: minY - padY,
      w: (maxX - minX) + padX * 2,
      h: (maxY - minY) + padY * 2
    };
  }

  _windowRects(fallbackH) {
    const rects = [];
    for (const entry of this._windows.values()) {
      rects.push({
        x: entry.x,
        y: entry.y,
        w: entry.cachedW || entry.width,
        h: entry.minimized ? 44 : (entry.cachedH || entry.explicitHeight || fallbackH || 240)
      });
    }
    return rects;
  }

  /* Первое размещение окна: та половина экрана, где больше свободного места,
     отступ 24 px от краёв. Дрон считаем занимающим центр кадра. */
  _pickSidePlacement(width, height, preferredSide = 'left', forceSide = null) {
    const vw = Math.max(320, window.innerWidth || 1280);
    const vh = Math.max(240, window.innerHeight || 800);
    const margin = 24;
    const topSafe = 56;
    const botSafe = 16;

    const drone = this._measureDroneBounds();
    const others = this._windowRects(height);
    const midX = Math.round(vw / 2);

    const sides = [
      { side: 'left', x: margin, bandX: margin, bandW: Math.max(0, midX - margin) },
      { side: 'right', x: Math.max(margin, vw - width - margin), bandX: midX, bandW: Math.max(0, vw - margin - midX) }
    ];

    let best = null;
    for (const s of sides) {
      const band = { x: s.bandX, y: topSafe, w: s.bandW, h: Math.max(0, vh - topSafe - botSafe) };
      let free = band.w * band.h;
      for (const r of others) free -= rectOverlapArea(band, r);
      const rect = { x: s.x, y: topSafe, w: width, h: height };
      const over = drone ? rectOverlapArea(rect, drone) : 0;
      const fits = s.bandW >= width;
      const forced = forceSide && s.side === forceSide ? 1e9 : 0;
      const score = free - over * 3 + (fits ? 1e6 : 0) + forced + (s.side === preferredSide ? 0 : 1);
      if (!best || score > best.score) best = { side: s.side, x: s.x, score, fits, over };
    }

    // Вертикально — под уже открытые окна этой колонки
    let y = topSafe;
    for (const r of others) {
      if (r.x < best.x + width && r.x + r.w > best.x) {
        const below = r.y + r.h + 12;
        if (below > y) y = below;
      }
    }
    y = Math.max(topSafe, Math.min(y, Math.max(topSafe, vh - height - botSafe)));

    return { x: best.x, y };
  }

  /* Камера переезжает на открытый узел — после её перехода проверяем,
     не накрыло ли окно модель, и при необходимости переносим в другую половину. */
  _scheduleDroneCheck(entry) {
    if (typeof window === 'undefined' || typeof window.setTimeout !== 'function') return;
    if (this._droneCheckTimer) window.clearTimeout(this._droneCheckTimer);
    this._droneCheckTimer = window.setTimeout(() => {
      this._droneCheckTimer = null;
      const live = this._windows.get(entry.id);
      if (!live || live.minimized) return;
      const w = live.cachedW || live.width;
      const h = live.cachedH || live.explicitHeight || 240;
      const drone = this._measureDroneBounds();
      if (!drone) return;
      if (rectOverlapArea({ x: live.x, y: live.y, w, h }, drone) <= 0) return;
      const vw = Math.max(320, window.innerWidth || 1280);
      const opposite = live.x + w / 2 < vw / 2 ? 'right' : 'left';
      const alt = this._pickSidePlacement(w, h, opposite, opposite);
      if (alt.x === live.x && alt.y === live.y) return;
      live.x = alt.x;
      live.y = alt.y;
      live.winEl.style.left = `${alt.x}px`;
      live.winEl.style.top = `${alt.y}px`;
      const vh = Math.max(240, window.innerHeight || 800);
      live.winEl.style.maxHeight = `${Math.max(live.minHeight, vh - alt.y - 14)}px`;
    }, 1200);
  }

  _pickSmartPeripheralSlot(width, height, preferredSide = 'left') {
    const vw = Math.max(320, window.innerWidth || 1280);
    const vh = Math.max(240, window.innerHeight || 800);
    const padX = 18;
    const topSafe = 58;
    const botSafe = 54;

    if (vw < 860) {
      const step = (this._windows.size % 5) * 22;
      return this._clampPosition(
        Math.round((vw - width) * 0.5) + step - 22,
        topSafe + step,
        width,
        44
      );
    }

    const lowY = Math.max(topSafe + 36, vh - height - botSafe);
    const midY = Math.round((topSafe + lowY) * 0.5);

    const rawSlots = [
      { x: padX, y: topSafe, side: 'left', rank: 0 },
      { x: vw - width - padX, y: topSafe, side: 'right', rank: 0 },
      { x: padX, y: lowY, side: 'left', rank: 1 },
      { x: vw - width - padX, y: lowY, side: 'right', rank: 1 },
      { x: padX + 28, y: midY, side: 'left', rank: 2 },
      { x: vw - width - padX - 28, y: midY, side: 'right', rank: 2 },
      { x: Math.min(vw - width - padX, padX + width + 14), y: topSafe, side: 'left', rank: 3 },
      { x: Math.max(padX, vw - width * 2 - padX - 14), y: topSafe, side: 'right', rank: 3 }
    ];

    // Центральная охранная зона 3D-дрона, чтобы окна оставляли модель в центре видимой
    const droneCenterZone = {
      x: vw * 0.36,
      y: vh * 0.22,
      w: vw * 0.28,
      h: vh * 0.54
    };

    const openRects = [];
    for (const entry of this._windows.values()) {
      openRects.push({
        x: entry.x,
        y: entry.y,
        w: entry.cachedW || entry.width,
        h: entry.minimized ? 44 : (entry.cachedH || entry.explicitHeight || height)
      });
    }

    let bestSlot = rawSlots[0];
    let bestScore = Infinity;

    for (let i = 0; i < rawSlots.length; i += 1) {
      const cand = rawSlots[i];
      const clamped = this._clampPosition(cand.x, cand.y, width, 44);
      const candRect = { x: clamped.x, y: clamped.y, w: width, h: height };

      let winOverlap = 0;
      for (let j = 0; j < openRects.length; j += 1) {
        winOverlap += rectOverlapArea(candRect, openRects[j]);
        if (Math.hypot(candRect.x - openRects[j].x, candRect.y - openRects[j].y) < 28) {
          winOverlap += 50000;
        }
      }

      const centerOverlap = vw >= 1060 ? rectOverlapArea(candRect, droneCenterZone) * 0.65 : 0;
      const sidePenalty = cand.side === preferredSide ? 0 : 1800;
      const rankPenalty = cand.rank * 950;
      const totalScore = winOverlap + centerOverlap + sidePenalty + rankPenalty;

      if (totalScore < bestScore) {
        bestScore = totalScore;
        bestSlot = clamped;
      }
    }

    return bestSlot;
  }

  _clampPosition(x, y, width, minVisibleHeight = 44) {
    const vw = Math.max(320, window.innerWidth || 1280);
    const vh = Math.max(240, window.innerHeight || 800);
    const margin = 8;
    const maxX = Math.max(margin, vw - width - margin);
    const maxY = Math.max(margin, vh - minVisibleHeight - margin);
    return {
      x: Math.round(Math.max(margin, Math.min(maxX, x))),
      y: Math.round(Math.max(margin, Math.min(maxY, y)))
    };
  }

  _clampAllToViewport() {
    const vw = Math.max(320, window.innerWidth || 1280);
    const vh = Math.max(240, window.innerHeight || 800);
    for (const entry of this._windows.values()) {
      if (entry.width > vw - 16) {
        entry.width = Math.max(240, vw - 16);
        entry.cachedW = entry.width;
        entry.winEl.style.width = `${entry.width}px`;
      }
      const pos = this._clampPosition(entry.x, entry.y, entry.width, 44);
      entry.x = pos.x;
      entry.y = pos.y;
      entry.winEl.style.left = `${pos.x}px`;
      entry.winEl.style.top = `${pos.y}px`;
      entry.winEl.style.maxHeight = `${Math.max(entry.minHeight, vh - pos.y - 10)}px`;
    }
  }

  _bindDrag(entry) {
    let dragging = false;
    let activePointerId = null;
    let startClientX = 0;
    let startClientY = 0;
    let startX = 0;
    let startY = 0;
    let dragVh = 800;

    const onMove = (ev) => {
      if (!dragging || ev.pointerId !== activePointerId) return;
      const dx = ev.clientX - startClientX;
      const dy = ev.clientY - startClientY;
      const clamped = this._clampPosition(startX + dx, startY + dy, entry.width, 44);
      if (clamped.x === entry.x && clamped.y === entry.y) return;
      entry.x = clamped.x;
      entry.y = clamped.y;
      entry.winEl.style.left = `${clamped.x}px`;
      entry.winEl.style.top = `${clamped.y}px`;
      if (!entry.minimized) {
        entry.winEl.style.maxHeight = `${Math.max(entry.minHeight, dragVh - clamped.y - 10)}px`;
      }
    };

    const onUp = (ev) => {
      if (!dragging || ev.pointerId !== activePointerId) return;
      dragging = false;
      entry.winEl.classList.remove('is-dragging');
      try {
        if (entry.headEl.hasPointerCapture(activePointerId)) {
          entry.headEl.releasePointerCapture(activePointerId);
        }
      } catch {
        // Игнорируем, если pointer capture уже снят
      }
      activePointerId = null;
    };

    entry.headEl.addEventListener('pointerdown', (ev) => {
      if (ev.button !== undefined && ev.button !== 0) return;
      if (ev.target && ev.target.closest('.hud-win-controls, button')) return;
      ev.preventDefault();
      this.focusWindow(entry.id);
      dragging = true;
      activePointerId = ev.pointerId;
      startClientX = ev.clientX;
      startClientY = ev.clientY;
      startX = entry.x;
      startY = entry.y;
      dragVh = Math.max(240, window.innerHeight || 800);
      entry.winEl.classList.add('is-dragging');
      try {
        entry.headEl.setPointerCapture(ev.pointerId);
      } catch {
        // Fallback без pointer capture
      }
    });

    entry.headEl.addEventListener('pointermove', onMove);
    entry.headEl.addEventListener('pointerup', onUp);
    entry.headEl.addEventListener('pointercancel', onUp);
  }

  _bindResize(entry) {
    let resizing = false;
    let activePointerId = null;
    let startClientX = 0;
    let startClientY = 0;
    let startW = 0;
    let startH = 0;

    const onMove = (ev) => {
      if (!resizing || ev.pointerId !== activePointerId) return;
      const vw = Math.max(320, window.innerWidth || 1280);
      const vh = Math.max(240, window.innerHeight || 800);
      const maxW = Math.max(entry.minWidth, vw - entry.x - 8);
      const maxH = Math.max(entry.minHeight, vh - entry.y - 8);

      const nextW = Math.round(Math.max(entry.minWidth, Math.min(maxW, startW + (ev.clientX - startClientX))));
      const nextH = Math.round(Math.max(entry.minHeight, Math.min(maxH, startH + (ev.clientY - startClientY))));

      entry.width = nextW;
      entry.cachedW = nextW;
      entry.cachedH = nextH;
      entry.explicitHeight = nextH;
      entry.savedHeight = nextH;

      entry.winEl.style.width = `${nextW}px`;
      entry.winEl.style.height = `${nextH}px`;
      entry.winEl.style.maxHeight = `${maxH}px`;
    };

    const onUp = (ev) => {
      if (!resizing || ev.pointerId !== activePointerId) return;
      resizing = false;
      entry.winEl.classList.remove('is-dragging');
      try {
        if (entry.resizeEl.hasPointerCapture(activePointerId)) {
          entry.resizeEl.releasePointerCapture(activePointerId);
        }
      } catch {
        // Игнорируем
      }
      activePointerId = null;
    };

    entry.resizeEl.addEventListener('pointerdown', (ev) => {
      if (ev.button !== undefined && ev.button !== 0) return;
      if (entry.minimized) return;
      ev.preventDefault();
      ev.stopPropagation();
      this.focusWindow(entry.id);

      resizing = true;
      activePointerId = ev.pointerId;
      startClientX = ev.clientX;
      startClientY = ev.clientY;
      startW = entry.cachedW || entry.width;
      startH = entry.cachedH || entry.explicitHeight || entry.minHeight;
      entry.winEl.classList.add('is-dragging');
      try {
        entry.resizeEl.setPointerCapture(ev.pointerId);
      } catch {
        // Fallback
      }
    });

    entry.resizeEl.addEventListener('pointermove', onMove);
    entry.resizeEl.addEventListener('pointerup', onUp);
    entry.resizeEl.addEventListener('pointercancel', onUp);
  }
}
