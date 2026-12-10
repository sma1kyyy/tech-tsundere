/* ============================================================================
   TSUNDERE FLIGHT DECK · ground_station/gui/web/js/hotspots_hud.js
   Диегетические 1px SVG-выноски (LeaderOverlay) с защитой от коллизий по Y
   и многооконный менеджер тактической ОС (HudWindowManager) поверх 3D-сцены.
   ============================================================================ */

const SVG_NS = 'http://www.w3.org/2000/svg';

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
    title: 'СВЯЗЬ И ПОДКЛЮЧЕНИЕ',
    short: 'LINK / WI-FI',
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
    title: 'КАМЕРА MAIN + СЕРВОПОДВЕС',
    short: 'OV13B10 SERVO',
    preferredSide: 'right',
    metric(storeState) {
      const d = storeState && storeState.drone;
      const v = storeState && storeState.vision;
      const angleStr = d && d.gimbal_deg !== undefined ? formatSignedDeg(d.gimbal_deg) : '--°';
      const rawFps = v && Number.isFinite(Number(v.main_fps))
        ? Number(v.main_fps)
        : (d && Number.isFinite(Number(d.camera_fps)) ? Number(d.camera_fps) : 0);
      const isLive = Boolean(
        (storeState && storeState.simEnabled) ||
        (v && (v.main_connected || v.stream_connected)) ||
        (d && d.camera_ok)
      );
      const fpsStr = `${(isLive ? rawFps : 0).toFixed(1)} FPS`;
      return `${angleStr} · ${fpsStr}`;
    }
  },

  cam_opt: {
    id: 'cam_opt',
    index: '03',
    key: '3',
    code: 'NODE 03 · OV9281/VI5300',
    title: 'КАМЕРА OPT (НАДИР −90°)',
    short: 'OV9281 NADIR',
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
      const isLive = Boolean(
        (storeState && storeState.simEnabled) ||
        (v && (v.opt_connected || v.opt_stream_connected)) ||
        (d && d.opt_camera_ok)
      );
      const fpsStr = `${(isLive ? rawFps : 0).toFixed(1)} FPS`;
      return `${distStr} · ${fpsStr}`;
    }
  },

  motors_front: {
    id: 'motors_front',
    index: '04',
    key: '4',
    code: 'NODE 04 · PROPULSION/AI',
    title: 'УПРАВЛЕНИЕ ПОЛЁТОМ, МИССИЯ И ИИ',
    short: 'FLIGHT & YOLO26',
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
    title: 'ТЕЛЕМЕТРИЯ, ГЕОФЕНСИНГ 3×3×3 М И АРХИВ',
    short: '6-DOF & BLACKBOX',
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
    title: 'КАРТА МУСОРА И ОРТОФОТОПЛАН',
    short: 'RK3576 MAP/GIS',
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
    .hud-leader-notch,
    .hud-reticle-ring,
    .hud-reticle-cross,
    .hud-reticle-brackets {
      fill: none;
      stroke-width: 1px;
      vector-effect: non-scaling-stroke;
      shape-rendering: geometricPrecision;
    }

    .hud-leader-line {
      stroke: var(--ink, #16150F);
      stroke-opacity: 0.36;
      transition: stroke 0.2s ease, stroke-opacity 0.2s ease;
    }
    .hud-leader-notch {
      stroke: var(--ink, #16150F);
      stroke-opacity: 0.52;
      transition: stroke 0.2s ease, stroke-opacity 0.2s ease;
    }
    .hud-reticle-ring {
      stroke: var(--ink, #16150F);
      stroke-opacity: 0.55;
      transition: stroke 0.2s ease, stroke-opacity 0.2s ease;
    }
    .hud-reticle-cross {
      stroke: var(--ink, #16150F);
      stroke-opacity: 0.65;
      transition: stroke 0.2s ease, stroke-opacity 0.2s ease;
    }
    .hud-reticle-dot {
      fill: var(--ink, #16150F);
      transition: fill 0.2s ease;
    }
    .hud-reticle-brackets {
      stroke: var(--accent, #D2511C);
      stroke-opacity: 0;
      transition: stroke-opacity 0.2s ease;
    }

    .hud-leader-group.is-hovered .hud-leader-line,
    .hud-leader-group.is-active .hud-leader-line {
      stroke: var(--accent, #D2511C);
      stroke-opacity: 0.92;
    }
    .hud-leader-group.is-hovered .hud-leader-notch,
    .hud-leader-group.is-active .hud-leader-notch,
    .hud-leader-group.is-hovered .hud-reticle-ring,
    .hud-leader-group.is-active .hud-reticle-ring,
    .hud-leader-group.is-hovered .hud-reticle-cross,
    .hud-leader-group.is-active .hud-reticle-cross {
      stroke: var(--accent, #D2511C);
      stroke-opacity: 1;
    }
    .hud-leader-group.is-hovered .hud-reticle-dot,
    .hud-leader-group.is-active .hud-reticle-dot {
      fill: var(--accent, #D2511C);
    }
    .hud-leader-group.is-hovered .hud-reticle-brackets,
    .hud-leader-group.is-active .hud-reticle-brackets {
      stroke-opacity: 0.95;
    }

    .hud-badges-layer {
      transition: opacity 0.28s cubic-bezier(.22,.61,.24,1);
    }

    .hud-node-badge {
      position: absolute;
      left: 0;
      top: 0;
      appearance: none;
      margin: 0;
      padding: 6px 10px 5px;
      background: var(--card-solid, #FBF9F4);
      border: 1px solid var(--line-2, rgba(22, 21, 15, 0.26));
      color: var(--ink, #16150F);
      font-family: var(--mono, "IBM Plex Mono", ui-monospace, monospace);
      text-align: left;
      cursor: pointer;
      pointer-events: auto;
      user-select: none;
      box-shadow: var(--shadow, 0 1px 2px rgba(22,21,15,.06), 0 10px 26px -10px rgba(22,21,15,.20));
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
      border-color: var(--accent, #D2511C);
      background: #FFFFFF;
    }
    .hud-node-badge.is-active::before {
      content: "";
      position: absolute;
      top: -1px;
      bottom: -1px;
      width: 2px;
      background: var(--accent, #D2511C);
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
      color: var(--accent, #D2511C);
      font-weight: 600;
      letter-spacing: 0.08em;
    }
    .hud-badge-short {
      color: var(--ink, #16150F);
    }
    .hud-badge-pip {
      width: 5px;
      height: 5px;
      border: 1px solid var(--line-2, rgba(22, 21, 15, 0.35));
      background: transparent;
      flex: 0 0 auto;
      transition: background-color 0.18s ease, border-color 0.18s ease;
    }
    .hud-node-badge.is-hovered .hud-badge-pip,
    .hud-node-badge.is-active .hud-badge-pip {
      background: var(--accent, #D2511C);
      border-color: var(--accent, #D2511C);
    }

    .hud-badge-metric {
      font-size: 9.5px;
      font-weight: 500;
      line-height: 1.2;
      letter-spacing: 0.06em;
      color: var(--ink-2, #4B4840);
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
      border-top-color: var(--line, rgba(22, 21, 15, 0.13));
    }

    /* ---------------- HUD WINDOW MANAGER ---------------- */

    .hud-wm-layer {
      pointer-events: none !important;
    }

    .hud-win {
      position: fixed;
      left: 20px;
      top: 64px;
      display: flex;
      flex-direction: column;
      background: var(--card, rgba(252, 250, 245, 0.95));
      backdrop-filter: blur(14px) saturate(1.08);
      -webkit-backdrop-filter: blur(14px) saturate(1.08);
      border: 1px solid var(--line-2, rgba(22, 21, 15, 0.28));
      box-shadow: var(--shadow-lg, 0 2px 6px rgba(22,21,15,.08), 0 32px 72px -24px rgba(22,21,15,.36));
      color: var(--ink, #16150F);
      pointer-events: auto;
      overflow: hidden;
      transition: border-color 0.18s ease, box-shadow 0.18s ease;
    }
    .hud-win.is-focused {
      border-color: rgba(210, 81, 28, 0.68);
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
      background: var(--accent, #D2511C);
    }

    .hud-win-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      padding: 8px 10px 8px 12px;
      border-bottom: 1px solid var(--line, rgba(22, 21, 15, 0.14));
      background: var(--card-solid, #FBF9F4);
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
      color: var(--accent, #D2511C);
      white-space: nowrap;
    }
    .hud-win-metric {
      font: 500 9px/1 var(--mono, "IBM Plex Mono", monospace);
      letter-spacing: 0.06em;
      color: var(--ink-3, #868175);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .hud-win-title {
      margin: 0;
      font: 700 11.5px/1.2 var(--sans, "Manrope", sans-serif);
      letter-spacing: 0.04em;
      text-transform: uppercase;
      color: var(--ink, #16150F);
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
      border: 1px solid var(--line, rgba(22, 21, 15, 0.15));
      color: var(--ink-2, #4B4840);
      font: 500 13px/1 var(--mono, "IBM Plex Mono", monospace);
      cursor: pointer;
      transition: border-color 0.15s ease, color 0.15s ease, background-color 0.15s ease;
    }
    .hud-win-btn:hover {
      border-color: var(--ink, #16150F);
      color: var(--ink, #16150F);
      background: var(--paper, #EDE9E1);
    }
    .hud-win-close:hover {
      border-color: var(--accent, #D2511C);
      background: var(--accent, #D2511C);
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
      color: var(--ink-3, #868175);
      cursor: nwse-resize;
      touch-action: none;
      user-select: none;
      z-index: 3;
    }
    .hud-win-resize:hover {
      color: var(--accent, #D2511C);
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
    }
  `;

  document.head.prepend(styleEl);
}

/* --------------------------------------------------------------------------
   Утилиты нормализации входных коллекций для LeaderOverlay
   -------------------------------------------------------------------------- */

function normalizeProjectedMap(projectedNodes) {
  const map = new Map();
  if (!projectedNodes) return map;

  if (projectedNodes instanceof Map) {
    for (const [k, val] of projectedNodes.entries()) {
      if (val && typeof val === 'object') {
        map.set(String(k), val);
      }
    }
    return map;
  }

  if (Array.isArray(projectedNodes)) {
    for (let i = 0; i < projectedNodes.length; i += 1) {
      const item = projectedNodes[i];
      if (item && typeof item === 'object' && item.id) {
        map.set(String(item.id), item);
      }
    }
    return map;
  }

  if (typeof projectedNodes === 'object') {
    const keys = Object.keys(projectedNodes);
    for (let i = 0; i < keys.length; i += 1) {
      const key = keys[i];
      const val = projectedNodes[key];
      if (val && typeof val === 'object') {
        map.set(key, val);
      }
    }
  }

  return map;
}

function normalizeIdSet(openWindowIds) {
  const set = new Set();
  if (!openWindowIds) return set;
  if (openWindowIds instanceof Set) return openWindowIds;
  if (Array.isArray(openWindowIds)) {
    for (let i = 0; i < openWindowIds.length; i += 1) {
      if (openWindowIds[i]) set.add(String(openWindowIds[i]));
    }
    return set;
  }
  if (typeof openWindowIds === 'object') {
    for (const [k, v] of Object.entries(openWindowIds)) {
      if (v) set.add(k);
    }
  }
  return set;
}

function createSvgEl(tag, attrs = {}) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) {
    el.setAttribute(k, String(v));
  }
  return el;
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
   2. LeaderOverlay — Диегетические 1px SVG-выноски и технические бейджи
   -------------------------------------------------------------------------- */

export class LeaderOverlay {
  constructor(svgEl, badgesContainerEl, { onHoverNode = null, onSelectNode = null } = {}) {
    ensureTacticalHudStyles();

    this.svgEl = svgEl || null;
    this.badgesContainerEl = badgesContainerEl || null;
    this.onHoverNode = typeof onHoverNode === 'function' ? onHoverNode : null;
    this.onSelectNode = typeof onSelectNode === 'function' ? onSelectNode : null;

    this._visible = true;
    this._localHoverId = null;
    this._nodes = new Map();
    this._lastVw = 0;
    this._lastVh = 0;

    if (this.svgEl) {
      this.svgEl.classList.add('hud-leader-svg');
      this.svgEl.innerHTML = '';
    }
    if (this.badgesContainerEl) {
      this.badgesContainerEl.classList.add('hud-badges-layer');
      this.badgesContainerEl.innerHTML = '';
    }

    this._mountNodes();
  }

  _mountNodes() {
    for (let i = 0; i < HOTSPOT_ORDER.length; i += 1) {
      const id = HOTSPOT_ORDER[i];
      const meta = HOTSPOT_META[id];
      if (!meta) continue;

      // SVG примитивы узла (1px полилиния + угловая засечка + ретикул-перекрестие)
      const groupEl = createSvgEl('g', {
        class: 'hud-leader-group',
        'data-node-id': id
      });

      const lineEl = createSvgEl('polyline', {
        class: 'hud-leader-line',
        points: '0,0 0,0'
      });

      const notchEl = createSvgEl('path', {
        class: 'hud-leader-notch',
        d: 'M0 0'
      });

      const reticleEl = createSvgEl('g', {
        class: 'hud-reticle'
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

      reticleEl.appendChild(ringEl);
      reticleEl.appendChild(crossEl);
      reticleEl.appendChild(bracketsEl);
      reticleEl.appendChild(dotEl);

      groupEl.appendChild(lineEl);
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

      const metricEl = document.createElement('span');
      metricEl.className = 'hud-badge-metric';
      metricEl.textContent = meta.metric(null);

      badgeEl.appendChild(headEl);
      badgeEl.appendChild(metricEl);

      badgeEl.addEventListener('pointerenter', () => {
        this._localHoverId = id;
        if (this.onHoverNode) this.onHoverNode(id, meta);
      });
      badgeEl.addEventListener('pointerleave', () => {
        if (this._localHoverId === id) {
          this._localHoverId = null;
          if (this.onHoverNode) this.onHoverNode(null, null);
        }
      });
      badgeEl.addEventListener('focus', () => {
        this._localHoverId = id;
        if (this.onHoverNode) this.onHoverNode(id, meta);
      });
      badgeEl.addEventListener('blur', () => {
        if (this._localHoverId === id) {
          this._localHoverId = null;
          if (this.onHoverNode) this.onHoverNode(null, null);
        }
      });
      badgeEl.addEventListener('pointerdown', (ev) => {
        ev.stopPropagation();
      });
      badgeEl.addEventListener('click', (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        if (this.onSelectNode) this.onSelectNode(id, meta);
      });

      if (this.badgesContainerEl) {
        this.badgesContainerEl.appendChild(badgeEl);
      }

      this._nodes.set(id, {
        id,
        meta,
        groupEl,
        lineEl,
        notchEl,
        reticleEl,
        badgeEl,
        metricEl,
        side: meta.preferredSide,
        smoothShelfX: 0,
        smoothShelfY: 0,
        initialized: false,
        lastMetric: '',
        isVisibleNode: false,
        isHovered: false,
        isActive: false
      });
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
    if (!next && this._localHoverId !== null) {
      this._localHoverId = null;
      if (this.onHoverNode) this.onHoverNode(null, null);
    }
  }

  update(projectedNodes, storeState, openWindowIds = null, hoveredId = null) {
    if (!this.svgEl || !this.badgesContainerEl) return;

    const vw = Math.max(320, window.innerWidth || 1280);
    const vh = Math.max(240, window.innerHeight || 800);

    if (vw !== this._lastVw || vh !== this._lastVh) {
      this._lastVw = vw;
      this._lastVh = vh;
      this.svgEl.setAttribute('viewBox', `0 0 ${vw} ${vh}`);
    }

    if (!this._visible) return;

    const projMap = normalizeProjectedMap(projectedNodes);
    const openSet = normalizeIdSet(openWindowIds);
    const effectiveHoverId = hoveredId || this._localHoverId || null;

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

      const metricText = entry.meta.metric(storeState);
      if (metricText !== entry.lastMetric) {
        entry.lastMetric = metricText;
        entry.metricEl.textContent = metricText;
      }

      const isHovered = effectiveHoverId === id;
      const isActive = openSet.has(id);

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

      activeItems.push({
        entry,
        anchorX: ax,
        anchorY: ay,
        projSide: proj.side === 'left' || proj.side === 'right' ? proj.side : null,
        gap: (isHovered || isActive) ? 58 : 44,
        side: entry.side,
        idealY: ay,
        solvedY: ay
      });
    }

    if (activeItems.length === 0) return;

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

    // Расчёт X-координат полок для левой и правой стороны с учётом габарита бейджа
    const isCompact = vw < 700;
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

    for (let i = 0; i < activeItems.length; i += 1) {
      const it = activeItems[i];
      const { entry, anchorX, anchorY, side, solvedY } = it;

      if (entry.side !== side) {
        entry.side = side;
        entry.badgeEl.classList.toggle('is-left', side === 'left');
        entry.badgeEl.classList.toggle('is-right', side === 'right');
      }

      const absDy = Math.abs(solvedY - anchorY);
      let targetShelfX;
      if (side === 'left') {
        const desiredLeft = Math.min(baseLeftShelfX, anchorX - Math.min(115, absDy + 26));
        targetShelfX = Math.max(isCompact ? 132 : 186, Math.min(anchorX - 28, desiredLeft));
      } else {
        const desiredRight = Math.max(baseRightShelfX, anchorX + Math.min(115, absDy + 26));
        targetShelfX = Math.min(vw - (isCompact ? 132 : 186), Math.max(anchorX + 28, desiredRight));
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

      // 1. Точное позиционирование ретикула на 3D-проекции узла
      entry.reticleEl.setAttribute('transform', `translate(${anchorX.toFixed(1)} ${anchorY.toFixed(1)})`);

      // 2. Обновление 1px полилинии с изломом 45° и горизонтальной полкой
      entry.lineEl.setAttribute('points', buildChamferedLeaderPoints(anchorX, anchorY, sx, sy, side));

      // 3. Угловая тактическая засечка у стыка полки с бейджем
      const notchBackX = (sx - dir * 5).toFixed(1);
      const sxStr = sx.toFixed(1);
      const nyTop = (sy - 6).toFixed(1);
      const nyBot = (sy + 6).toFixed(1);
      entry.notchEl.setAttribute(
        'd',
        `M ${notchBackX} ${nyTop} L ${sxStr} ${nyTop} L ${sxStr} ${nyBot} L ${notchBackX} ${nyBot}`
      );

      // 4. Аппаратное перемещение бейджа без пересоздания DOM и без reflow
      const badgeAnchorX = side === 'right' ? sx + 6 : sx - 6;
      const xShiftPct = side === 'left' ? '-100%' : '0%';
      entry.badgeEl.style.transform = `translate3d(${badgeAnchorX.toFixed(1)}px, ${sy.toFixed(1)}px, 0) translate(${xShiftPct}, -50%)`;
    }
  }
}

/* --------------------------------------------------------------------------
   3. HudWindowManager — Многооконный менеджер тактической ОС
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
    this._zCounter = 120;
    this._focusedId = null;
    this._lastStoreState = null;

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
    const initWidth = Math.max(minWidth, Math.min(vw - 24, Number(spec.width) || 396));
    const hasExplicitHeight = Number.isFinite(Number(spec.height)) && Number(spec.height) > 0;
    const estHeight = hasExplicitHeight
      ? Math.max(minHeight, Math.min(vh - 76, Number(spec.height)))
      : Math.min(vh - 96, 430);

    const preferredSide = spec.side || (meta && meta.preferredSide) || 'left';
    const hasExplicitCoords = Number.isFinite(Number(spec.x)) && Number.isFinite(Number(spec.y));
    const slotOccupied = hasExplicitCoords && Array.from(this._windows.values()).some(
      (w) => Math.hypot(w.x - Number(spec.x), w.y - Number(spec.y)) < 90
    );
    const pos = (hasExplicitCoords && !slotOccupied)
      ? this._clampPosition(Number(spec.x), Number(spec.y), initWidth, 42)
      : this._pickSmartPeripheralSlot(initWidth, estHeight, slotOccupied ? (preferredSide === 'left' ? 'right' : 'left') : preferredSide);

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
      } else if (rendered instanceof Node && !bodyEl.contains(rendered)) {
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
    this.containerEl.appendChild(winEl);
    this.focusWindow(key);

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
    const streamImgs = entry.bodyEl.querySelectorAll('img');
    for (let i = 0; i < streamImgs.length; i += 1) {
      const img = streamImgs[i];
      const src = img.getAttribute('src') || '';
      if (src.includes('/stream/') || img.dataset.streamKind) {
        img.removeAttribute('src');
        img.src = '';
      }
    }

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
      const rect = entry.winEl.getBoundingClientRect();
      openRects.push({
        x: entry.x,
        y: entry.y,
        w: rect.width || entry.width,
        h: entry.minimized ? 44 : (rect.height || height)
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
        // Дополнительный штраф за полное совпадение верхнего угла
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

    const onMove = (ev) => {
      if (!dragging || ev.pointerId !== activePointerId) return;
      const dx = ev.clientX - startClientX;
      const dy = ev.clientY - startClientY;
      const clamped = this._clampPosition(startX + dx, startY + dy, entry.width, 44);
      entry.x = clamped.x;
      entry.y = clamped.y;
      entry.winEl.style.left = `${clamped.x}px`;
      entry.winEl.style.top = `${clamped.y}px`;
      if (!entry.minimized) {
        const vh = Math.max(240, window.innerHeight || 800);
        entry.winEl.style.maxHeight = `${Math.max(entry.minHeight, vh - clamped.y - 10)}px`;
      }
    };

    const onUp = (ev) => {
      if (!dragging || ev.pointerId !== activePointerId) return;
      dragging = false;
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
      entry.explicitHeight = nextH;
      entry.savedHeight = nextH;

      entry.winEl.style.width = `${nextW}px`;
      entry.winEl.style.height = `${nextH}px`;
      entry.winEl.style.maxHeight = `${maxH}px`;
    };

    const onUp = (ev) => {
      if (!resizing || ev.pointerId !== activePointerId) return;
      resizing = false;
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

      const rect = entry.winEl.getBoundingClientRect();
      resizing = true;
      activePointerId = ev.pointerId;
      startClientX = ev.clientX;
      startClientY = ev.clientY;
      startW = rect.width || entry.width;
      startH = rect.height || entry.explicitHeight || entry.minHeight;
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
