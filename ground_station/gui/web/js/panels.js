import { store, Api } from './api.js?v=web-final-4';

/* ============================================================================
   TECH-TSUNDERE // GEOSCAN PIONEER MINI 2
   TACTICAL FLOATING HUD PANELS (NODES 01..06)
   Zero-Emoji Industrial Specification · Live Data-Bind Update Architecture
   ============================================================================ */

export const PANEL_ORDER = [
  'power_link',
  'cam_main',
  'cam_opt',
  'motors_front',
  'motors_rear',
  'rk3576_core',
];

export const PANEL_META = {
  power_link: {
    index: '01',
    code: 'NODE 01 · PWR/LINK',
    shortLabel: 'СВЯЗЬ',
    title: 'СВЯЗЬ И ПОДКЛЮЧЕНИЕ',
  },
  cam_main: {
    index: '02',
    code: 'NODE 02 · OV13B10',
    shortLabel: 'MAIN КАМЕРА',
    title: 'КАМЕРА MAIN + СЕРВОПОДВЕС',
  },
  cam_opt: {
    index: '03',
    code: 'NODE 03 · OV9281/VI5300',
    shortLabel: 'OPT НАДИР',
    title: 'КАМЕРА OPT (НАДИР -90° + TOF VI5300)',
  },
  motors_front: {
    index: '04',
    code: 'NODE 04 · PROPULSION/AI',
    shortLabel: 'ПОЛЁТ И ИИ',
    title: 'УПРАВЛЕНИЕ ПОЛЁТОМ, МИССИЯ И ИИ',
  },
  motors_rear: {
    index: '05',
    code: 'NODE 05 · 6-DOF/CAGE',
    shortLabel: '6-DOF РАДАР',
    title: 'ТЕЛЕМЕТРИЯ 6-DOF, ГЕОФЕНСИНГ 3×3×3 М И АРХИВ',
  },
  rk3576_core: {
    index: '06',
    code: 'NODE 06 · RK3576 NPU',
    shortLabel: 'КАРТА МУСОРА',
    title: 'КАРТА МУСОРА И ОРТОФОТОПЛАН',
  },
};

/* --------------------------------------------------------------------------
   Tactical 9-Sector Matrix & Start Point Presets (3.0 x 3.0 m Cage, FLU)
   -------------------------------------------------------------------------- */
const TACTICAL_SECTORS = [
  { id: 'FL', code: 'S1', name: 'ВПЕРЁД-ЛЕВО', fwd: 0.50, right: -0.50 },
  { id: 'F',  code: 'S2', name: 'ВПЕРЁД',      fwd: 0.50, right:  0.00 },
  { id: 'FR', code: 'S3', name: 'ВПЕРЁД-ПРАВО', fwd: 0.50, right: 0.50 },
  { id: 'L',  code: 'S4', name: 'ЛЕВО',        fwd: 0.00, right: -0.50 },
  { id: 'C',  code: 'S5', name: 'ЦЕНТР',       fwd: 0.00, right:  0.00 },
  { id: 'R',  code: 'S6', name: 'ПРАВО',       fwd: 0.00, right:  0.50 },
  { id: 'BL', code: 'S7', name: 'НАЗАД-ЛЕВО',  fwd: -0.50, right: -0.50 },
  { id: 'B',  code: 'S8', name: 'НАЗАД',       fwd: -0.50, right:  0.00 },
  { id: 'BR', code: 'S9', name: 'НАЗАД-ПРАВО', fwd: -0.50, right:  0.50 },
];

const SECTOR_BY_ID = Object.fromEntries(TACTICAL_SECTORS.map((s) => [s.id, s]));

const ROUTE_PRESETS = {
  patrol: ['F', 'FR', 'BR', 'BL', 'FL', 'C'],
  snake9: ['FL', 'F', 'FR', 'R', 'C', 'L', 'BL', 'B', 'BR'],
  cross5: ['C', 'F', 'R', 'B', 'L'],
  center: ['C'],
};

const START_POINT_PRESETS = [
  { key: 'C',  label: 'ЦЕНТР (0, 0)',     fwd:  0.00, right:  0.00 },
  { key: 'B',  label: 'ВХОД (-0.55, 0)',  fwd: -0.55, right:  0.00 },
  { key: 'FL', label: 'УГОЛ СЗ',          fwd:  0.55, right: -0.55 },
  { key: 'FR', label: 'УГОЛ СВ',          fwd:  0.55, right:  0.55 },
  { key: 'BL', label: 'УГОЛ ЮЗ',          fwd: -0.55, right: -0.55 },
  { key: 'BR', label: 'УГОЛ ЮВ',          fwd: -0.55, right:  0.55 },
];

const LED_PRESETS = [
  { id: 'cyan',    label: 'CYAN',    hex: '#38BDF8', rgb: [56, 189, 248] },
  { id: 'emerald', label: 'EMERALD', hex: '#22C55E', rgb: [34, 197, 94] },
  { id: 'amber',   label: 'AMBER',   hex: '#F59E0B', rgb: [245, 158, 11] },
  { id: 'orange',  label: 'ORANGE',  hex: '#E85D24', rgb: [232, 93, 36] },
  { id: 'off',     label: 'OFF',     hex: '#334155', rgb: [0, 0, 0] },
];

const CLASS_LABELS_RU = {
  plastic: 'ПЛАСТИК',
  metal: 'МЕТАЛЛ',
  paper: 'БУМАГА',
  other: 'ПРОЧЕЕ',
  trash: 'МУСОР',
  bottle: 'ПЭТ БУТЫЛКА',
  cup: 'СТАКАН',
  backpack: 'ПАКЕТ / СУМКА',
  handbag: 'ПАКЕТ / УПАКОВКА',
  book: 'КАРТОН / КОРОБ',
  can: 'БАНКА',
  waste: 'ФРАКЦИЯ МУСОРА',
};

const FRACTION_COLORS_2D = {
  plastic: { stroke: 'rgba(2, 132, 199, 0.94)', fill: 'rgba(2, 132, 199, 0.16)', dot: '#38bdf8' },
  metal:   { stroke: 'rgba(217, 119, 6, 0.94)', fill: 'rgba(217, 119, 6, 0.16)', dot: '#f59e0b' },
  paper:   { stroke: 'rgba(5, 150, 105, 0.94)', fill: 'rgba(5, 150, 105, 0.16)', dot: '#34d399' },
  other:   { stroke: 'rgba(147, 51, 234, 0.94)', fill: 'rgba(147, 51, 234, 0.16)', dot: '#c084fc' },
};

// Persistent UI session preferences across window re-opens
const uiMemory = {
  camViewMode: 'single', // 'single' | 'split' | 'pip'
  selectedSectors: ['F', 'FR', 'BR', 'BL', 'FL', 'C'],
  pickingStartPoint: false,
  startPos: { fwd: 0.0, right: 0.0, dirty: false },
  missionAlt: 1.35,
  missionHover: 2.0,
  noseFirst: true,
  gsdAlt: 1.35,
  gsdGimbal: -80,
  lastGsdResult: null,
  activeLedId: 'orange',
  selectedSSID: '',
  wifiPass: '',
  sshPass: 'geoscan123',
  showAllWifi: false,
  cachedRuns: [],
  selectedRunId: '',
  cachedRunPayloads: {},
  showArchiveMap: false,
  highlightedDetectionIdx: -1,
};

/* --------------------------------------------------------------------------
   Strict 1.25px Geometric SVG Icons (Zero Emoji Policy)
   -------------------------------------------------------------------------- */
export function iconSvg(name, size = 14) {
  const paths = {
    link: '<path d="M6.5 9.5L9.5 6.5"/><path d="M5 11l-1.5 1.5a2.12 2.12 0 0 1-3-3L2 8"/><path d="M11 5l1.5-1.5a2.12 2.12 0 0 1 3 3L14 8"/>',
    wifi: '<path d="M1.5 5.5a10 10 0 0 1 13 0"/><path d="M4 8.2a6.5 6.5 0 0 1 8 0"/><path d="M6.5 11a3 3 0 0 1 3 0"/><rect x="7.4" y="13" width="1.2" height="1.2" fill="currentColor" stroke="none"/>',
    sim: '<polygon points="8,1.5 14,4.8 14,11.2 8,14.5 2,11.2 2,4.8"/><path d="M8 8v6.5"/><path d="M2 4.8L8 8l6-3.2"/>',
    copy: '<rect x="5.5" y="5.5" width="8.5" height="8.5"/><path d="M10.5 5.5V2H2v8.5h3.5"/>',
    cam: '<rect x="1.5" y="3.5" width="13" height="9"/><circle cx="8" cy="8" r="2.5"/><path d="M11.8 5.2h1.2"/>',
    split: '<rect x="1.5" y="3" width="13" height="10"/><path d="M8 3v10"/>',
    pip: '<rect x="1.5" y="3" width="13" height="10"/><rect x="8.8" y="8.2" width="4.5" height="3.5" fill="currentColor" fill-opacity="0.25"/>',
    reticle: '<circle cx="8" cy="8" r="4.5"/><path d="M8 1.5v3M8 11.5v3M1.5 8h3M11.5 8h3"/>',
    pin: '<path d="M8 1.5v9"/><polygon points="5,5.5 8,9.5 11,5.5"/><path d="M3 13.5h10"/>',
    play: '<polygon points="4,2.5 13.5,8 4,13.5"/>',
    stop: '<rect x="3" y="3" width="10" height="10"/>',
    land: '<path d="M8 2v8"/><path d="M4.5 6.5L8 10l3.5-3.5"/><path d="M2.5 13.5h11"/>',
    takeoff: '<path d="M8 11V3"/><path d="M4.5 6.5L8 3l3.5 3.5"/><path d="M2.5 13.5h11"/>',
    radar: '<circle cx="8" cy="8" r="6"/><circle cx="8" cy="8" r="2.8"/><path d="M8 8l4.2-4.2"/>',
    cpu: '<rect x="4" y="4" width="8" height="8"/><path d="M6 1.5V4M10 1.5V4M6 12v2.5M10 12v2.5M1.5 6H4M1.5 10H4M12 6h2.5M12 10h2.5"/>',
    layers: '<polygon points="8,2 14.5,5.5 8,9 1.5,5.5"/><path d="M1.5 8.5L8 12l6.5-3.5"/><path d="M1.5 11.5L8 15l6.5-3.5"/>',
    download: '<path d="M8 2v8.5"/><path d="M4.5 7.5L8 11l3.5-3.5"/><path d="M2.5 13.8h11"/>',
    refresh: '<path d="M13.5 8a5.5 5.5 0 1 1-1.6-3.9"/><polyline points="13.8,2 13.8,5.2 10.6,5.2"/>',
    trash: '<path d="M3 4.5h10"/><path d="M6 4.5V2.8h4v1.7"/><path d="M4.2 4.5l.6 9.5h6.4l.6-9.5"/>',
    eye: '<path d="M1.5 8s2.5-4.2 6.5-4.2S14.5 8 14.5 8s-2.5 4.2-6.5 4.2S1.5 8 1.5 8z"/><circle cx="8" cy="8" r="2"/>',
    eyeOff: '<path d="M2 2l12 12"/><path d="M6.2 4.1A6.8 6.8 0 0 1 8 3.8c4 0 6.5 4.2 6.5 4.2a11.7 11.7 0 0 1-2.2 2.6"/><path d="M9.8 11.9A6.8 6.8 0 0 1 8 12.2c-4 0-6.5-4.2-6.5-4.2a11.7 11.7 0 0 1 2.5-2.8"/>',
  };
  const body = paths[name] || paths.reticle;
  return `<svg class="ico" width="${size}" height="${size}" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.25" stroke-linecap="square" stroke-linejoin="miter" aria-hidden="true">${body}</svg>`;
}

/* --------------------------------------------------------------------------
   DOM & Adaptive API Dispatch Helpers
   -------------------------------------------------------------------------- */
function esc(v) {
  return String(v ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function fmtNum(val, digits = 2, signed = false) {
  const n = Number(val);
  if (!Number.isFinite(n)) return '—';
  const s = n.toFixed(digits);
  return signed && n >= 0 ? `+${s}` : s;
}

function setText(root, sel, text) {
  if (!root) return;
  const el = root.querySelector(sel);
  if (!el) return;
  const next = String(text ?? '—');
  if (el.textContent !== next) el.textContent = next;
}

function setTone(el, tone) {
  if (!el) return;
  const tones = ['tone-ok', 'tone-warn', 'tone-crit', 'tone-cyan', 'tone-orange', 'tone-muted'];
  tones.forEach((t) => {
    if (t !== tone && el.classList.contains(t)) el.classList.remove(t);
  });
  if (tone && !el.classList.contains(tone)) el.classList.add(tone);
}

function notify(msg, level = 'info') {
  if (store && typeof store.toast === 'function') {
    store.toast(msg, level);
  }
}

function resolveRootAndState(savedRoot, arg1, arg2) {
  let root = savedRoot;
  let st = store?.state || {};
  if (arg1 instanceof HTMLElement) {
    root = arg1;
    if (arg2 && typeof arg2 === 'object' && !(arg2 instanceof HTMLElement)) st = arg2;
  } else if (arg1 && typeof arg1 === 'object') {
    if (arg1.bodyEl instanceof HTMLElement) root = arg1.bodyEl;
    else if (arg1.contentEl instanceof HTMLElement) root = arg1.contentEl;
    else if (arg1.el instanceof HTMLElement) root = arg1.el;
    else if (arg1.root instanceof HTMLElement) root = arg1.root;
    else st = arg1;
    if (arg2 instanceof HTMLElement) root = arg2;
    else if (arg2 && typeof arg2 === 'object' && arg1.bodyEl) st = arg2;
  }
  return { root, state: st || store?.state || {} };
}

function expectsSingleObjectParam(fn, positionalCount = 2) {
  if (typeof fn !== 'function') return false;
  const src = Function.prototype.toString.call(fn).slice(0, 160);
  const m = src.match(/\(([^)]*)\)/);
  if (!m) return false;
  const raw = m[1].trim();
  if (!raw) return false;
  if (raw.startsWith('{')) return true;
  const parts = raw.split(',').map((p) => p.trim()).filter(Boolean);
  if (parts.length === 1) {
    const p0 = parts[0].split('=')[0].trim();
    if (/^(payload|opts|options|body|cfg|config|params|data|req|args)$/i.test(p0)) return true;
    if (positionalCount > 1 && !/^(ssid|host|fwd|angle|altitude|alt|run|runId|enabled|r)$/i.test(p0)) {
      return true;
    }
  }
  return false;
}

async function invokeApi(methodName, positionalArgs, objectPayload) {
  const fn = Api?.[methodName];
  if (typeof fn !== 'function') {
    notify(`Метод Api.${methodName} недоступен`, 'warn');
    return { ok: false, error: `Api.${methodName} missing` };
  }
  try {
    if (expectsSingleObjectParam(fn, positionalArgs.length)) {
      return await fn.call(Api, objectPayload);
    }
    return await fn.apply(Api, positionalArgs);
  } catch (err) {
    notify(`Ошибка ${methodName}: ${err?.message || err}`, 'error');
    return { ok: false, error: String(err?.message || err) };
  }
}

/* --------------------------------------------------------------------------
   Normalized State Readers
   -------------------------------------------------------------------------- */
function getMode(st) {
  return String(st?.mode || st?.live?.mode || 'offline').toLowerCase();
}

function getSimEnabled(st) {
  return Boolean(st?.simEnabled ?? st?.sim_enabled ?? st?.sim?.enabled ?? getMode(st) === 'simulator');
}

function getDrone(st) {
  return st?.drone || st?.live?.drone || null;
}

function getVision(st) {
  return st?.vision || st?.live?.vision || {};
}

function getPreflight(st) {
  return st?.preflight || st?.live?.preflight || { ready_to_fly: false, checks: {}, blockers: [] };
}

function getWifiInfo(st) {
  return st?.wifi || st?.wifiCurrent || {};
}

function getWifiNetworks(st) {
  const cand = st?.wifiNetworks || st?.networks || st?.wifi?.networks || [];
  return Array.isArray(cand) ? cand : [];
}

function getRelay(st) {
  return st?.relay || st?.wifi?.relay_client || {};
}

function getPublicUrls(st) {
  const list = st?.publicUrls || st?.public_urls || st?.wifi?.public_urls || [];
  if (Array.isArray(list) && list.length) return list;
  const single = st?.publicUrl || st?.public_url || st?.wifi?.public_url;
  return single ? [single] : [];
}

function getLiveItems(st) {
  const v = getVision(st);
  if (Array.isArray(v?.live_map_items)) return v.live_map_items;
  if (Array.isArray(st?.liveMapItems)) return st.liveMapItems;
  if (Array.isArray(st?.mapItems)) return st.mapItems;
  return [];
}

function getRunsList(st) {
  const r = st?.runs?.runs || st?.runs || uiMemory.cachedRuns || [];
  return Array.isArray(r) ? r : [];
}

function getSelectedRunDetail(st) {
  const runId = st?.selectedRunId || (typeof st?.selectedRun === 'string' ? st.selectedRun : '') || uiMemory.selectedRunId;
  const candidates = [
    st?.selectedRunDetail,
    st?.selectedRunData,
    st?.runDetail,
    st?.currentRun,
    typeof st?.selectedRun === 'object' ? st.selectedRun : null,
    runId ? uiMemory.cachedRunPayloads[runId] : null,
  ];
  for (const c of candidates) {
    if (c && typeof c === 'object' && c.run) return c;
  }
  return null;
}

function syncSelectOptions(selectEl, items, currentValue, formatLabel) {
  if (!selectEl || document.activeElement === selectEl) return;
  const normalized = items.map((item) => {
    if (typeof item === 'string') {
      return { value: item, label: formatLabel ? formatLabel(item) : item };
    }
    return { value: String(item.value), label: String(item.label) };
  });
  if (currentValue && !normalized.some((x) => x.value === String(currentValue))) {
    normalized.unshift({ value: String(currentValue), label: String(currentValue) });
  }
  const sig = normalized.map((x) => `${x.value}:${x.label}`).join('|');
  if (selectEl.dataset.sig !== sig) {
    selectEl.dataset.sig = sig;
    selectEl.innerHTML = normalized
      .map((x) => `<option value="${esc(x.value)}">${esc(x.label)}</option>`)
      .join('');
  }
  if (currentValue !== undefined && currentValue !== null && currentValue !== '' && selectEl.value !== String(currentValue)) {
    selectEl.value = String(currentValue);
  }
}

/* ==========================================================================
   NODE 01 · PWR/LINK — СВЯЗЬ И ПОДКЛЮЧЕНИЕ
   ========================================================================== */
function createPowerLinkSpec({ sceneController } = {}) {
  const meta = PANEL_META.power_link;
  let rootEl = null;
  let lastNetsSig = '';
  let lastUrlsSig = '';

  const html = () => `
    <div class="hud-panel" data-panel="power_link">
      <div class="hp-section">
        <div class="hp-sec-head">
          <span class="hp-sec-tag">01.A // КАНАЛ ТЕЛЕМЕТРИИ И БОРТ</span>
          <span class="hp-badge" data-bind="mode-badge">OFFLINE</span>
        </div>
        <div class="hp-kv-grid">
          <div class="hp-kv"><span class="k">КАНАЛ</span><span class="v mono" data-bind="channel-mode">—</span></div>
          <div class="hp-kv"><span class="k">АГЕНТ БОРТА</span><span class="v mono" data-bind="agent-endpoint">10.42.0.1:8866</span></div>
          <div class="hp-kv"><span class="k">SSID СТАНЦИИ</span><span class="v mono" data-bind="wifi-ssid">—</span></div>
          <div class="hp-kv"><span class="k">IP СТАНЦИИ</span><span class="v mono" data-bind="local-ip">—</span></div>
          <div class="hp-kv"><span class="k">АКБ БПЛА</span><span class="v mono" data-bind="battery-str">—</span></div>
          <div class="hp-kv"><span class="k">ВЕРСИЯ АГЕНТА</span><span class="v mono" data-bind="agent-ver">—</span></div>
        </div>
        <div class="hp-checks-strip" data-bind="preflight-strip">
          <span class="hp-chk" data-chk="link">LINK</span>
          <span class="hp-chk" data-chk="battery">BATT</span>
          <span class="hp-chk" data-chk="nav_opt">NAV OPT</span>
          <span class="hp-chk" data-chk="cameras">CAMERAS</span>
        </div>
        <div class="hp-blocker-line" data-bind="preflight-blocker">Ожидание дрона</div>
      </div>

      <div class="hp-section">
        <div class="hp-row-between">
          <div>
            <div class="hp-sec-tag">01.B // ВСТРОЕННЫЙ 3D-СИМУЛЯТОР</div>
            <div class="hp-subnote">Двухкамерный стенд клетки 3.0×3.0×3.0 м (MAIN + OPT -90°)</div>
          </div>
          <button type="button" class="hp-btn hp-btn-accent" data-act="toggle-sim">
            ${iconSvg('sim')} <span data-bind="sim-btn-label">ВКЛЮЧИТЬ 3D-SIM</span>
          </button>
        </div>
      </div>

      <div class="hp-section">
        <div class="hp-sec-head">
          <span class="hp-sec-tag">01.C // РАДАР СЕТЕЙ WI-FI (PMINI2-*) &amp; SSH</span>
          <div class="hp-btn-row-inline">
            <button type="button" class="hp-btn hp-btn-xs" data-act="toggle-all-wifi" data-bind="wifi-filter-btn">Все сети</button>
            <button type="button" class="hp-btn hp-btn-xs" data-act="scan-wifi">
              ${iconSvg('wifi')} <span>СКАНИРОВАТЬ</span>
            </button>
          </div>
        </div>
        <div class="hp-net-list" data-role="wifi-list">
          <div class="hp-empty mono">Поиск сетей дрона...</div>
        </div>
        <div class="hp-form-grid">
          <label class="hp-field">
            <span>SSID ДРОНА</span>
            <input type="text" class="hp-input mono" data-input="wifi-ssid" value="${esc(uiMemory.selectedSSID)}" placeholder="PMINI2-XXXX или mini2-..." autocomplete="off">
          </label>
          <label class="hp-field">
            <span>ПАРОЛЬ WI-FI</span>
            <div class="hp-pw-wrap">
              <input type="password" class="hp-input mono" data-input="wifi-pass" value="${esc(uiMemory.wifiPass)}" placeholder="Пусто = из Mac, или пароль с QR" autocomplete="off">
              <button type="button" class="hp-pw-toggle" data-toggle-pw="wifi-pass" aria-label="Показать пароль Wi-Fi" title="Показать или скрыть пароль">${iconSvg('eye', 14)}</button>
            </div>
          </label>
          <label class="hp-field">
            <span>ХОСТ БОРТА</span>
            <input type="text" class="hp-input mono" data-input="drone-host" value="10.42.0.1" autocomplete="off">
          </label>
          <label class="hp-field">
            <span>SSH ПАРОЛЬ</span>
            <div class="hp-pw-wrap">
              <input type="password" class="hp-input mono" data-input="ssh-pass" value="${esc(uiMemory.sshPass)}" autocomplete="off">
              <button type="button" class="hp-pw-toggle" data-toggle-pw="ssh-pass" aria-label="Показать SSH пароль" title="Показать или скрыть пароль">${iconSvg('eye', 14)}</button>
            </div>
          </label>
        </div>
        <div class="hp-btn-row">
          <button type="button" class="hp-btn hp-btn-accent" data-act="connect-wifi">${iconSvg('wifi')} <span>WI-FI СЕТЬ</span></button>
          <button type="button" class="hp-btn" data-act="connect-ssh">${iconSvg('link')} <span>SSH АГЕНТ</span></button>
          <button type="button" class="hp-btn hp-btn-cyan" data-act="quick-reconnect">${iconSvg('refresh')} <span>РЕКОННЕКТ 1-КЛИК</span></button>
        </div>
      </div>

      <div class="hp-section">
        <div class="hp-sec-head">
          <span class="hp-sec-tag">01.D // ПОЛЕВОЙ РЕТРАНСЛЯТОР TAILSCALE / LTE</span>
          <span class="hp-badge" data-bind="relay-badge">IDLE</span>
        </div>
        <div class="hp-inline-form">
          <input type="text" class="hp-input mono" data-input="relay-url" placeholder="https://gpu-station.tailnet.ts.net" autocomplete="off">
          <button type="button" class="hp-btn" data-act="toggle-relay" data-bind="relay-btn">ПУСК РЕЛЕЯ</button>
        </div>
        <div class="hp-url-list" data-role="public-urls"></div>
      </div>

      <div class="hp-section">
        <div class="hp-sec-head">
          <span class="hp-sec-tag">01.E // ТЕСТ БОРТОВОГО RGB-ИНДИКАТОРА</span>
          <span class="mono hp-muted" data-bind="led-readout">RGB(232, 93, 36)</span>
        </div>
        <div class="hp-led-strip" data-role="led-strip">
          ${LED_PRESETS.map((p) => `
            <button type="button" class="hp-led-btn ${uiMemory.activeLedId === p.id ? 'is-active' : ''}" data-led="${p.id}" data-r="${p.rgb[0]}" data-g="${p.rgb[1]}" data-b="${p.rgb[2]}">
              <i class="hp-led-dot" style="background:${p.hex}"></i>
              <span>${p.label}</span>
            </button>
          `).join('')}
        </div>
      </div>
    </div>
  `;

  function isDroneNetwork(n) {
    return Boolean(n?.is_drone) || /PMINI2|MINI2|GEOSCAN|PIONEER/i.test(String(n?.ssid || n?.name || ''));
  }

  function renderWifiList(root, networks, currentSsid) {
    const box = root.querySelector('[data-role="wifi-list"]');
    if (!box) return;
    const droneCount = networks.filter((n) => isDroneNetwork(n)).length;
    const filterBtn = root.querySelector('[data-bind="wifi-filter-btn"]');
    if (filterBtn) {
      filterBtn.textContent = uiMemory.showAllWifi
        ? `Только дроны (${droneCount})`
        : `Все сети (${networks.length})`;
      filterBtn.classList.toggle('is-active', uiMemory.showAllWifi);
    }

    const sig = JSON.stringify([
      currentSsid,
      uiMemory.selectedSSID,
      uiMemory.showAllWifi,
      networks.map((n) => [n.ssid || n.name, n.rssi ?? n.signal, Boolean(n.is_drone)]),
    ]);
    if (sig === lastNetsSig) return;
    lastNetsSig = sig;

    const visibleNets = uiMemory.showAllWifi
      ? networks
      : networks.filter((n) => isDroneNetwork(n));
    if (!visibleNets.length) {
      box.innerHTML = networks.length
        ? `<div class="hp-empty">Дроны в эфире не найдены (всего сетей: ${networks.length}). Нажмите «Все сети» или введите SSID вручную.</div>`
        : '<div class="hp-empty">Сети не найдены. Нажмите «Найти сеть» или введите SSID вручную.</div>';
      return;
    }
    const sorted = [...visibleNets].sort((a, b) => {
      const da = isDroneNetwork(a) ? 1 : 0;
      const db = isDroneNetwork(b) ? 1 : 0;
      if (da !== db) return db - da;
      return Number(b.rssi ?? b.signal ?? -99) - Number(a.rssi ?? a.signal ?? -99);
    });
    box.innerHTML = sorted.slice(0, 18).map((n) => {
      const ssid = String(n.ssid || n.name || '').trim();
      const rssi = Number(n.rssi ?? n.signal);
      const rssiTxt = Number.isFinite(rssi) ? `${rssi} dBm` : '— dBm';
      const isDrone = isDroneNetwork(n);
      const isConnected = Boolean(currentSsid && ssid === currentSsid);
      const isSelected = Boolean(uiMemory.selectedSSID && ssid === uiMemory.selectedSSID);
      const pct = Number.isFinite(rssi) ? Math.max(8, Math.min(100, Math.round(((rssi + 95) / 55) * 100))) : 45;
      return `
        <button type="button" class="hp-net-item ${isDrone ? 'is-drone' : ''} ${isConnected ? 'is-current' : ''} ${isSelected ? 'is-selected' : ''}" data-pick-ssid="${esc(ssid)}">
          <span class="hp-net-main">
            <span class="hp-net-ssid mono">${esc(ssid || '<HIDDEN>')}</span>
            ${isDrone ? '<span class="hp-mini-tag tag-orange">ДРОН</span>' : ''}
            ${isConnected ? '<span class="hp-mini-tag tag-ok">АКТИВНА</span>' : ''}
          </span>
          <span class="hp-net-meta">
            <span class="hp-rssi-bar"><i style="width:${pct}%"></i></span>
            <span class="mono">${esc(rssiTxt)}</span>
          </span>
        </button>
      `;
    }).join('');
  }

  function renderPublicUrls(root, urls) {
    const box = root.querySelector('[data-role="public-urls"]');
    if (!box) return;
    const sig = urls.join('|');
    if (sig === lastUrlsSig) return;
    lastUrlsSig = sig;
    if (!urls.length) {
      box.innerHTML = '<div class="hp-subnote mono">ПУБЛИЧНЫЕ ТУННЕЛИ TAILSCALE FUNNEL НЕ АКТИВНЫ</div>';
      return;
    }
    box.innerHTML = urls.map((u) => `
      <div class="hp-url-row">
        <span class="mono hp-url-txt" title="${esc(u)}">${esc(u)}</span>
        <button type="button" class="hp-btn hp-btn-xs" data-copy-url="${esc(u)}">
          ${iconSvg('copy', 12)} <span>КОПИРОВАТЬ</span>
        </button>
      </div>
    `).join('');
  }

  function updateDom(root, st) {
    if (!root) return;
    const mode = getMode(st);
    const simOn = getSimEnabled(st);
    const drone = getDrone(st);
    const wifi = getWifiInfo(st);
    const pf = getPreflight(st);
    const checks = pf?.checks || {};
    const relay = getRelay(st);

    const modeMap = {
      direct: ['Подключён', 'tone-ok'],
      relay: ['Удалённо', 'tone-cyan'],
      simulator: ['Демо', 'tone-muted'],
      offline: ['Нет связи', 'tone-crit'],
    };
    const [modeLabel, modeTone] = modeMap[mode] || [mode.toUpperCase(), 'tone-muted'];
    const badge = root.querySelector('[data-bind="mode-badge"]');
    if (badge) {
      badge.textContent = modeLabel;
      setTone(badge, modeTone);
    }

    setText(root, '[data-bind="channel-mode"]', modeLabel);
    const host = st?.host || '10.42.0.1';
    const reachable = Boolean(drone || wifi?.drone_reachable);
    setText(root, '[data-bind="agent-endpoint"]', `${host}:8866 · ${reachable ? 'доступен' : 'нет связи'}`);
    setText(root, '[data-bind="wifi-ssid"]', wifi?.ssid || (simOn ? 'Демо' : 'Нет сети'));
    setText(root, '[data-bind="local-ip"]', wifi?.local_ip || wifi?.ip || '—');

    const bv = drone?.battery_v;
    const bt = drone?.battery_temp_c;
    setText(
      root,
      '[data-bind="battery-str"]',
      bv !== undefined && bv !== null ? `${fmtNum(bv, 2)} В · ${fmtNum(bt ?? 0, 1)} °C` : '—'
    );
    setText(root, '[data-bind="agent-ver"]', drone?.agent_version || '—');

    ['link', 'battery', 'nav_opt', 'cameras'].forEach((k) => {
      const pill = root.querySelector(`[data-chk="${k}"]`);
      if (!pill) return;
      const ok = Boolean(checks[k]);
      pill.classList.toggle('is-ok', ok);
      pill.classList.toggle('is-fail', !ok);
    });

    const blockers = Array.isArray(pf?.blockers) ? pf.blockers : [];
    const blockerEl = root.querySelector('[data-bind="preflight-blocker"]');
    if (blockerEl) {
      if (pf?.ready_to_fly) {
        blockerEl.textContent = simOn ? 'Демо готово' : 'Готов к полёту';
        setTone(blockerEl, 'tone-ok');
      } else {
        blockerEl.textContent = blockers[0] || 'Ожидание дрона';
        setTone(blockerEl, 'tone-warn');
      }
    }

    const simBtn = root.querySelector('[data-act="toggle-sim"]');
    if (simBtn) simBtn.classList.toggle('is-active', simOn);
    setText(root, '[data-bind="sim-btn-label"]', simOn ? '3D-SIM АКТИВЕН [ВЫКЛ]' : 'ВКЛЮЧИТЬ 3D-SIM');

    const ssidInput = root.querySelector('[data-input="wifi-ssid"]');
    if (ssidInput && document.activeElement !== ssidInput && !ssidInput.value && (uiMemory.selectedSSID || wifi?.ssid)) {
      ssidInput.value = uiMemory.selectedSSID || (/PMINI2|MINI2|PIONEER|GEOSCAN/i.test(wifi?.ssid || '') ? wifi.ssid : '');
    }

    const relayRunning = Boolean(relay?.enabled || relay?.running);
    const relayReceiving = Boolean(relay?.receiving || st?.relay_active || st?.relayActive);
    const relayBadge = root.querySelector('[data-bind="relay-badge"]');
    if (relayBadge) {
      relayBadge.textContent = relayRunning ? 'TX ACTIVE' : (relayReceiving ? 'RX CLOUD' : 'STANDBY');
      setTone(relayBadge, relayRunning || relayReceiving ? 'tone-cyan' : 'tone-muted');
    }
    setText(root, '[data-bind="relay-btn"]', relayRunning ? 'СТОП РЕЛЕЯ' : 'ПУСК РЕЛЕЯ');

    const relayInput = root.querySelector('[data-input="relay-url"]');
    if (relayInput && document.activeElement !== relayInput && !relayInput.dataset.touched && relay?.server_url) {
      relayInput.value = relay.server_url;
    }

    renderWifiList(root, getWifiNetworks(st), wifi?.ssid || '');
    renderPublicUrls(root, getPublicUrls(st));
  }

  return {
    id: 'power_link',
    title: meta.title,
    code: meta.code,
    width: 448,
    height: 575,
    x: 24,
    y: 56,
    renderContent(target) {
      const markup = html();
      if (target instanceof HTMLElement) target.innerHTML = markup;
      return markup;
    },
    onMount(arg1, arg2) {
      const { root, state } = resolveRootAndState(null, arg1, arg2);
      rootEl = root;
      lastNetsSig = '';
      lastUrlsSig = '';
      if (!root) return;

      const relayInput = root.querySelector('[data-input="relay-url"]');
      if (relayInput) {
        relayInput.addEventListener('input', () => {
          relayInput.dataset.touched = '1';
        });
      }

      const wifiPassInp = root.querySelector('[data-input="wifi-pass"]');
      wifiPassInp?.addEventListener('input', () => { uiMemory.wifiPass = wifiPassInp.value; });
      const sshPassInp = root.querySelector('[data-input="ssh-pass"]');
      sshPassInp?.addEventListener('input', () => { uiMemory.sshPass = sshPassInp.value; });
      const ssidInp = root.querySelector('[data-input="wifi-ssid"]');
      ssidInp?.addEventListener('input', () => { uiMemory.selectedSSID = ssidInp.value.trim(); });

      root.addEventListener('click', async (e) => {
        const pwToggle = e.target.closest('[data-toggle-pw]');
        if (pwToggle) {
          const targetName = pwToggle.getAttribute('data-toggle-pw');
          const inp = root.querySelector(`[data-input="${targetName}"]`);
          if (inp) {
            const reveal = inp.type === 'password';
            inp.type = reveal ? 'text' : 'password';
            pwToggle.classList.toggle('is-shown', reveal);
            pwToggle.innerHTML = iconSvg(reveal ? 'eyeOff' : 'eye', 14);
            pwToggle.setAttribute('aria-label', reveal ? 'Скрыть пароль' : 'Показать пароль');
            inp.focus();
          }
          return;
        }

        const ssidBtn = e.target.closest('[data-pick-ssid]');
        if (ssidBtn) {
          const picked = ssidBtn.getAttribute('data-pick-ssid') || '';
          uiMemory.selectedSSID = picked;
          const inp = root.querySelector('[data-input="wifi-ssid"]');
          if (inp) inp.value = picked;
          renderWifiList(root, getWifiNetworks(store.state), getWifiInfo(store.state)?.ssid || '');
          notify(`Выбрана сеть ${picked}`, 'info');
          return;
        }

        const copyBtn = e.target.closest('[data-copy-url]');
        if (copyBtn) {
          const url = copyBtn.getAttribute('data-copy-url') || '';
          if (url && navigator.clipboard?.writeText) {
            await navigator.clipboard.writeText(url);
            notify('Публичный URL скопирован в буфер', 'ok');
          }
          return;
        }

        const ledBtn = e.target.closest('[data-led]');
        if (ledBtn) {
          const id = ledBtn.getAttribute('data-led');
          const r = Number(ledBtn.getAttribute('data-r') || 0);
          const g = Number(ledBtn.getAttribute('data-g') || 0);
          const b = Number(ledBtn.getAttribute('data-b') || 0);
          uiMemory.activeLedId = id;
          root.querySelectorAll('[data-led]').forEach((bEl) => {
            bEl.classList.toggle('is-active', bEl === ledBtn);
          });
          setText(root, '[data-bind="led-readout"]', `RGB(${r}, ${g}, ${b})`);
          sceneController?.setLedColor?.(r, g, b);
          await Api.setLed?.(r, g, b);
          return;
        }

        const actBtn = e.target.closest('[data-act]');
        if (!actBtn) return;
        const act = actBtn.getAttribute('data-act');

        if (act === 'toggle-sim') {
          const next = !getSimEnabled(store.state);
          actBtn.disabled = true;
          try {
            await Api.toggleSim?.(next);
            Api.refreshAllStreams?.();
            notify(next ? '3D-Симулятор активирован' : '3D-Симулятор отключён', 'ok');
          } finally {
            actBtn.disabled = false;
          }
        } else if (act === 'toggle-all-wifi') {
          uiMemory.showAllWifi = !uiMemory.showAllWifi;
          lastNetsSig = '';
          renderWifiList(root, getWifiNetworks(store.state), getWifiInfo(store.state)?.ssid || '');
        } else if (act === 'scan-wifi') {
          const prevLabel = actBtn.textContent;
          actBtn.disabled = true;
          actBtn.textContent = 'Сканирую...';
          try {
            const res = await Api.scanWifi?.(true);
            const nets = Array.isArray(res?.networks) ? res.networks : [];
            if (store?.patch) {
              store.patch({ wifiNetworks: nets });
            }
            const dCnt = nets.filter((n) => isDroneNetwork(n)).length;
            notify(`Найдено сетей: ${nets.length} (дронов: ${dCnt})`, dCnt > 0 ? 'ok' : 'info');
            store?.refreshWifi?.(false);
          } finally {
            actBtn.disabled = false;
            actBtn.textContent = prevLabel;
          }
        } else if (act === 'connect-wifi') {
          const ssid = root.querySelector('[data-input="wifi-ssid"]')?.value.trim() || '';
          const password = root.querySelector('[data-input="wifi-pass"]')?.value || '';
          if (!ssid) {
            notify('Выберите сеть из списка или введите SSID вручную', 'warn');
            return;
          }
          const prevLabel = actBtn.textContent;
          actBtn.disabled = true;
          actBtn.textContent = 'Подключаю...';
          try {
            const res = await invokeApi('connectWifi', [ssid, password], { ssid, password });
            if (res?.ok !== false) {
              const tail = res?.drone_reachable ? ' · дрон 10.42.0.1 отвечает' : (res?.note ? ` · ${res.note}` : '');
              notify(`Wi-Fi «${ssid}» подключён${tail}`, 'ok');
              await store?.refreshWifi?.(false);
              await store?.refreshState?.();
            } else {
              notify(res?.error || 'Ошибка подключения Wi-Fi', 'error');
            }
          } finally {
            actBtn.disabled = false;
            actBtn.textContent = prevLabel;
          }
        } else if (act === 'connect-ssh') {
          const host = root.querySelector('[data-input="drone-host"]')?.value.trim() || '10.42.0.1';
          const sshPass = root.querySelector('[data-input="ssh-pass"]')?.value || 'geoscan123';
          const prevLabel = actBtn.textContent;
          actBtn.disabled = true;
          actBtn.textContent = 'Подключаю борт...';
          try {
            const res = await invokeApi(
              'connectDrone',
              [host, 'pioneermini', sshPass],
              { host, ssh_user: 'pioneermini', ssh_pass: sshPass }
            );
            if (res?.ok) {
              Api.refreshAllStreams?.();
              await store?.refreshState?.();
              notify(`Бортовой агент ${host}:8866 активен`, 'ok');
            } else {
              notify(res?.error || 'Борт не ответил по SSH', 'error');
            }
          } finally {
            actBtn.disabled = false;
            actBtn.textContent = prevLabel;
          }
        } else if (act === 'quick-reconnect') {
          const ssid = root.querySelector('[data-input="wifi-ssid"]')?.value.trim() || '';
          const wifiPass = root.querySelector('[data-input="wifi-pass"]')?.value || '';
          const sshPass = root.querySelector('[data-input="ssh-pass"]')?.value || 'geoscan123';
          const prevLabel = actBtn.textContent;
          actBtn.disabled = true;
          actBtn.textContent = 'Переподключаю...';
          try {
            const res = await invokeApi(
              'quickReconnect',
              [wifiPass, sshPass, ssid],
              { wifi_pass: wifiPass, ssh_pass: sshPass, ssid }
            );
            if (res?.ok) {
              Api.refreshAllStreams?.();
              await store?.refreshState?.();
              notify('Борт переподключён', 'ok');
            } else {
              notify(res?.error || 'Реконнект не удался', 'error');
            }
          } finally {
            actBtn.disabled = false;
            actBtn.textContent = prevLabel;
          }
        } else if (act === 'toggle-relay') {
          const relay = getRelay(store.state);
          const isRunning = Boolean(relay?.enabled || relay?.running);
          const url = root.querySelector('[data-input="relay-url"]')?.value.trim() || '';
          if (!isRunning && !url) {
            notify('Введите URL облачного сервера Tailscale', 'warn');
            return;
          }
          actBtn.disabled = true;
          try {
            await Api.configureRelay?.(!isRunning, url);
            notify(!isRunning ? 'Полевой ретранслятор запущен' : 'Ретранслятор остановлен', 'info');
          } finally {
            actBtn.disabled = false;
          }
        }
      });

      updateDom(root, state);
      store?.refreshWifi?.(false);
      if (!getWifiNetworks(state).length) {
        Api.scanWifi?.(false).then((res) => {
          if (res?.networks && store?.patch) store.patch({ wifiNetworks: res.networks });
        }).catch(() => {});
      }
    },
    onUpdate(arg1, arg2) {
      const { root, state } = resolveRootAndState(rootEl, arg1, arg2);
      updateDom(root, state);
    },
    onUnmount() {
      rootEl = null;
    },
  };
}

/* ==========================================================================
   NODE 02 · OV13B10 — КАМЕРА MAIN + СЕРВОПОДВЕС
   ========================================================================== */
function createCamMainSpec({ sceneController } = {}) {
  const meta = PANEL_META.cam_main;
  let rootEl = null;
  let imgMainEl = null;
  let imgOptSubEl = null;
  let subStreamAttached = false;
  let gimbalDebounce = null;
  let sliderDragging = false;

  const GIMBAL_PRESETS = [
    { deg: 10,  label: 'Вперёд' },
    { deg: 0,   label: 'Обзор' },
    { deg: -45, label: 'Под углом' },
    { deg: -80, label: 'Вниз' },
  ];

  const html = () => `
    <div class="hud-panel" data-panel="cam_main">
      <div class="hp-toolbar">
        <div class="hp-seg-group" data-role="view-mode">
          <button type="button" class="hp-seg ${uiMemory.camViewMode === 'single' ? 'is-active' : ''}" data-view="single">
            ${iconSvg('cam', 12)} <span>Одна</span>
          </button>
          <button type="button" class="hp-seg ${uiMemory.camViewMode === 'split' ? 'is-active' : ''}" data-view="split">
            ${iconSvg('split', 12)} <span>Две</span>
          </button>
          <button type="button" class="hp-seg ${uiMemory.camViewMode === 'pip' ? 'is-active' : ''}" data-view="pip">
            ${iconSvg('pip', 12)} <span>В углу</span>
          </button>
        </div>
        <div class="hp-guard-pill mono" data-bind="forward-guard">CORRIDOR: —</div>
      </div>

      <div class="hp-viewport mode-${uiMemory.camViewMode}" data-role="viewport">
        <div class="hp-feed-box hp-feed-main">
          <img class="hp-stream-img" data-stream="main" alt="OV13B10 MAIN STREAM">
          <div class="hp-reticle-corners" aria-hidden="true"><i></i><i></i><i></i><i></i></div>
          <div class="hp-crosshair" aria-hidden="true">+</div>
          <div class="hp-feed-hud hp-feed-top">
            <span class="hp-feed-tag">MAIN // OV13B10 · 1080×720</span>
            <span class="mono" data-bind="main-fps">0.0 FPS</span>
          </div>
          <div class="hp-feed-hud hp-feed-bottom">
            <span class="mono" data-bind="main-dets">YOLO26: 0 ОБЪЕКТОВ</span>
            <span class="mono" data-bind="net-dist">СЕТКА: — М</span>
          </div>
        </div>

        <div class="hp-feed-box hp-feed-sub" data-role="sub-feed">
          <img class="hp-stream-img" data-stream="opt-sub" alt="OV9281 OPT NADIR STREAM">
          <div class="hp-reticle-corners" aria-hidden="true"><i></i><i></i><i></i><i></i></div>
          <div class="hp-feed-hud hp-feed-top">
            <span class="hp-feed-tag tag-cyan">OPT // -90° НАДИР</span>
            <span class="mono" data-bind="sub-opt-fps">0.0 FPS</span>
          </div>
        </div>
      </div>

      <div class="hp-yolo-bar">
        <div class="hp-seg-group" data-role="cam-replay-source">
          <button type="button" class="hp-seg" data-replay-src="none">3D-Стенд</button>
          <button type="button" class="hp-seg" data-replay-src="team_nadir">Полёт команды</button>
          <button type="button" class="hp-seg" data-replay-src="team_wide">Видео арены</button>
          <button type="button" class="hp-seg" data-replay-src="dataset_gallery">Фото датасета</button>
        </div>
      </div>

      <div class="hp-yolo-bar">
        <div class="hp-seg-group" data-role="cam-yolo-mode">
          <button type="button" class="hp-seg" data-yolo-preset="team_4class">4 фракции</button>
          <button type="button" class="hp-seg" data-yolo-preset="trash_int8">Мусор INT8</button>
          <button type="button" class="hp-seg" data-yolo-preset="off">Выкл</button>
        </div>
        <span class="hp-yolo-bar-info" data-bind="cam-yolo-info">YOLO: —</span>
      </div>

      <div class="hp-section">
        <div class="hp-sec-head">
          <span class="hp-sec-tag">02.A // СЕРВОПОДВЕС OV13B10 (-80° .. +30°)</span>
          <span class="mono hp-accent-val" data-bind="gimbal-deg">+10°</span>
        </div>
        <div class="hp-slider-row">
          <span class="mono hp-muted">-80°</span>
          <input type="range" class="hp-range" data-input="gimbal-slider" min="-80" max="30" step="1" value="10">
          <span class="mono hp-muted">+30°</span>
        </div>
        <div class="hp-preset-grid">
          ${GIMBAL_PRESETS.map((p) => `
            <button type="button" class="hp-btn hp-btn-xs mono" data-gimbal-preset="${p.deg}">${p.label}</button>
          `).join('')}
        </div>
        <div class="hp-row-between hp-mt-sm">
          <div class="mono hp-subnote">
            КОНТУР: <span data-bind="servo-status">2.5 Гц HIGH</span> · HOLDS: <span data-bind="servo-holds">0</span>
          </div>
          <div class="hp-btn-row-inline">
            <button type="button" class="hp-btn hp-btn-xs" data-act="pin-main">${iconSvg('pin', 12)} <span>ФИКСАЦИЯ</span></button>
            <button type="button" class="hp-btn hp-btn-xs hp-btn-accent" data-act="sweep-gimbal">${iconSvg('refresh', 12)} <span>SWEEP ТЕСТ</span></button>
          </div>
        </div>
      </div>
    </div>
  `;

  function applyViewMode(root, mode) {
    uiMemory.camViewMode = mode;
    const vp = root.querySelector('[data-role="viewport"]');
    if (vp) {
      vp.classList.remove('mode-single', 'mode-split', 'mode-pip');
      vp.classList.add(`mode-${mode}`);
    }
    root.querySelectorAll('[data-view]').forEach((btn) => {
      btn.classList.toggle('is-active', btn.getAttribute('data-view') === mode);
    });
    const needSub = mode === 'split' || mode === 'pip';
    if (needSub && !subStreamAttached && imgOptSubEl) {
      Api.attachMjpegStream?.(imgOptSubEl, 'opt');
      subStreamAttached = true;
    } else if (!needSub && subStreamAttached && imgOptSubEl) {
      Api.detachMjpegStream?.(imgOptSubEl);
      subStreamAttached = false;
    }
  }

  function commitGimbal(root, angleDeg, immediate = false) {
    const clamped = Math.max(-80, Math.min(30, Math.round(Number(angleDeg) || 0)));
    const slider = root?.querySelector('[data-input="gimbal-slider"]');
    if (slider && Number(slider.value) !== clamped) slider.value = String(clamped);
    setText(root, '[data-bind="gimbal-deg"]', `${clamped > 0 ? '+' : ''}${clamped}°`);
    root?.querySelectorAll('[data-gimbal-preset]').forEach((btn) => {
      btn.classList.toggle('is-active', Number(btn.getAttribute('data-gimbal-preset')) === clamped);
    });
    sceneController?.setGimbalAngle?.(clamped);

    if (gimbalDebounce) clearTimeout(gimbalDebounce);
    if (immediate) {
      Api.setGimbal?.(clamped);
    } else {
      gimbalDebounce = setTimeout(() => {
        Api.setGimbal?.(clamped);
      }, 85);
    }
  }

  function updateDom(root, st) {
    if (!root) return;
    const drone = getDrone(st);
    const vision = getVision(st);
    const fg = vision?.forward_guard || {};

    const mainFps = vision?.main_fps ?? drone?.camera_fps ?? 0;
    const optFps = vision?.opt_fps ?? drone?.opt_camera_fps ?? 0;
    setText(root, '[data-bind="main-fps"]', `${fmtNum(mainFps, 1)} FPS`);
    setText(root, '[data-bind="sub-opt-fps"]', `${fmtNum(optFps, 1)} FPS`);

    const detsMain = Array.isArray(vision?.detections_main) ? vision.detections_main.length : 0;
    const detsOpt = Array.isArray(vision?.detections_opt) ? vision.detections_opt.length : 0;
    setText(root, '[data-bind="main-dets"]', `YOLO: ${detsMain} в кадре (OPT: ${detsOpt})`);

    const yOn = vision?.yolo_enabled !== false;
    const wStr = String(vision?.yolo_weights || '');
    const activePreset = !yOn
      ? 'off'
      : (/team_best_4class/i.test(wStr) ? 'team_4class' : (/best_int8/i.test(wStr) ? 'trash_int8' : 'team_4class'));
    root.querySelectorAll('[data-yolo-preset]').forEach((b) => {
      b.classList.toggle('is-active', b.getAttribute('data-yolo-preset') === activePreset);
    });
    const activeReplay = String(vision?.replay_source || 'none');
    root.querySelectorAll('[data-replay-src]').forEach((b) => {
      b.classList.toggle('is-active', b.getAttribute('data-replay-src') === activeReplay);
    });
    const yMs = Math.round(Number(vision?.yolo_ms || 0));
    const yNames = [...(vision?.detections_main || []), ...(vision?.detections_opt || [])]
      .slice(0, 3)
      .map((d) => `${CLASS_LABELS_RU[String(d.class || '').toLowerCase()] || d.class} ${Math.round((d.conf || 0) * 100)}%`)
      .join(', ');
    setText(
      root,
      '[data-bind="cam-yolo-info"]',
      yOn ? (yNames || `Активно · ${yMs > 0 ? `${yMs} мс` : 'поиск...'}`) : 'Детекция выключена'
    );

    const netM = drone?.net_ahead_m ?? fg?.net_ahead_m;
    setText(root, '[data-bind="net-dist"]', Number.isFinite(Number(netM)) ? `СЕТКА: ${fmtNum(netM, 2)} М` : 'СЕТКА: — М');

    const guardEl = root.querySelector('[data-bind="forward-guard"]');
    if (guardEl) {
      const blocked = Boolean(fg?.obstacle_ahead) || (Number.isFinite(Number(netM)) && Number(netM) < 0.72);
      const warn = !blocked && Number.isFinite(Number(netM)) && Number(netM) < 1.05;
      const statusTxt = blocked ? 'GUARD: BRAKE RISK' : (warn ? 'GUARD: PROXIMITY' : 'GUARD: CLEAR');
      guardEl.textContent = statusTxt;
      setTone(guardEl, blocked ? 'tone-crit' : (warn ? 'tone-warn' : 'tone-ok'));
    }

    if (drone?.gimbal_deg !== undefined && !sliderDragging) {
      const slider = root.querySelector('[data-input="gimbal-slider"]');
      if (slider && document.activeElement !== slider) {
        const g = Math.round(Number(drone.gimbal_deg));
        slider.value = String(g);
        setText(root, '[data-bind="gimbal-deg"]', `${g > 0 ? '+' : ''}${g}°`);
        root.querySelectorAll('[data-gimbal-preset]').forEach((btn) => {
          btn.classList.toggle('is-active', Number(btn.getAttribute('data-gimbal-preset')) === g);
        });
      }
    }

    setText(root, '[data-bind="servo-status"]', drone?.servo_ok ? '2.5 Гц HIGH · OK' : 'STANDBY');
    setText(root, '[data-bind="servo-holds"]', drone?.servo_holds ?? 0);
  }

  return {
    id: 'cam_main',
    title: meta.title,
    code: meta.code,
    width: 496,
    height: 548,
    x: 34,
    y: 66,
    renderContent(target) {
      const markup = html();
      if (target instanceof HTMLElement) target.innerHTML = markup;
      return markup;
    },
    onMount(arg1, arg2) {
      const { root, state } = resolveRootAndState(null, arg1, arg2);
      rootEl = root;
      if (!root) return;

      imgMainEl = root.querySelector('[data-stream="main"]');
      imgOptSubEl = root.querySelector('[data-stream="opt-sub"]');
      subStreamAttached = false;

      if (imgMainEl) Api.attachMjpegStream?.(imgMainEl, 'main');
      applyViewMode(root, uiMemory.camViewMode);

      const slider = root.querySelector('[data-input="gimbal-slider"]');
      if (slider) {
        slider.addEventListener('pointerdown', () => { sliderDragging = true; });
        window.addEventListener('pointerup', () => { sliderDragging = false; }, { passive: true });
        slider.addEventListener('input', () => commitGimbal(root, slider.value, false));
        slider.addEventListener('change', () => {
          sliderDragging = false;
          commitGimbal(root, slider.value, true);
        });
      }

      root.addEventListener('click', async (e) => {
        const repBtn = e.target.closest('[data-replay-src]');
        if (repBtn) {
          const src = repBtn.getAttribute('data-replay-src') || 'none';
          const res = await Api.configureReplay?.(src);
          Api.refreshAllStreams?.();
          await store?.refreshState?.();
          if (res?.ok !== false) {
            const labels = {
              none: 'Интерактивный 3D-стенд с текстурой арены',
              team_nadir: 'Реальный видеопролёт команды над клеткой',
              team_wide: 'Видео арены команды (YOLO 4 фракции)',
              dataset_gallery: `Фото датасета ${(res?.gallery_index ?? 0) + 1}/${res?.gallery_count || 8} (нажмите ещё раз для следующего)`,
            };
            notify(labels[src] || 'Источник видео переключён', 'ok');
          }
          return;
        }
        const yoloBtn = e.target.closest('[data-yolo-preset]');
        if (yoloBtn) {
          const preset = yoloBtn.getAttribute('data-yolo-preset');
          let payload;
          if (preset === 'off') {
            payload = { enabled: false };
          } else if (preset === 'team_4class') {
            payload = {
              enabled: true,
              weights: 'AICode/team_best_4class_openvino_model',
              device: 'openvino:cpu',
              conf: 0.26,
              trash_only: false,
              camera_target: 'both',
              target: 'both',
            };
          } else {
            payload = {
              enabled: true,
              weights: 'AICode/best_int8_openvino_model',
              device: 'openvino:cpu',
              conf: 0.28,
              trash_only: false,
              camera_target: 'both',
              target: 'both',
            };
          }
          const res = await invokeApi('configureVision', [payload], payload);
          await store?.refreshState?.();
          if (res?.ok !== false) {
            notify(
              preset === 'off' ? 'Распознавание в трансляции выключено'
                : (preset === 'team_4class' ? 'YOLO команды (4 фракции: пластик, металл, бумага, прочее) активна' : 'YOLO INT8 (мусор) активна в трансляции'),
              'ok'
            );
          }
          return;
        }
        const viewBtn = e.target.closest('[data-view]');
        if (viewBtn) {
          applyViewMode(root, viewBtn.getAttribute('data-view') || 'single');
          return;
        }
        const presetBtn = e.target.closest('[data-gimbal-preset]');
        if (presetBtn) {
          commitGimbal(root, Number(presetBtn.getAttribute('data-gimbal-preset')), true);
          return;
        }
        const actBtn = e.target.closest('[data-act]');
        if (!actBtn) return;
        const act = actBtn.getAttribute('data-act');
        if (act === 'sweep-gimbal') {
          actBtn.disabled = true;
          try {
            await Api.sweepGimbal?.();
            notify('Запущен предполётный прогон сервоподвеса (+10° -> -45° -> -80°)', 'info');
          } finally {
            actBtn.disabled = false;
          }
        } else if (act === 'pin-main') {
          const res = await Api.pinDetection?.('main');
          notify(res?.ok !== false ? 'Объект с камеры MAIN зафиксирован на карту' : (res?.error || 'Нет объектов в кадре'), res?.ok !== false ? 'ok' : 'warn');
        }
      });

      updateDom(root, state);
    },
    onUpdate(arg1, arg2) {
      const { root, state } = resolveRootAndState(rootEl, arg1, arg2);
      updateDom(root, state);
    },
    onUnmount() {
      if (gimbalDebounce) clearTimeout(gimbalDebounce);
      if (imgMainEl) Api.detachMjpegStream?.(imgMainEl);
      if (subStreamAttached && imgOptSubEl) Api.detachMjpegStream?.(imgOptSubEl);
      imgMainEl = null;
      imgOptSubEl = null;
      subStreamAttached = false;
      rootEl = null;
    },
  };
}

/* ==========================================================================
   NODE 03 · OV9281/VI5300 — КАМЕРА OPT (НАДИР -90° + TOF VI5300)
   ========================================================================== */
function createCamOptSpec() {
  const meta = PANEL_META.cam_opt;
  let rootEl = null;
  let imgOptEl = null;
  let gsdTimer = null;

  const html = () => `
    <div class="hud-panel" data-panel="cam_opt">
      <div class="hp-viewport mode-single hp-viewport-opt">
        <div class="hp-feed-box hp-feed-main">
          <img class="hp-stream-img" data-stream="opt" alt="OV9281 OPT NADIR STREAM">
          <div class="hp-reticle-corners" aria-hidden="true"><i></i><i></i><i></i><i></i></div>
          <svg class="hp-nadir-svg" viewBox="0 0 200 125" fill="none" stroke="currentColor" stroke-width="0.9" aria-hidden="true">
            <circle cx="100" cy="62.5" r="22" stroke-dasharray="4 3"/>
            <line x1="68" y1="62.5" x2="92" y2="62.5"/>
            <line x1="108" y1="62.5" x2="132" y2="62.5"/>
            <line x1="100" y1="32" x2="100" y2="54.5"/>
            <line x1="100" y1="70.5" x2="100" y2="93"/>
          </svg>
          <div class="hp-feed-hud hp-feed-top">
            <span class="hp-feed-tag tag-cyan">OPT // OV9281 · 1280×800 GLOBAL SHUTTER · -90° NADIR</span>
            <span class="mono" data-bind="opt-fps">0.0 FPS</span>
          </div>
          <div class="hp-feed-hud hp-feed-bottom">
            <span class="mono" data-bind="opt-trash-count">МУСОР В КАДРЕ: 0</span>
            <span class="mono" data-bind="opt-nav-inline">OPT: —</span>
          </div>
        </div>
      </div>

      <div class="hp-section">
        <div class="hp-sec-head">
          <span class="hp-sec-tag">03.A // ЛАЗЕРНЫЙ ДАЛЬНОМЕР VI5300 ToF &amp; MOTION-OPT</span>
          <span class="hp-badge" data-bind="nav-badge">NO_DATA</span>
        </div>
        <div class="hp-metric-strip">
          <div class="hp-metric-cell">
            <span class="k">ToF ДИСТАНЦИЯ</span>
            <b class="v mono" data-bind="tof-dist">— м</b>
          </div>
          <div class="hp-metric-cell">
            <span class="k">ПОТОК НАВИГАЦИИ</span>
            <b class="v mono" data-bind="nav-sys-status">—</b>
          </div>
          <div class="hp-metric-cell">
            <span class="k">ЧАСТОТА OPT</span>
            <b class="v mono" data-bind="opt-fps-cell">0.0 FPS</b>
          </div>
          <div class="hp-metric-cell">
            <span class="k">ДЕТЕКЦИИ OPT</span>
            <b class="v mono" data-bind="opt-det-cell">0</b>
          </div>
        </div>
        <div class="hp-tof-meter">
          <div class="hp-tof-fill" data-role="tof-bar" style="width:0%"></div>
          <span class="hp-tof-limit" style="left:73.3%" title="Потолок защиты 2.20 м"></span>
        </div>
        <div class="hp-row-between hp-mt-xs">
          <span class="mono hp-subnote">ДИАПАЗОН КЛЕТКИ 0.00 .. 3.00 М (ЗАЩИТА ≤ 2.20 М)</span>
          <button type="button" class="hp-btn hp-btn-accent" data-act="pin-opt">
            ${iconSvg('pin', 13)} <span>ЗАФИКСИРОВАТЬ НАХОДКУ</span>
          </button>
        </div>
      </div>

      <div class="hp-section">
        <div class="hp-sec-head">
          <span class="hp-sec-tag">03.B // КАЛЬКУЛЯТОР GSD (ММ/ПИКС) И ПЯТНА ПОКРЫТИЯ</span>
          <button type="button" class="hp-btn hp-btn-xs" data-act="sync-tof-gsd">ИЗ ToF</button>
        </div>
        <div class="hp-form-grid">
          <label class="hp-field">
            <span>ВЫСОТА H, М (<b class="mono" data-bind="gsd-alt-lbl">${fmtNum(uiMemory.gsdAlt, 2)}</b>)</span>
            <input type="range" class="hp-range" data-input="gsd-alt" min="0.40" max="2.40" step="0.05" value="${uiMemory.gsdAlt}">
          </label>
          <label class="hp-field">
            <span>УГОЛ MAIN, ° (<b class="mono" data-bind="gsd-gimbal-lbl">${uiMemory.gsdGimbal}°</b>)</span>
            <input type="range" class="hp-range" data-input="gsd-gimbal" min="-80" max="10" step="5" value="${uiMemory.gsdGimbal}">
          </label>
        </div>
        <div class="hp-gsd-table">
          <div class="hp-gsd-card">
            <span class="hp-sec-tag">OPT OV9281 (-90° НАДИР)</span>
            <div class="hp-kv"><span class="k">РАЗРЕШЕНИЕ GSD</span><span class="v mono hp-cyan-val" data-bind="gsd-opt-mm">— мм/px</span></div>
            <div class="hp-kv"><span class="k">ПЯТНО НА ПОЛУ</span><span class="v mono" data-bind="gsd-opt-foot">— × — м</span></div>
          </div>
          <div class="hp-gsd-card">
            <span class="hp-sec-tag">MAIN OV13B10 (СЕРВО)</span>
            <div class="hp-kv"><span class="k">РАЗРЕШЕНИЕ GSD</span><span class="v mono hp-accent-val" data-bind="gsd-main-mm">— мм/px</span></div>
            <div class="hp-kv"><span class="k">ПЯТНО НА ПОЛУ</span><span class="v mono" data-bind="gsd-main-foot">— × — м</span></div>
          </div>
        </div>
      </div>
    </div>
  `;

  function applyGsdPayload(root, res) {
    if (!root || !res) return;
    uiMemory.lastGsdResult = res;
    const opt = res.opt || {};
    const main = res.main || res;
    setText(root, '[data-bind="gsd-opt-mm"]', opt.gsd_mm_per_px !== undefined ? `${fmtNum(opt.gsd_mm_per_px, 2)} мм/px` : '— мм/px');
    setText(
      root,
      '[data-bind="gsd-opt-foot"]',
      opt.footprint_w_m !== undefined ? `${fmtNum(opt.footprint_w_m, 2)} × ${fmtNum(opt.footprint_l_m, 2)} м` : '— × — м'
    );
    setText(root, '[data-bind="gsd-main-mm"]', main.gsd_mm_per_px !== undefined ? `${fmtNum(main.gsd_mm_per_px, 2)} мм/px` : '— мм/px');
    setText(
      root,
      '[data-bind="gsd-main-foot"]',
      main.footprint_w_m ? `${fmtNum(main.footprint_w_m, 2)} × ${fmtNum(main.footprint_l_m, 2)} м` : 'ГОРИЗОНТ (ЛУЧ)'
    );
  }

  function scheduleGsdCalc(root, immediate = false) {
    if (gsdTimer) clearTimeout(gsdTimer);
    const run = async () => {
      try {
        const res = await invokeApi(
          'calcGsd',
          [uiMemory.gsdAlt, uiMemory.gsdGimbal],
          { altitude_m: uiMemory.gsdAlt, gimbal_deg: uiMemory.gsdGimbal }
        );
        if (res?.ok !== false) applyGsdPayload(root, res);
      } catch {
        // silent fallback
      }
    };
    if (immediate) run();
    else gsdTimer = setTimeout(run, 110);
  }

  function updateDom(root, st) {
    if (!root) return;
    const drone = getDrone(st);
    const vision = getVision(st);

    const optFps = vision?.opt_fps ?? drone?.opt_camera_fps ?? 0;
    const detsOpt = Array.isArray(vision?.detections_opt) ? vision.detections_opt.length : 0;
    const dist = drone?.dist_m ?? (Array.isArray(drone?.position) ? drone.position[2] : null);
    const navSys = drone?.nav_system || 'OPT';
    const navSt = drone?.nav_status || 'NO_DATA';
    const navOk = String(navSt).toUpperCase() === 'OK';

    setText(root, '[data-bind="opt-fps"]', `${fmtNum(optFps, 1)} FPS`);
    setText(root, '[data-bind="opt-fps-cell"]', `${fmtNum(optFps, 1)} FPS`);
    setText(root, '[data-bind="opt-trash-count"]', `МУСОР В КАДРЕ: ${detsOpt}`);
    setText(root, '[data-bind="opt-det-cell"]', String(detsOpt));
    setText(root, '[data-bind="opt-nav-inline"]', `${navSys}: ${navSt}`);
    setText(root, '[data-bind="nav-sys-status"]', `${navSys}: ${navSt}`);
    setText(root, '[data-bind="tof-dist"]', dist !== null && dist !== undefined ? `${fmtNum(dist, 3)} м` : '— м');

    const navBadge = root.querySelector('[data-bind="nav-badge"]');
    if (navBadge) {
      navBadge.textContent = `${navSys} · ${navSt}`;
      setTone(navBadge, navOk ? 'tone-ok' : 'tone-warn');
    }

    const bar = root.querySelector('[data-role="tof-bar"]');
    if (bar) {
      const pct = Number.isFinite(Number(dist)) ? Math.max(2, Math.min(100, (Number(dist) / 3.0) * 100)) : 0;
      bar.style.width = `${pct.toFixed(1)}%`;
      bar.classList.toggle('is-high', Number(dist) > 2.05);
    }
  }

  return {
    id: 'cam_opt',
    title: meta.title,
    code: meta.code,
    width: 486,
    height: 572,
    x: 48,
    y: 74,
    renderContent(target) {
      const markup = html();
      if (target instanceof HTMLElement) target.innerHTML = markup;
      return markup;
    },
    onMount(arg1, arg2) {
      const { root, state } = resolveRootAndState(null, arg1, arg2);
      rootEl = root;
      if (!root) return;

      imgOptEl = root.querySelector('[data-stream="opt"]');
      if (imgOptEl) Api.attachMjpegStream?.(imgOptEl, 'opt');

      const altSlider = root.querySelector('[data-input="gsd-alt"]');
      const gimSlider = root.querySelector('[data-input="gsd-gimbal"]');

      if (altSlider) {
        altSlider.addEventListener('input', () => {
          uiMemory.gsdAlt = Number(altSlider.value);
          setText(root, '[data-bind="gsd-alt-lbl"]', fmtNum(uiMemory.gsdAlt, 2));
          scheduleGsdCalc(root, false);
        });
      }
      if (gimSlider) {
        gimSlider.addEventListener('input', () => {
          uiMemory.gsdGimbal = Number(gimSlider.value);
          setText(root, '[data-bind="gsd-gimbal-lbl"]', `${uiMemory.gsdGimbal}°`);
          scheduleGsdCalc(root, false);
        });
      }

      root.addEventListener('click', async (e) => {
        const actBtn = e.target.closest('[data-act]');
        if (!actBtn) return;
        const act = actBtn.getAttribute('data-act');
        if (act === 'pin-opt') {
          actBtn.disabled = true;
          try {
            const res = await Api.pinDetection?.('opt');
            if (res?.ok !== false) {
              notify('Находка с камеры OPT (-90°) нанесена на карту', 'ok');
            } else {
              notify(res?.error || 'В кадре OPT нет активных детекций', 'warn');
            }
          } finally {
            actBtn.disabled = false;
          }
        } else if (act === 'sync-tof-gsd') {
          const d = getDrone(store.state);
          const dist = Number(d?.dist_m ?? d?.position?.[2] ?? 1.35);
          uiMemory.gsdAlt = Math.max(0.4, Math.min(2.4, Number.isFinite(dist) && dist > 0.2 ? dist : 1.35));
          if (altSlider) altSlider.value = String(uiMemory.gsdAlt);
          setText(root, '[data-bind="gsd-alt-lbl"]', fmtNum(uiMemory.gsdAlt, 2));
          scheduleGsdCalc(root, true);
        }
      });

      updateDom(root, state);
      if (uiMemory.lastGsdResult) applyGsdPayload(root, uiMemory.lastGsdResult);
      scheduleGsdCalc(root, true);
    },
    onUpdate(arg1, arg2) {
      const { root, state } = resolveRootAndState(rootEl, arg1, arg2);
      updateDom(root, state);
    },
    onUnmount() {
      if (gsdTimer) clearTimeout(gsdTimer);
      if (imgOptEl) Api.detachMjpegStream?.(imgOptEl);
      imgOptEl = null;
      rootEl = null;
    },
  };
}

/* ==========================================================================
   NODE 04 · PROPULSION/AI — УПРАВЛЕНИЕ ПОЛЁТОМ, МИССИЯ И ИИ
   ========================================================================== */
function createMotorsFrontSpec() {
  const meta = PANEL_META.motors_front;
  let rootEl = null;
  let padCanvas = null;

  const DEFAULT_MODELS = ['yolo26x.pt', 'yolo26n.pt', 'AICode/best_int8_openvino_model'];
  const DEFAULT_DEVICES = ['auto', 'cuda:0', 'mps', 'openvino:cpu', 'intel:npu', 'cpu'];

  const html = () => `
    <div class="hud-panel" data-panel="motors_front">
      <div class="hp-section hp-preflight-compact">
        <div class="hp-checks-strip">
          <span class="hp-chk" data-chk="link">LINK</span>
          <span class="hp-chk" data-chk="battery">BATT</span>
          <span class="hp-chk" data-chk="nav_opt">OPT</span>
          <span class="hp-chk" data-chk="cameras">CAMERAS</span>
          <span class="hp-badge hp-ml-auto" data-bind="fly-state-badge">ON_LAND</span>
        </div>
        <div class="hp-blocker-line" data-bind="pf-reason">Ожидание дрона</div>
      </div>

      <div class="hp-section">
        <div class="hp-sec-head">
          <span class="hp-sec-tag">04.A // ТАКТИЧЕСКИЙ ПЛАНШЕТ 3.0×3.0 М &amp; ТОЧКА СТАРТА [H]</span>
          <span class="mono hp-cyan-val" data-bind="start-pos-lbl">H: +0.00, +0.00 м</span>
        </div>

        <div class="hp-mission-layout">
          <div class="hp-mini-radar-box">
            <canvas class="hp-mini-radar" data-role="mission-pad" width="210" height="210"></canvas>
            <button type="button" class="hp-btn hp-btn-xs hp-w-full ${uiMemory.pickingStartPoint ? 'is-active' : ''}" data-act="toggle-pick-h">
              ${iconSvg('reticle', 12)} <span data-bind="pick-h-lbl">КЛИК СТАРТА [H] НА РАДАРЕ</span>
            </button>
          </div>

          <div class="hp-mission-controls">
            <div class="hp-subnote mono">ПРЕСЕТЫ ТОЧКИ СТАРТА [H]:</div>
            <div class="hp-chip-grid">
              ${START_POINT_PRESETS.map((p) => `
                <button type="button" class="hp-chip mono" data-start-preset="${p.key}" data-fwd="${p.fwd}" data-right="${p.right}">${p.label}</button>
              `).join('')}
            </div>

            <div class="hp-subnote mono hp-mt-xs">9 СЕКТОРОВ ОБЛЁТА (FLU):</div>
            <div class="hp-sector-matrix" data-role="sector-matrix">
              ${TACTICAL_SECTORS.map((s) => `
                <button type="button" class="hp-sector-btn mono" data-sector="${s.id}" title="${s.name} (${fmtNum(s.fwd, 2)}, ${fmtNum(s.right, 2)} м)">
                  <span class="s-id">${s.id}</span>
                  <span class="s-ord" data-ord="${s.id}"></span>
                </button>
              `).join('')}
            </div>
          </div>
        </div>

        <div class="hp-preset-strip hp-mt-xs">
          <button type="button" class="hp-btn hp-btn-xs hp-btn-cyan" data-route="patrol">ПАТРУЛЬ ОТ СЕТКИ К СЕТКЕ</button>
          <button type="button" class="hp-btn hp-btn-xs" data-route="snake9">ЗМЕЙКА 9</button>
          <button type="button" class="hp-btn hp-btn-xs" data-route="cross5">КРЕСТ 5</button>
          <button type="button" class="hp-btn hp-btn-xs" data-route="clear">СБРОС</button>
        </div>

        <label class="hp-switch-row hp-mt-xs">
          <input type="checkbox" data-input="nose-first" ${uiMemory.noseFirst ? 'checked' : ''}>
          <span class="hp-switch-box"></span>
          <span class="hp-switch-txt">ВСЕГДА ЛЕТЕТЬ ПЕРЕДОМ (TURN-THEN-FLY · РАЗВОРОТ +10° У СЕТКИ)</span>
        </label>

        <div class="hp-form-grid hp-mt-xs">
          <label class="hp-field">
            <span>ВЫСОТА (<b class="mono" data-bind="m-alt-val">${fmtNum(uiMemory.missionAlt, 2)} м</b> · ЗАЩИТА ≤ 2.20 М)</span>
            <input type="range" class="hp-range" data-input="mission-alt" min="0.90" max="2.00" step="0.05" value="${uiMemory.missionAlt}">
          </label>
          <label class="hp-field">
            <span>ЗАВИСАНИЕ В ЗОНЕ (<b class="mono" data-bind="m-hov-val">${fmtNum(uiMemory.missionHover, 1)} с</b>)</span>
            <input type="range" class="hp-range" data-input="mission-hover" min="1.0" max="6.0" step="0.5" value="${uiMemory.missionHover}">
          </label>
        </div>
      </div>

      <div class="hp-section">
        <div class="hp-sec-head">
          <span class="hp-sec-tag">04.B // ИСПОЛНЕНИЕ ПОЛЁТА &amp; МИКРО-ШАГИ 0.25 М</span>
          <span class="mono hp-muted" data-bind="mission-progress">IDLE</span>
        </div>
        <div class="hp-flight-cta-grid">
          <button type="button" class="hp-btn hp-btn-accent" data-act="start-mission">
            ${iconSvg('play', 13)} <span>СТАРТ МИССИИ</span>
          </button>
          <button type="button" class="hp-btn hp-btn-danger" data-act="soft-land">
            ${iconSvg('land', 13)} <span>МЯГКАЯ ПОСАДКА [ESC]</span>
          </button>
          <button type="button" class="hp-btn hp-btn-warn" data-act="obstacle-brake">
            ${iconSvg('stop', 12)} <span>СТОП НА МЕСТЕ</span>
          </button>
          <button type="button" class="hp-btn hp-btn-cyan" data-act="manual-takeoff">
            ${iconSvg('takeoff', 13)} <span>РУЧНОЙ ВЗЛЁТ</span>
          </button>
        </div>

        <div class="hp-dpad-layout hp-mt-sm">
          <div class="hp-dpad-xy">
            <button type="button" class="hp-btn hp-btn-xs mono" data-nudge="0,0,0,25">Z · Влево ↶</button>
            <button type="button" class="hp-btn hp-btn-xs mono hp-dpad-primary" data-nudge="0.25,0,0,0">W · Вперёд</button>
            <button type="button" class="hp-btn hp-btn-xs mono" data-nudge="0,0,0,-25">X · Вправо ↷</button>
            <button type="button" class="hp-btn hp-btn-xs mono hp-dpad-primary" data-nudge="0,-0.25,0,0">A · Влево</button>
            <button type="button" class="hp-btn hp-btn-xs mono hp-btn-warn" data-act="obstacle-brake">HOLD</button>
            <button type="button" class="hp-btn hp-btn-xs mono hp-dpad-primary" data-nudge="0,0.25,0,0">D · Вправо</button>
            <span></span>
            <button type="button" class="hp-btn hp-btn-xs mono hp-dpad-primary" data-nudge="-0.25,0,0,0">S · Назад</button>
            <span></span>
          </div>
          <div class="hp-dpad-z">
            <button type="button" class="hp-btn hp-btn-xs mono" data-nudge="0,0,0.20,0">Space ↑</button>
            <button type="button" class="hp-btn hp-btn-xs mono" data-nudge="0,0,-0.20,0">Shift ↓</button>
          </div>
        </div>
        <div class="hp-subnote hp-mt-xs">Клавиатура в полёте (RU/EN): WASD · Space вверх · Shift вниз · Z / X поворот на месте · Esc посадка</div>
      </div>

      <div class="hp-section">
        <div class="hp-sec-head">
          <span class="hp-sec-tag">04.C // НЕЙРОСЕТЬ ULTRALYTICS YOLO26 НА ЛЕТУ</span>
          <span class="mono hp-cyan-val" data-bind="yolo-perf">0.0 FPS · 0 МС</span>
        </div>
        <div class="hp-row-between">
          <label class="hp-switch-row">
            <input type="checkbox" data-input="yolo-enabled" checked>
            <span class="hp-switch-box"></span>
            <span class="hp-switch-txt">ИНФЕРЕНС YOLO26 АКТИВЕН</span>
          </label>
          <label class="hp-switch-row">
            <input type="checkbox" data-input="yolo-autopin" checked>
            <span class="hp-switch-box"></span>
            <span class="hp-switch-txt">AUTO-PIN НА КАРТУ</span>
          </label>
        </div>
        <div class="hp-form-grid hp-mt-xs">
          <label class="hp-field">
            <span>МОДЕЛЬ ВЕСОВ</span>
            <select class="hp-select mono" data-input="yolo-weights"></select>
          </label>
          <label class="hp-field">
            <span>УСКОРИТЕЛЬ</span>
            <select class="hp-select mono" data-input="yolo-device"></select>
          </label>
          <label class="hp-field">
            <span>ПОРОГ CONF (<b class="mono" data-bind="yolo-conf-lbl">0.30</b>)</span>
            <input type="range" class="hp-range" data-input="yolo-conf" min="0.10" max="0.85" step="0.05" value="0.30">
          </label>
          <label class="hp-field">
            <span>ЦЕЛЕВЫЕ КАМЕРЫ</span>
            <select class="hp-select mono" data-input="yolo-target">
              <option value="both">BOTH (MAIN + OPT)</option>
              <option value="opt">OPT (-90° НАДИР)</option>
              <option value="main">MAIN (СЕРВО)</option>
            </select>
          </label>
        </div>
        <button type="button" class="hp-btn hp-btn-cyan hp-w-full hp-mt-xs" data-act="apply-vision">
          ${iconSvg('cpu', 13)} <span>ПРИМЕНИТЬ КОНФИГУРАЦИЮ YOLO26</span>
        </button>
      </div>
    </div>
  `;

  function worldToPad(fwd, right, size) {
    const pad = 16;
    const span = size - pad * 2;
    const x = pad + ((right + 1.5) / 3.0) * span;
    const y = pad + ((1.5 - fwd) / 3.0) * span;
    return [x, y];
  }

  function padToWorld(px, py, size) {
    const pad = 16;
    const span = size - pad * 2;
    const right = ((px - pad) / span) * 3.0 - 1.5;
    const fwd = 1.5 - ((py - pad) / span) * 3.0;
    return { fwd, right };
  }

  function refreshSectorMatrixUi(root) {
    if (!root) return;
    root.querySelectorAll('[data-sector]').forEach((btn) => {
      const id = btn.getAttribute('data-sector');
      const idx = uiMemory.selectedSectors.indexOf(id);
      btn.classList.toggle('is-selected', idx >= 0);
      const ordEl = btn.querySelector(`[data-ord="${id}"]`);
      if (ordEl) ordEl.textContent = idx >= 0 ? String(idx + 1).padStart(2, '0') : '';
    });
  }

  function drawMissionPad(canvas, st) {
    if (!canvas) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const cssSize = 210;
    if (canvas.width !== cssSize * dpr) {
      canvas.width = cssSize * dpr;
      canvas.height = cssSize * dpr;
    }
    const ctx = canvas.getContext('2d');
    ctx.save();
    ctx.scale(dpr, dpr);
    const S = cssSize;
    ctx.fillStyle = '#090C10';
    ctx.fillRect(0, 0, S, S);

    // 0.5m grid
    ctx.strokeStyle = 'rgba(220, 228, 236, 0.07)';
    ctx.lineWidth = 1;
    for (let g = -1.5; g <= 1.501; g += 0.5) {
      const [x0, y0] = worldToPad(g, -1.5, S);
      const [x1, y1] = worldToPad(g, 1.5, S);
      ctx.beginPath(); ctx.moveTo(x0, y0); ctx.lineTo(x1, y1); ctx.stroke();
      const [xa, ya] = worldToPad(-1.5, g, S);
      const [xb, yb] = worldToPad(1.5, g, S);
      ctx.beginPath(); ctx.moveTo(xa, ya); ctx.lineTo(xb, yb); ctx.stroke();
    }

    // Outer 3.0m cage border
    const [c0x, c0y] = worldToPad(1.5, -1.5, S);
    const [c1x, c1y] = worldToPad(-1.5, 1.5, S);
    ctx.strokeStyle = 'rgba(220, 228, 236, 0.30)';
    ctx.lineWidth = 1.25;
    ctx.strokeRect(c0x, c0y, c1x - c0x, c1y - c0y);

    // Geofence +-1.05m
    const [g0x, g0y] = worldToPad(1.05, -1.05, S);
    const [g1x, g1y] = worldToPad(-1.05, 1.05, S);
    ctx.strokeStyle = 'rgba(232, 93, 36, 0.55)';
    ctx.setLineDash([4, 4]);
    ctx.strokeRect(g0x, g0y, g1x - g0x, g1y - g0y);
    ctx.setLineDash([]);

    // Planned route polyline H -> sectors -> H
    const sp = uiMemory.startPos;
    const [hx, hy] = worldToPad(sp.fwd, sp.right, S);
    if (uiMemory.selectedSectors.length) {
      ctx.strokeStyle = 'rgba(56, 189, 248, 0.65)';
      ctx.lineWidth = 1.4;
      ctx.beginPath();
      ctx.moveTo(hx, hy);
      uiMemory.selectedSectors.forEach((sid) => {
        const sec = SECTOR_BY_ID[sid];
        if (!sec) return;
        const [sx, sy] = worldToPad(sec.fwd, sec.right, S);
        ctx.lineTo(sx, sy);
      });
      ctx.lineTo(hx, hy);
      ctx.stroke();
    }

    // 9 sector nodes
    TACTICAL_SECTORS.forEach((sec) => {
      const [sx, sy] = worldToPad(sec.fwd, sec.right, S);
      const order = uiMemory.selectedSectors.indexOf(sec.id);
      ctx.fillStyle = order >= 0 ? 'rgba(56, 189, 248, 0.24)' : 'rgba(220, 228, 236, 0.06)';
      ctx.strokeStyle = order >= 0 ? '#38BDF8' : 'rgba(220, 228, 236, 0.22)';
      ctx.lineWidth = 1;
      ctx.fillRect(sx - 9, sy - 9, 18, 18);
      ctx.strokeRect(sx - 9, sy - 9, 18, 18);
      ctx.fillStyle = order >= 0 ? '#E2E8F0' : 'rgba(220, 228, 236, 0.45)';
      ctx.font = '600 8.5px "IBM Plex Mono", monospace';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(order >= 0 ? String(order + 1) : sec.id, sx, sy + 0.5);
    });

    // Start point [H]
    ctx.strokeStyle = '#F59E0B';
    ctx.fillStyle = 'rgba(245, 158, 11, 0.20)';
    ctx.lineWidth = 1.4;
    ctx.beginPath(); ctx.arc(hx, hy, 8, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
    ctx.fillStyle = '#F59E0B';
    ctx.font = '600 9px "IBM Plex Mono", monospace';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText('H', hx, hy + 0.5);

    // Live drone position
    const drone = getDrone(st);
    if (drone?.nose_position) {
      const df = Number(drone.nose_position[0] || 0);
      const dr = Number(drone.nose_position[1] || 0);
      const yawRad = (Number(drone.yaw_deg || 0) * Math.PI) / 180;
      const [dx, dy] = worldToPad(df, dr, S);
      ctx.save();
      ctx.translate(dx, dy);
      ctx.rotate(-yawRad);
      ctx.fillStyle = '#22C55E';
      ctx.beginPath();
      ctx.moveTo(0, -8);
      ctx.lineTo(5.5, 6);
      ctx.lineTo(0, 3);
      ctx.lineTo(-5.5, 6);
      ctx.closePath();
      ctx.fill();
      ctx.restore();
    }

    ctx.restore();
  }

  async function pushStartPoint(root, fwd, right) {
    const cf = Math.max(-0.85, Math.min(0.85, Number(fwd) || 0));
    const cr = Math.max(-0.85, Math.min(0.85, Number(right) || 0));
    uiMemory.startPos = { fwd: cf, right: cr, dirty: true };
    uiMemory.pickingStartPoint = false;
    const pickBtn = root?.querySelector('[data-act="toggle-pick-h"]');
    if (pickBtn) pickBtn.classList.remove('is-active');
    setText(root, '[data-bind="pick-h-lbl"]', 'КЛИК СТАРТА [H] НА РАДАРЕ');
    setText(root, '[data-bind="start-pos-lbl"]', `H: ${fmtNum(cf, 2, true)}, ${fmtNum(cr, 2, true)} м`);
    drawMissionPad(padCanvas, store.state);
    await invokeApi('setStartPoint', [cf, cr], { fwd: cf, right: cr, start_pos: { fwd: cf, right: cr } });
    notify(`Точка старта [H] -> (${fmtNum(cf, 2, true)}, ${fmtNum(cr, 2, true)}) м`, 'ok');
  }

  async function applyVisionConfig(root) {
    if (!root) return;
    const enabled = Boolean(root.querySelector('[data-input="yolo-enabled"]')?.checked);
    const autoPin = Boolean(root.querySelector('[data-input="yolo-autopin"]')?.checked);
    const weights = root.querySelector('[data-input="yolo-weights"]')?.value || 'yolo26x.pt';
    const device = root.querySelector('[data-input="yolo-device"]')?.value || 'auto';
    const conf = Number(root.querySelector('[data-input="yolo-conf"]')?.value || 0.30);
    const target = root.querySelector('[data-input="yolo-target"]')?.value || 'both';
    const payload = {
      enabled,
      weights,
      device,
      conf,
      camera_target: target,
      target,
      auto_pin: autoPin,
    };
    const res = await invokeApi('configureVision', [payload], payload);
    if (res?.ok !== false) {
      notify(`YOLO26 обновлён: ${weights} @ ${device}`, 'ok');
    } else {
      notify(res?.error || 'Ошибка настройки YOLO26', 'error');
    }
  }

  function updateDom(root, st) {
    if (!root) return;
    const drone = getDrone(st);
    const vision = getVision(st);
    const pf = getPreflight(st);
    const checks = pf?.checks || {};

    ['link', 'battery', 'nav_opt', 'cameras'].forEach((k) => {
      const el = root.querySelector(`[data-chk="${k}"]`);
      if (!el) return;
      const ok = Boolean(checks[k]);
      el.classList.toggle('is-ok', ok);
      el.classList.toggle('is-fail', !ok);
    });

    const flyState = drone?.fly_state || 'OFFLINE';
    const flyBadge = root.querySelector('[data-bind="fly-state-badge"]');
    if (flyBadge) {
      flyBadge.textContent = flyState;
      setTone(flyBadge, flyState === 'IN_SKY' ? 'tone-orange' : (flyState === 'ON_LAND' ? 'tone-ok' : 'tone-muted'));
    }

    const blockers = Array.isArray(pf?.blockers) ? pf.blockers : [];
    const pfEl = root.querySelector('[data-bind="pf-reason"]');
    if (pfEl) {
      const teleBits = [];
      if (drone?.battery_v != null) teleBits.push(`${fmtNum(drone.battery_v, 2)} В`);
      if (drone?.nav_status) teleBits.push(`${drone.nav_system || 'OPT'}: ${drone.nav_status}`);
      if (drone?.camera_fps != null) teleBits.push(`MAIN ${fmtNum(drone.camera_fps, 0)} / OPT ${fmtNum(drone.opt_camera_fps ?? 0, 0)} FPS`);
      if (drone?.yaw_deg != null && drone?.fly_state === 'IN_SKY') teleBits.push(`курс ${fmtNum(drone.yaw_deg, 0, true)}°`);
      const teleStr = teleBits.length ? ` · ${teleBits.join(' · ')}` : '';
      pfEl.textContent = pf?.ready_to_fly
        ? `${getSimEnabled(st) ? 'Демо готово' : 'Готов к полёту'}${teleStr}`
        : `${blockers[0] || 'Ожидание дрона'}${teleStr}`;
      setTone(pfEl, pf?.ready_to_fly ? 'tone-ok' : 'tone-warn');
    }

    if (!uiMemory.startPos.dirty && Array.isArray(drone?.start_nose) && drone.start_nose.length >= 2) {
      uiMemory.startPos.fwd = Number(drone.start_nose[0]) || 0;
      uiMemory.startPos.right = Number(drone.start_nose[1]) || 0;
    }
    setText(
      root,
      '[data-bind="start-pos-lbl"]',
      `H: ${fmtNum(uiMemory.startPos.fwd, 2, true)}, ${fmtNum(uiMemory.startPos.right, 2, true)} м`
    );

    const stage = drone?.mission_stage || 'idle';
    const zDone = drone?.zones_done ?? 0;
    const zTot = drone?.zones_total ?? 0;
    const curZ = drone?.current_zone ? ` · ${drone.current_zone}` : '';
    setText(
      root,
      '[data-bind="mission-progress"]',
      drone?.mission_active ? `${String(stage).toUpperCase()} [${zDone}/${zTot}]${curZ}` : String(stage).toUpperCase()
    );

    // YOLO26 dynamic fields
    setText(
      root,
      '[data-bind="yolo-perf"]',
      `${fmtNum(vision?.vision_fps ?? 0, 1)} FPS · ${fmtNum(vision?.yolo_ms ?? 0, 0)} МС`
    );

    const models = [...DEFAULT_MODELS];
    (vision?.available_models || []).forEach((m) => {
      if (m && !models.includes(m)) models.push(m);
    });
    const devices = [];
    (vision?.available_devices || DEFAULT_DEVICES).forEach((d) => {
      if (d && !devices.includes(d)) devices.push(d);
    });
    DEFAULT_DEVICES.forEach((d) => {
      if (!devices.includes(d)) devices.push(d);
    });

    syncSelectOptions(root.querySelector('[data-input="yolo-weights"]'), models, vision?.yolo_weights);
    syncSelectOptions(root.querySelector('[data-input="yolo-device"]'), devices, vision?.yolo_device);

    const targetSel = root.querySelector('[data-input="yolo-target"]');
    const curTarget = vision?.camera_target || vision?.target;
    if (targetSel && curTarget && document.activeElement !== targetSel && !targetSel.dataset.dirty) {
      targetSel.value = curTarget;
    }

    const confSlider = root.querySelector('[data-input="yolo-conf"]');
    if (confSlider && vision?.yolo_conf !== undefined && document.activeElement !== confSlider && !confSlider.dataset.dirty) {
      confSlider.value = String(vision.yolo_conf);
      setText(root, '[data-bind="yolo-conf-lbl"]', fmtNum(vision.yolo_conf, 2));
    }

    const enBox = root.querySelector('[data-input="yolo-enabled"]');
    if (enBox && vision?.yolo_enabled !== undefined && document.activeElement !== enBox && !enBox.dataset.dirty) {
      enBox.checked = Boolean(vision.yolo_enabled);
    }
    const apBox = root.querySelector('[data-input="yolo-autopin"]');
    if (apBox && vision?.auto_pin !== undefined && document.activeElement !== apBox && !apBox.dataset.dirty) {
      apBox.checked = Boolean(vision.auto_pin);
    }

    refreshSectorMatrixUi(root);
    drawMissionPad(padCanvas, st);
  }

  return {
    id: 'motors_front',
    title: meta.title,
    code: meta.code,
    width: 528,
    height: 618,
    x: Math.max(24, (typeof window !== 'undefined' ? window.innerWidth : 1440) - 554),
    y: 56,
    renderContent(target) {
      const markup = html();
      if (target instanceof HTMLElement) target.innerHTML = markup;
      return markup;
    },
    onMount(arg1, arg2) {
      const { root, state } = resolveRootAndState(null, arg1, arg2);
      rootEl = root;
      if (!root) return;
      padCanvas = root.querySelector('[data-role="mission-pad"]');

      if (padCanvas) {
        padCanvas.addEventListener('click', (e) => {
          const rect = padCanvas.getBoundingClientRect();
          const px = ((e.clientX - rect.left) / rect.width) * 210;
          const py = ((e.clientY - rect.top) / rect.height) * 210;
          const { fwd, right } = padToWorld(px, py, 210);

          if (uiMemory.pickingStartPoint || e.shiftKey) {
            pushStartPoint(root, fwd, right);
            return;
          }
          // Otherwise toggle nearest sector
          let best = null;
          let bestDist = 0.34;
          for (const sec of TACTICAL_SECTORS) {
            const d = Math.hypot(sec.fwd - fwd, sec.right - right);
            if (d < bestDist) {
              bestDist = d;
              best = sec;
            }
          }
          if (best) {
            const idx = uiMemory.selectedSectors.indexOf(best.id);
            if (idx >= 0) uiMemory.selectedSectors.splice(idx, 1);
            else uiMemory.selectedSectors.push(best.id);
            refreshSectorMatrixUi(root);
            drawMissionPad(padCanvas, store.state);
          }
        });
      }

      const altSlider = root.querySelector('[data-input="mission-alt"]');
      if (altSlider) {
        altSlider.addEventListener('input', () => {
          uiMemory.missionAlt = Number(altSlider.value);
          setText(root, '[data-bind="m-alt-val"]', `${fmtNum(uiMemory.missionAlt, 2)} м`);
        });
      }

      const hovSlider = root.querySelector('[data-input="mission-hover"]');
      if (hovSlider) {
        hovSlider.addEventListener('input', () => {
          uiMemory.missionHover = Number(hovSlider.value);
          setText(root, '[data-bind="m-hov-val"]', `${fmtNum(uiMemory.missionHover, 1)} с`);
        });
      }

      const nfToggle = root.querySelector('[data-input="nose-first"]');
      if (nfToggle) {
        nfToggle.addEventListener('change', () => {
          uiMemory.noseFirst = Boolean(nfToggle.checked);
        });
      }

      const confSlider = root.querySelector('[data-input="yolo-conf"]');
      if (confSlider) {
        confSlider.addEventListener('input', () => {
          confSlider.dataset.dirty = '1';
          setText(root, '[data-bind="yolo-conf-lbl"]', fmtNum(confSlider.value, 2));
        });
        confSlider.addEventListener('change', () => applyVisionConfig(root));
      }

      ['yolo-enabled', 'yolo-autopin', 'yolo-target'].forEach((name) => {
        const el = root.querySelector(`[data-input="${name}"]`);
        if (el) {
          el.addEventListener('change', () => {
            el.dataset.dirty = '1';
            applyVisionConfig(root);
          });
        }
      });

      root.addEventListener('click', async (e) => {
        const startPreset = e.target.closest('[data-start-preset]');
        if (startPreset) {
          const fwd = Number(startPreset.getAttribute('data-fwd') || 0);
          const right = Number(startPreset.getAttribute('data-right') || 0);
          await pushStartPoint(root, fwd, right);
          return;
        }

        const sectorBtn = e.target.closest('[data-sector]');
        if (sectorBtn) {
          const id = sectorBtn.getAttribute('data-sector');
          const idx = uiMemory.selectedSectors.indexOf(id);
          if (idx >= 0) uiMemory.selectedSectors.splice(idx, 1);
          else uiMemory.selectedSectors.push(id);
          refreshSectorMatrixUi(root);
          drawMissionPad(padCanvas, store.state);
          return;
        }

        const routeBtn = e.target.closest('[data-route]');
        if (routeBtn) {
          const key = routeBtn.getAttribute('data-route');
          uiMemory.selectedSectors = key === 'clear' ? [] : [...(ROUTE_PRESETS[key] || [])];
          refreshSectorMatrixUi(root);
          drawMissionPad(padCanvas, store.state);
          return;
        }

        const nudgeBtn = e.target.closest('[data-nudge]');
        if (nudgeBtn) {
          nudgeBtn.blur();
          const [fwd, right, up, yaw] = nudgeBtn.getAttribute('data-nudge').split(',').map(Number);
          const res = await invokeApi(
            'nudge',
            [fwd, right, up, yaw],
            { fwd_m: fwd, right_m: right, up_m: up, yaw_deg: yaw }
          );
          if (res?.ok === false) notify(res.error || 'Шаг отклонён (выполните взлёт)', 'warn');
          await store?.refreshState?.();
          return;
        }

        const actBtn = e.target.closest('[data-act]');
        if (!actBtn) return;
        actBtn.blur();
        const act = actBtn.getAttribute('data-act');

        if (act === 'toggle-pick-h') {
          uiMemory.pickingStartPoint = !uiMemory.pickingStartPoint;
          actBtn.classList.toggle('is-active', uiMemory.pickingStartPoint);
          setText(
            root,
            '[data-bind="pick-h-lbl"]',
            uiMemory.pickingStartPoint ? 'КЛИКНИТЕ ТОЧКУ НА ПЛАНШЕТЕ...' : 'КЛИК СТАРТА [H] НА РАДАРЕ'
          );
        } else if (act === 'start-mission') {
          if (!uiMemory.selectedSectors.length) {
            notify('Выберите хотя бы один тактический сектор облёта', 'warn');
            return;
          }
          const zones = uiMemory.selectedSectors
            .map((id) => SECTOR_BY_ID[id])
            .filter(Boolean)
            .map((s) => ({ id: s.id, name: s.name, fwd: s.fwd, right: s.right }));
          const payload = {
            zones,
            altitude_m: uiMemory.missionAlt,
            hover_s: uiMemory.missionHover,
            gimbal_deg: 10,
            start_pos: { fwd: uiMemory.startPos.fwd, right: uiMemory.startPos.right },
            nose_first: uiMemory.noseFirst,
          };
          actBtn.disabled = true;
          try {
            const res = await invokeApi('startMission', [payload], payload);
            if (res?.ok !== false) {
              notify(`Миссия запущена: ${zones.length} зон · Turn-Then-Fly ${uiMemory.noseFirst ? 'ON' : 'OFF'}`, 'ok');
            } else {
              notify(res?.error || 'Запуск миссии отклонён', 'error');
            }
          } finally {
            actBtn.disabled = false;
          }
        } else if (act === 'soft-land') {
          await Api.stopMission?.();
          notify('Команда двухступенчатой мягкой посадки отправлена', 'warn');
        } else if (act === 'obstacle-brake') {
          await Api.obstacleBrake?.();
          notify('Экстренное торможение и удержание точки', 'warn');
        } else if (act === 'manual-takeoff') {
          const payload = {
            altitude_m: uiMemory.missionAlt,
            start_pos: { fwd: uiMemory.startPos.fwd, right: uiMemory.startPos.right },
          };
          const res = await invokeApi('takeoff', [uiMemory.missionAlt, payload.start_pos], payload);
          if (res?.ok !== false) notify(`Взлёт на высоту ${fmtNum(uiMemory.missionAlt, 2)} м`, 'ok');
          else notify(res?.error || 'Ошибка взлёта', 'error');
        } else if (act === 'apply-vision') {
          ['yolo-conf', 'yolo-enabled', 'yolo-autopin', 'yolo-target'].forEach((n) => {
            const el = root.querySelector(`[data-input="${n}"]`);
            if (el) delete el.dataset.dirty;
          });
          await applyVisionConfig(root);
        }
      });

      updateDom(root, state);
    },
    onUpdate(arg1, arg2) {
      const { root, state } = resolveRootAndState(rootEl, arg1, arg2);
      updateDom(root, state);
    },
    onUnmount() {
      padCanvas = null;
      rootEl = null;
    },
  };
}

/* ==========================================================================
   NODE 05 · 6-DOF/CAGE — ТЕЛЕМЕТРИЯ 6-DOF, ГЕОФЕНСИНГ 3×3×3 М И АРХИВ
   ========================================================================== */
function createMotorsRearSpec() {
  const meta = PANEL_META.motors_rear;
  let rootEl = null;
  let radarCanvas = null;
  let lastLogsSig = '';
  let lastRunThumbsSig = '';

  const html = () => `
    <div class="hud-panel" data-panel="motors_rear">
      <div class="hp-section">
        <div class="hp-sec-head">
          <span class="hp-sec-tag">05.A // МАТРИЦА ТЕЛЕМЕТРИИ 6-DOF (FLU)</span>
          <span class="mono hp-cyan-val" data-bind="net-ahead-pill">ДО СЕТКИ: — М</span>
        </div>
        <div class="hp-dof-grid">
          <div class="hp-kv"><span class="k">POS [X, Y, Z]</span><span class="v mono" data-bind="t-pos">—</span></div>
          <div class="hp-kv"><span class="k">NOSE [FWD, RGT, Z]</span><span class="v mono" data-bind="t-nose">—</span></div>
          <div class="hp-kv"><span class="k">VEL [Vx, Vy, Vz]</span><span class="v mono" data-bind="t-vel">—</span></div>
          <div class="hp-kv"><span class="k">R / P / Y (°)</span><span class="v mono" data-bind="t-rpy">—</span></div>
          <div class="hp-kv"><span class="k">YAW / YAW0</span><span class="v mono" data-bind="t-yaw">—</span></div>
          <div class="hp-kv"><span class="k">АКБ V / TEMP</span><span class="v mono" data-bind="t-batt">—</span></div>
          <div class="hp-kv"><span class="k">FPS MAIN / OPT</span><span class="v mono" data-bind="t-fps">—</span></div>
          <div class="hp-kv"><span class="k">SERVO 2.5 Гц</span><span class="v mono" data-bind="t-servo">—</span></div>
        </div>
      </div>

      <div class="hp-section">
        <div class="hp-sec-head">
          <span class="hp-sec-tag">05.B // ВЕКТОРНЫЙ 2D-РАДАР ГЕОФЕНСИНГА 3.0×3.0×3.0 М</span>
          <span class="mono hp-muted">±1.50 М · ЗАЩИТА ±1.05 М</span>
        </div>
        <div class="hp-radar-stage">
          <canvas class="hp-geofence-radar" data-role="geofence-radar" width="300" height="300"></canvas>
        </div>
      </div>

      <div class="hp-section">
        <div class="hp-sec-head">
          <span class="hp-sec-tag">05.C // БОРТОВОЙ ТЕРМИНАЛ ЖУРНАЛА</span>
          <span class="mono hp-muted" data-bind="log-count">0 СТРОК</span>
        </div>
        <pre class="hp-log-terminal mono" data-role="drone-logs">[ОЖИДАНИЕ ПОТОКА ЛОГОВ БОРТОВОГО АГЕНТА...]</pre>
      </div>

      <div class="hp-section">
        <div class="hp-sec-head">
          <span class="hp-sec-tag">05.D // АРХИВ ЗАПИСАННЫХ ВЫЛЕТОВ</span>
          <button type="button" class="hp-btn hp-btn-xs" data-act="refresh-runs">${iconSvg('refresh', 12)} <span>ОБНОВИТЬ</span></button>
        </div>
        <div class="hp-inline-form">
          <select class="hp-select mono" data-input="run-select"></select>
          <button type="button" class="hp-btn hp-btn-xs hp-btn-cyan" data-act="load-run">ОТКРЫТЬ</button>
        </div>
        <div class="hp-run-meta mono" data-bind="run-summary">ВЫБЕРИТЕ ВЫЛЕТ ДЛЯ ПРОСМОТРА МЕТАДАННЫХ И КАДРОВ</div>
        <div class="hp-thumb-strip" data-role="run-thumbs"></div>
      </div>
    </div>
  `;

  function drawGeofenceRadar(canvas, st) {
    if (!canvas) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const S = 300;
    if (canvas.width !== S * dpr) {
      canvas.width = S * dpr;
      canvas.height = S * dpr;
    }
    const ctx = canvas.getContext('2d');
    ctx.save();
    ctx.scale(dpr, dpr);

    const pad = 22;
    const span = S - pad * 2;
    const toPx = (fwd, right) => [
      pad + ((right + 1.5) / 3.0) * span,
      pad + ((1.5 - fwd) / 3.0) * span,
    ];

    ctx.fillStyle = '#080B0E';
    ctx.fillRect(0, 0, S, S);

    // Sub-grid 0.25m
    for (let v = -1.5; v <= 1.501; v += 0.25) {
      const major = Math.abs(v % 0.5) < 1e-5;
      ctx.strokeStyle = major ? 'rgba(220, 228, 236, 0.11)' : 'rgba(220, 228, 236, 0.045)';
      ctx.lineWidth = 1;
      const [x0, y0] = toPx(v, -1.5);
      const [x1, y1] = toPx(v, 1.5);
      ctx.beginPath(); ctx.moveTo(x0, y0); ctx.lineTo(x1, y1); ctx.stroke();
      const [xa, ya] = toPx(-1.5, v);
      const [xb, yb] = toPx(1.5, v);
      ctx.beginPath(); ctx.moveTo(xa, ya); ctx.lineTo(xb, yb); ctx.stroke();
    }

    // Center axes
    const [cx0, cy0] = toPx(0, -1.5);
    const [cx1, cy1] = toPx(0, 1.5);
    const [cyA, cyB] = toPx(1.5, 0);
    const [cyC, cyD] = toPx(-1.5, 0);
    ctx.strokeStyle = 'rgba(220, 228, 236, 0.16)';
    ctx.beginPath();
    ctx.moveTo(cx0, cy0); ctx.lineTo(cx1, cy1);
    ctx.moveTo(cyA, cyB); ctx.lineTo(cyC, cyD);
    ctx.stroke();

    // Cage walls +-1.50m
    const [w0x, w0y] = toPx(1.5, -1.5);
    const [w1x, w1y] = toPx(-1.5, 1.5);
    ctx.strokeStyle = 'rgba(220, 228, 236, 0.42)';
    ctx.lineWidth = 1.5;
    ctx.strokeRect(w0x, w0y, w1x - w0x, w1y - w0y);

    // Geofencing contour +-1.05m
    const [g0x, g0y] = toPx(1.05, -1.05);
    const [g1x, g1y] = toPx(-1.05, 1.05);
    ctx.strokeStyle = '#E85D24';
    ctx.lineWidth = 1.25;
    ctx.setLineDash([6, 4]);
    ctx.strokeRect(g0x, g0y, g1x - g0x, g1y - g0y);
    ctx.setLineDash([]);

    // Start point [H]
    const drone = getDrone(st);
    const startArr = Array.isArray(drone?.start_nose) ? drone.start_nose : [uiMemory.startPos.fwd, uiMemory.startPos.right];
    const [hx, hy] = toPx(Number(startArr[0] || 0), Number(startArr[1] || 0));
    ctx.strokeStyle = '#F59E0B';
    ctx.fillStyle = 'rgba(245, 158, 11, 0.16)';
    ctx.lineWidth = 1.25;
    ctx.beginPath(); ctx.arc(hx, hy, 8, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
    ctx.fillStyle = '#F59E0B';
    ctx.font = '600 9px "IBM Plex Mono", monospace';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText('H', hx, hy + 0.5);

    // Waste detections
    const items = getLiveItems(st);
    items.forEach((it) => {
      const right = Number(it.x_m ?? it.right_m ?? 0);
      const fwd = Number(it.y_m ?? it.fwd_m ?? 0);
      const [ix, iy] = toPx(fwd, right);
      ctx.fillStyle = 'rgba(232, 93, 36, 0.85)';
      ctx.strokeStyle = '#F59E0B';
      ctx.lineWidth = 1;
      ctx.beginPath(); ctx.arc(ix, iy, 4.2, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
    });

    // Drone, MAIN +10 deg FOV cone, and net_ahead_m ray
    const nf = Number(drone?.nose_position?.[0] ?? startArr[0] ?? 0);
    const nr = Number(drone?.nose_position?.[1] ?? startArr[1] ?? 0);
    const yawDeg = Number(drone?.yaw_deg ?? 0);
    const yawRad = (yawDeg * Math.PI) / 180;
    const uf = Math.cos(yawRad);
    const ur = -Math.sin(yawRad);
    const netAhead = Number(drone?.net_ahead_m ?? 1.5);
    const rayLen = Math.max(0.15, Math.min(3.2, Number.isFinite(netAhead) ? netAhead : 1.5));

    const [dx, dy] = toPx(nf, nr);

    // FOV 70 deg cone
    const halfFov = (35 * Math.PI) / 180;
    const coneDist = Math.min(rayLen, 1.35);
    const lFwd = nf + Math.cos(yawRad + halfFov) * coneDist;
    const lRgt = nr - Math.sin(yawRad + halfFov) * coneDist;
    const rFwd = nf + Math.cos(yawRad - halfFov) * coneDist;
    const rRgt = nr - Math.sin(yawRad - halfFov) * coneDist;
    const [lx, ly] = toPx(lFwd, lRgt);
    const [rx, ry] = toPx(rFwd, rRgt);

    ctx.fillStyle = 'rgba(56, 189, 248, 0.11)';
    ctx.strokeStyle = 'rgba(56, 189, 248, 0.35)';
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(dx, dy);
    ctx.lineTo(lx, ly);
    ctx.lineTo(rx, ry);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    // Ray to cage net
    const [tx, ty] = toPx(nf + uf * rayLen, nr + ur * rayLen);
    ctx.strokeStyle = rayLen < 0.72 ? '#EF4444' : '#38BDF8';
    ctx.lineWidth = 1.4;
    ctx.setLineDash([3, 3]);
    ctx.beginPath(); ctx.moveTo(dx, dy); ctx.lineTo(tx, ty); ctx.stroke();
    ctx.setLineDash([]);
    ctx.fillStyle = rayLen < 0.72 ? '#EF4444' : '#38BDF8';
    ctx.fillRect(tx - 2.5, ty - 2.5, 5, 5);

    // Drone chevron
    ctx.save();
    ctx.translate(dx, dy);
    ctx.rotate(-yawRad);
    ctx.fillStyle = '#22C55E';
    ctx.strokeStyle = '#080B0E';
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(0, -10);
    ctx.lineTo(7, 8);
    ctx.lineTo(0, 4);
    ctx.lineTo(-7, 8);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
    ctx.restore();

    // Scale labels
    ctx.fillStyle = 'rgba(220, 228, 236, 0.52)';
    ctx.font = '500 9px "IBM Plex Mono", monospace';
    ctx.textAlign = 'left';
    ctx.fillText('КЛЕТКА ±1.50 М // FLU +FWD ↑', 8, 12);
    ctx.fillStyle = '#E85D24';
    ctx.fillText('ЗАЩИТА ±1.05 М', 8, S - 7);
    ctx.fillStyle = '#38BDF8';
    ctx.textAlign = 'right';
    ctx.fillText(`ЛУЧ: ${fmtNum(rayLen, 2)} М`, S - 8, S - 7);

    ctx.restore();
  }

  async function selectAndLoadRun(root, runId) {
    if (!runId) return;
    uiMemory.selectedRunId = runId;
    try {
      store?.selectRun?.(runId);
      const data = await Api.getRun?.(runId);
      if (data && data.run) {
        uiMemory.cachedRunPayloads[runId] = data;
        store?.patch?.({ selectedRunId: runId, selectedRunDetail: data });
      }
    } catch {
      // ignore
    }
    updateDom(root, store.state);
  }

  function updateDom(root, st) {
    if (!root) return;
    const d = getDrone(st);
    const v = getVision(st);

    const pos = d?.position;
    const nose = d?.nose_position;
    const vel = d?.velocity;
    const ori = d?.orientation;

    setText(root, '[data-bind="t-pos"]', Array.isArray(pos) ? `${fmtNum(pos[0], 2, true)}, ${fmtNum(pos[1], 2, true)}, ${fmtNum(pos[2], 2)}` : '—');
    setText(root, '[data-bind="t-nose"]', Array.isArray(nose) ? `${fmtNum(nose[0], 2, true)}, ${fmtNum(nose[1], 2, true)}, ${fmtNum(nose[2], 2)}` : '—');
    setText(root, '[data-bind="t-vel"]', Array.isArray(vel) ? `${fmtNum(vel[0], 2, true)}, ${fmtNum(vel[1], 2, true)}, ${fmtNum(vel[2], 2)}` : '—');
    setText(root, '[data-bind="t-rpy"]', Array.isArray(ori) ? `${fmtNum(ori[0], 1)}° / ${fmtNum(ori[1], 1)}° / ${fmtNum(ori[2], 1)}°` : '—');
    setText(
      root,
      '[data-bind="t-yaw"]',
      d?.yaw_deg !== undefined ? `${fmtNum(d.yaw_deg, 1, true)}° / ${fmtNum(d.yaw0_deg ?? 0, 1, true)}°` : '—'
    );
    setText(
      root,
      '[data-bind="t-batt"]',
      d?.battery_v !== undefined ? `${fmtNum(d.battery_v, 2)} В / ${fmtNum(d.battery_temp_c ?? 0, 1)} °C` : '—'
    );
    setText(
      root,
      '[data-bind="t-fps"]',
      `${fmtNum(v?.main_fps ?? d?.camera_fps ?? 0, 1)} / ${fmtNum(v?.opt_fps ?? d?.opt_camera_fps ?? 0, 1)}`
    );
    setText(
      root,
      '[data-bind="t-servo"]',
      d ? `${d.servo_ok ? 'OK' : 'IDLE'} · #${d.servo_holds ?? 0}` : '—'
    );

    const netEl = root.querySelector('[data-bind="net-ahead-pill"]');
    if (netEl) {
      const nm = Number(d?.net_ahead_m);
      netEl.textContent = Number.isFinite(nm) ? `ДО СЕТКИ: ${fmtNum(nm, 2)} М` : 'ДО СЕТКИ: — М';
      setTone(netEl, Number.isFinite(nm) && nm < 0.72 ? 'tone-crit' : 'tone-cyan');
    }

    drawGeofenceRadar(radarCanvas, st);

    // Logs terminal
    const logs = Array.isArray(d?.logs) ? d.logs : [];
    setText(root, '[data-bind="log-count"]', `${logs.length} СТРОК`);
    const logSig = logs.length ? `${logs.length}:${logs[logs.length - 1]}` : 'empty';
    if (logSig !== lastLogsSig) {
      lastLogsSig = logSig;
      const pre = root.querySelector('[data-role="drone-logs"]');
      if (pre) {
        const nearBottom = pre.scrollHeight - pre.scrollTop - pre.clientHeight < 36;
        pre.textContent = logs.length ? logs.join('\n') : '[ОЖИДАНИЕ ЛОГОВ БОРТА...]';
        if (nearBottom) pre.scrollTop = pre.scrollHeight;
      }
    }

    // Runs archive
    const runs = getRunsList(st);
    const runItems = [
      ...runs.map((r) => {
        const name = r.run || r.name || String(r);
        const frames = r.telemetry?.frames ?? r.frames ?? '';
        return { value: name, label: frames !== '' ? `${name} (${frames} кадр.)` : name };
      }),
      { value: 'DEMO_PREVIEW', label: 'DEMO_PREVIEW (ЭТАЛОН)' },
    ];
    const runSelect = root.querySelector('[data-input="run-select"]');
    const activeRunId = uiMemory.selectedRunId || runItems[0]?.value || 'DEMO_PREVIEW';
    syncSelectOptions(runSelect, runItems, activeRunId);

    const detail = getSelectedRunDetail(st);
    if (detail) {
      const ts = detail.telemetry_summary || {};
      setText(
        root,
        '[data-bind="run-summary"]',
        `RUN: ${detail.run} · КАДРОВ: ${ts.frames ?? 0} · STAGE: ${ts.stage || '—'} · МОДЕЛЬ: ${detail.model || '—'} · ОБЪЕКТОВ: ${(detail.items || []).length}`
      );
      const imgs = detail.images || {};
      const entries = Object.entries(imgs).filter(([k]) => ['mosaic', 'annotated_map', 'frame_001', 'opt_001'].includes(k));
      const tSig = `${detail.run}|${entries.map(([k, u]) => `${k}:${u}`).join(',')}`;
      if (tSig !== lastRunThumbsSig) {
        lastRunThumbsSig = tSig;
        const strip = root.querySelector('[data-role="run-thumbs"]');
        if (strip) {
          strip.innerHTML = entries.length
            ? entries.map(([k, url]) => `
                <a class="hp-thumb-card" href="${esc(url)}" target="_blank" rel="noopener">
                  <img src="${esc(url)}" alt="${esc(k)}" loading="lazy">
                  <span class="mono">${esc(k.toUpperCase())}</span>
                </a>
              `).join('')
            : '<span class="mono hp-subnote">ФАЙЛЫ КАДРОВ /files/&lt;run&gt;/... ОТСУТСТВУЮТ</span>';
        }
      }
    }
  }

  return {
    id: 'motors_rear',
    title: meta.title,
    code: meta.code,
    width: 504,
    height: 605,
    x: Math.max(24, (typeof window !== 'undefined' ? window.innerWidth : 1440) - 538),
    y: 66,
    renderContent(target) {
      const markup = html();
      if (target instanceof HTMLElement) target.innerHTML = markup;
      return markup;
    },
    onMount(arg1, arg2) {
      const { root, state } = resolveRootAndState(null, arg1, arg2);
      rootEl = root;
      lastLogsSig = '';
      lastRunThumbsSig = '';
      if (!root) return;
      radarCanvas = root.querySelector('[data-role="geofence-radar"]');

      const runSel = root.querySelector('[data-input="run-select"]');
      if (runSel) {
        runSel.addEventListener('change', () => selectAndLoadRun(root, runSel.value));
      }

      root.addEventListener('click', async (e) => {
        const actBtn = e.target.closest('[data-act]');
        if (!actBtn) return;
        const act = actBtn.getAttribute('data-act');
        if (act === 'refresh-runs') {
          store?.refreshRuns?.();
          const res = await Api.listRuns?.();
          if (res?.runs) {
            uiMemory.cachedRuns = res.runs;
            store?.patch?.({ runs: res.runs });
          }
          updateDom(root, store.state);
        } else if (act === 'load-run') {
          const val = root.querySelector('[data-input="run-select"]')?.value || 'DEMO_PREVIEW';
          await selectAndLoadRun(root, val);
        }
      });

      updateDom(root, state);
      store?.refreshRuns?.();
      Api.listRuns?.().then((res) => {
        if (res?.runs) {
          uiMemory.cachedRuns = res.runs;
          store?.patch?.({ runs: res.runs });
          const first = uiMemory.selectedRunId || res.runs[0]?.run || 'DEMO_PREVIEW';
          selectAndLoadRun(root, first);
        }
      }).catch(() => {});
    },
    onUpdate(arg1, arg2) {
      const { root, state } = resolveRootAndState(rootEl, arg1, arg2);
      updateDom(root, state);
    },
    onUnmount() {
      radarCanvas = null;
      rootEl = null;
    },
  };
}

/* ==========================================================================
   NODE 06 · RK3576 NPU — КАРТА МУСОРА И ОРТОФОТОПЛАН
   ========================================================================== */
function createRk3576CoreSpec() {
  const meta = PANEL_META.rk3576_core;
  let rootEl = null;
  let mapCanvas = null;
  let orthoImage = null;
  let orthoImageUrl = '';
  let liveMosaicImage = null;
  let liveMosaicSeq = -1;
  let lastCardsSig = '';
  let autoLoadStarted = false;

  async function loadRunDetail(root, runId) {
    if (!runId) return null;
    uiMemory.selectedRunId = runId;
    const data = await Api.getRun?.(runId);
    if (data?.run) {
      uiMemory.cachedRunPayloads[data.run] = data;
      store?.patch?.({ selectedRunId: data.run, selectedRunDetail: data, selectedRunData: data });
      return data;
    }
    return null;
  }

  function resolveExportUrl(prop, fallback) {
    const v = Api?.[prop];
    if (typeof v === 'function') return v.call(Api);
    if (typeof v === 'string' && v) return v;
    return fallback;
  }

  const html = () => `
    <div class="hud-panel" data-panel="rk3576_core">
      <div class="hp-toolbar">
        <div class="hp-seg-group">
          <button type="button" class="hp-seg ${!uiMemory.showArchiveMap ? 'is-active' : ''}" data-map-src="live">Сейчас</button>
          <button type="button" class="hp-seg ${uiMemory.showArchiveMap ? 'is-active' : ''}" data-map-src="archive">Сшитый снимок</button>
        </div>
        <span class="mono hp-cyan-val" data-bind="map-count-badge">Находок: 0</span>
      </div>

      <div class="hp-orthomap-stage">
        <canvas class="hp-orthomap-canvas" data-role="waste-map" width="420" height="420"></canvas>
      </div>

      <div class="hp-section">
        <div class="hp-sec-head">
          <span class="hp-sec-tag">06.A // ВЫЛЕТ, СШИВКА И ЭКСПОРТ КАРТЫ</span>
          <span class="mono hp-muted" data-bind="ortho-status">Снимки</span>
        </div>
        <div class="hp-inline-form" data-role="run-picker-bar">
          <select class="hp-select mono" data-input="batch-run"></select>
          <a class="hp-btn hp-btn-xs" data-role="open-survey-map" href="/map" target="_blank" rel="noopener">
            ${iconSvg('layers', 12)} <span>Веб-карта</span>
          </a>
        </div>
        <div class="hp-inline-form hp-mt-xs" data-role="batch-tools">
          <button type="button" class="hp-btn hp-btn-xs" data-act="stitch-run">${iconSvg('layers', 12)} <span>СШИТЬ МОЗАИКУ</span></button>
          <button type="button" class="hp-btn hp-btn-xs hp-btn-cyan" data-act="detect-run">${iconSvg('cpu', 12)} <span>ДЕТЕКЦИЯ YOLO</span></button>
        </div>
        <div class="hp-btn-row hp-mt-xs">
          <a class="hp-btn hp-btn-xs mono" data-role="geojson-link" href="${esc(resolveExportUrl('exportGeoJsonUrl', '/api/vision/export.geojson'))}" download="tsundere_live_map.geojson">
            ${iconSvg('download', 12)} <span>GEOJSON</span>
          </a>
          <a class="hp-btn hp-btn-xs mono" data-role="csv-link" href="${esc(resolveExportUrl('exportCsvUrl', '/api/vision/export.csv'))}" download="tsundere_live_map.csv">
            ${iconSvg('download', 12)} <span>CSV</span>
          </a>
          <a class="hp-btn hp-btn-xs" data-role="viewer3d-link" href="/3d">
            ${iconSvg('layers', 12)} <span>3D-сцена</span>
          </a>
          <button type="button" class="hp-btn hp-btn-xs" data-act="pin-now">${iconSvg('pin', 12)} <span>ФИКСАЦИЯ</span></button>
          <button type="button" class="hp-btn hp-btn-xs hp-btn-danger" data-act="clear-map">${iconSvg('trash', 12)} <span>Очистить карту</span></button>
        </div>
      </div>

      <div class="hp-section">
        <div class="hp-sec-head">
          <span class="hp-sec-tag">06.B // РЕЕСТР ДЕДУПЛИЦИРОВАННЫХ НАХОДОК (SPATIAL NMS 0.28 М)</span>
          <span class="mono hp-muted" data-bind="registry-sub">FLU METERS</span>
        </div>
        <div class="hp-det-registry" data-role="det-registry">
          <div class="hp-empty">Пока нет находок.</div>
        </div>
      </div>

      <div class="hp-section">
        <div class="hp-sec-head">
          <span class="hp-sec-tag">06.C // СТУДИЯ ДАТАСЕТА ИИ (ИЗВЛЕЧЕНИЕ КАДРОВ ОБУЧЕНИЯ)</span>
          <span class="mono hp-muted" data-bind="studio-status">LAPLACIAN + DIFF</span>
        </div>
        <div class="hp-form-grid">
          <label class="hp-field">
            <span>ВИДЕОФАЙЛ ВЫЛЕТА</span>
            <input type="text" class="hp-input mono" data-input="studio-video" placeholder="runs/flight.mp4">
          </label>
          <label class="hp-field">
            <span>КАТАЛОГ ВЫГРУЗКИ</span>
            <input type="text" class="hp-input mono" data-input="studio-out" value="datasets/raw_frames">
          </label>
          <label class="hp-field">
            <span>ШАГ КАДРОВ (STRIDE)</span>
            <input type="number" class="hp-input mono" data-input="studio-stride" min="1" max="120" value="10">
          </label>
          <label class="hp-field">
            <span>ПОРОГ РЕЗКОСТИ</span>
            <input type="number" class="hp-input mono" data-input="studio-sharp" min="10" max="1000" value="120">
          </label>
        </div>
        <button type="button" class="hp-btn hp-btn-xs hp-w-full hp-mt-xs" data-act="studio-extract">
          ${iconSvg('layers', 12)} <span>ИЗВЛЕЧЬ ЧЁТКИЕ КАДРЫ В ДАТАСЕТ</span>
        </button>
      </div>
    </div>
  `;

  function getActiveMapItems(st) {
    const detail = getSelectedRunDetail(st);
    if (uiMemory.showArchiveMap && detail && Array.isArray(detail.items)) {
      return detail.items;
    }
    const live = getLiveItems(st);
    if (live.length) return live;
    if (detail && Array.isArray(detail.items) && uiMemory.showArchiveMap) return detail.items;
    return live;
  }

  function ensureOrthoTexture(detail, st, onReady) {
    // 1. В режиме «Сейчас» подгружаем живой сшитый снимок, если дрон уже снял кадры пола
    const vision = getVision(st);
    const liveFrames = Number(vision?.live_mosaic_frames || 0);
    if (!uiMemory.showArchiveMap && vision?.has_live_mosaic && liveFrames > 0) {
      if (liveFrames !== liveMosaicSeq) {
        liveMosaicSeq = liveFrames;
        const img = new Image();
        img.onload = () => {
          liveMosaicImage = img;
          onReady?.();
        };
        img.src = `/api/vision/live_mosaic.jpg?f=${liveFrames}&t=${Date.now()}`;
      }
      return;
    }

    // 2. Для сшитого снимка предпочитаем чистый mosaic.jpg (маркеры рисуем сверху интерактивно!)
    const url = detail?.images?.mosaic || detail?.images?.floor_mosaic || detail?.images?.annotated_map || '';
    if (!url) {
      orthoImage = null;
      orthoImageUrl = '';
      return;
    }
    if (url === orthoImageUrl) return;
    orthoImageUrl = url;
    const img = new Image();
    img.onload = () => {
      if (orthoImageUrl === url) {
        orthoImage = img;
        onReady?.();
      }
    };
    img.onerror = () => {
      if (orthoImageUrl === url) orthoImage = null;
    };
    img.src = `${url}${url.includes('?') ? '&' : '?'}t=${Date.now()}`;
  }

  function drawWasteMap(canvas, st, items) {
    if (!canvas) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const S = 420;
    if (canvas.width !== S * dpr) {
      canvas.width = S * dpr;
      canvas.height = S * dpr;
    }
    const ctx = canvas.getContext('2d');
    ctx.save();
    ctx.scale(dpr, dpr);

    const pad = 18;
    const span = S - pad * 2;
    const toPx = (xRight, yFwd) => [
      pad + ((xRight + 1.5) / 3.0) * span,
      pad + ((1.5 - yFwd) / 3.0) * span,
    ];

    ctx.fillStyle = '#d9d6cf';
    ctx.fillRect(0, 0, S, S);

    // Draw real stitched floor orthophoto at full clarity (live mosaic in flight, or archive orthophoto)
    const activeImg = (!uiMemory.showArchiveMap && liveMosaicImage && liveMosaicImage.complete && liveMosaicImage.naturalWidth > 0)
      ? liveMosaicImage
      : (orthoImage && orthoImage.complete && orthoImage.naturalWidth > 0 ? orthoImage : null);
    if (activeImg) {
      ctx.save();
      ctx.globalAlpha = 0.96;
      ctx.drawImage(activeImg, pad, pad, span, span);
      ctx.restore();
    }

    // Precision 0.5m tactical grid
    for (let g = -1.5; g <= 1.501; g += 0.5) {
      ctx.strokeStyle = Math.abs(g) < 1e-5 ? 'rgba(255, 255, 255, 0.34)' : 'rgba(255, 255, 255, 0.16)';
      ctx.lineWidth = 1;
      const [x0, y0] = toPx(g, -1.5);
      const [x1, y1] = toPx(g, 1.5);
      ctx.beginPath(); ctx.moveTo(x0, y0); ctx.lineTo(x1, y1); ctx.stroke();
      const [xa, ya] = toPx(-1.5, g);
      const [xb, yb] = toPx(1.5, g);
      ctx.beginPath(); ctx.moveTo(xa, ya); ctx.lineTo(xb, yb); ctx.stroke();
    }

    // Outer 3.0 x 3.0 m boundary
    ctx.strokeStyle = 'rgba(48, 46, 42, 0.55)';
    ctx.lineWidth = 1.5;
    ctx.strokeRect(pad, pad, span, span);

    // Spatial NMS radius scale (0.24 m in pixels)
    const nmsPx = (0.22 / 3.0) * span;

    items.forEach((it, idx) => {
      const x = Number(it.x_m ?? it.right_m ?? 0);
      const y = Number(it.y_m ?? it.fwd_m ?? 0);
      const [px, py] = toPx(x, y);
      const isHi = idx === uiMemory.highlightedDetectionIdx;
      const clsKey = String(it.class || it.class_name || 'trash').toLowerCase();
      const fc = FRACTION_COLORS_2D[clsKey] || {
        stroke: 'rgba(232, 93, 36, 0.92)',
        fill: 'rgba(232, 93, 36, 0.12)',
        dot: '#ffd000',
      };

      ctx.strokeStyle = isHi ? '#ff5a1f' : fc.stroke;
      ctx.fillStyle = isHi ? 'rgba(255, 90, 31, 0.28)' : fc.fill;
      ctx.lineWidth = isHi ? 2.2 : 1.5;
      ctx.beginPath();
      ctx.arc(px, py, nmsPx * 0.72, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();

      ctx.fillStyle = isHi ? '#ffffff' : fc.dot;
      ctx.beginPath();
      ctx.arc(px, py, 3.6, 0, Math.PI * 2);
      ctx.fill();

      const cls = (CLASS_LABELS_RU[clsKey] || clsKey.toUpperCase());
      const confPct = Math.round(Number(it.conf ?? it.confidence ?? 0) * 100);
      const lbl = `#${String(idx + 1).padStart(2, '0')} ${cls} ${confPct}%`;
      ctx.font = '600 10px "IBM Plex Mono", monospace';
      const tw = ctx.measureText(lbl).width;
      const lx = Math.min(S - pad - tw - 8, Math.max(pad + 2, px + 7));
      const ly = Math.max(pad + 14, py - 8);
      ctx.fillStyle = 'rgba(22, 24, 28, 0.84)';
      ctx.fillRect(lx - 3, ly - 10, tw + 6, 13);
      ctx.fillStyle = '#f6f5f0';
      ctx.textAlign = 'left';
      ctx.fillText(lbl, lx, ly);
    });

    // Live drone overlay with yaw heading arrow
    const drone = getDrone(st);
    if (!uiMemory.showArchiveMap && drone?.nose_position) {
      const df = Number(drone.nose_position[0] || 0);
      const dr = Number(drone.nose_position[1] || 0);
      const yawRad = (Number(drone.yaw_deg || 0) * Math.PI) / 180;
      const [dx, dy] = toPx(dr, df);
      ctx.save();
      ctx.translate(dx, dy);
      ctx.rotate(-yawRad);
      ctx.fillStyle = '#22c55e';
      ctx.strokeStyle = '#0f172a';
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.moveTo(0, -10);
      ctx.lineTo(7, 7);
      ctx.lineTo(0, 3);
      ctx.lineTo(-7, 7);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      ctx.restore();
    }

    ctx.restore();
  }

  function renderDetectionCards(root, items) {
    const box = root.querySelector('[data-role="det-registry"]');
    if (!box) return;
    const sig = JSON.stringify([
      uiMemory.highlightedDetectionIdx,
      items.map((it) => [it.id, it.class || it.class_name, it.x_m ?? it.right_m, it.y_m ?? it.fwd_m, it.conf ?? it.confidence, it.observations, it.crop_url || it.crop_icon]),
    ]);
    if (sig === lastCardsSig) return;
    lastCardsSig = sig;

    if (!items.length) {
      box.innerHTML = '<div class="hp-empty">Пока нет находок.</div>';
      return;
    }

    box.innerHTML = items.map((it, idx) => {
      const rawCls = String(it.class || it.class_name || 'waste').toLowerCase();
      const ruLabel = CLASS_LABELS_RU[rawCls] || rawCls.toUpperCase();
      const confPct = Math.round(Number(it.conf ?? it.confidence ?? 0) * 100);
      const x = Number(it.x_m ?? it.right_m ?? 0);
      const y = Number(it.y_m ?? it.fwd_m ?? 0);
      const cam = String(it.camera || it.source || 'opt').toUpperCase();
      const obs = Number(it.observations || 1);
      const crop = String(it.crop_url || it.crop_icon || '').trim();
      const isHi = idx === uiMemory.highlightedDetectionIdx;

      return `
        <div class="hp-det-card ${isHi ? 'is-active' : ''}" data-det-idx="${idx}">
          <div class="hp-det-crop">
            ${crop
              ? `<img src="${esc(crop)}" alt="${esc(rawCls)}" loading="lazy">`
              : `<div class="hp-det-crop-placeholder mono">#${String(idx + 1).padStart(2, '0')}</div>`}
          </div>
          <div class="hp-det-info">
            <div class="hp-row-between">
              <span class="hp-det-title">${esc(ruLabel)} <em class="mono">[${esc(rawCls)}]</em></span>
              <span class="hp-mini-tag tag-orange mono">${confPct}%</span>
            </div>
            <div class="hp-det-coords mono">
              <span>X: ${fmtNum(x, 2, true)} м</span>
              <span>Y: ${fmtNum(y, 2, true)} м</span>
              <span>CAM: ${esc(cam)}</span>
              <span>OBS: ${obs}</span>
            </div>
          </div>
        </div>
      `;
    }).join('');
  }

  function updateDom(root, st) {
    if (!root) return;
    const runs = getRunsList(st);
    const runOpts = [
      ...runs.map((r) => {
        const name = r.run || r.name || String(r);
        const tag = r.has_mosaic ? ` [СШИТ · ${r.items_count ?? 0}]` : '';
        return { value: name, label: `${name}${tag}` };
      }),
      { value: 'DEMO_PREVIEW', label: 'Пример карты' },
    ];
    const runSel = root.querySelector('[data-input="batch-run"]');
    const activeRun = uiMemory.selectedRunId || runOpts[0]?.value || 'DEMO_PREVIEW';
    syncSelectOptions(runSel, runOpts, activeRun);

    const mapLink = root.querySelector('[data-role="open-survey-map"]');
    if (mapLink) {
      mapLink.href = activeRun && activeRun !== 'DEMO_PREVIEW'
        ? `/map?run=${encodeURIComponent(activeRun)}`
        : '/map';
    }

    const detail = getSelectedRunDetail(st);
    ensureOrthoTexture(detail, st, () => drawWasteMap(mapCanvas, store.state, getActiveMapItems(store.state)));

    const items = getActiveMapItems(st);
    setText(root, '[data-bind="map-count-badge"]', `Находок: ${items.length}`);
    const registry = root.querySelector('[data-role="det-registry"]')?.closest('.hp-section');
    registry?.classList.toggle('is-empty-registry', items.length === 0);
    setText(
      root,
      '[data-bind="ortho-status"]',
      detail?.images?.mosaic ? 'Сшитый ортофотоплан' : 'Нет снимков'
    );

    root.querySelectorAll('[data-map-src]').forEach((b) => {
      const isArch = b.getAttribute('data-map-src') === 'archive';
      b.classList.toggle('is-active', isArch === uiMemory.showArchiveMap);
    });

    drawWasteMap(mapCanvas, st, items);
    renderDetectionCards(root, items);
  }

  return {
    id: 'rk3576_core',
    title: meta.title,
    code: meta.code,
    width: 536,
    height: 612,
    x: Math.max(24, (typeof window !== 'undefined' ? window.innerWidth : 1440) - 562),
    y: 60,
    renderContent(target) {
      const markup = html();
      if (target instanceof HTMLElement) target.innerHTML = markup;
      return markup;
    },
    onMount(arg1, arg2) {
      const { root, state } = resolveRootAndState(null, arg1, arg2);
      rootEl = root;
      lastCardsSig = '';
      if (!root) return;
      mapCanvas = root.querySelector('[data-role="waste-map"]');

      const batchSel = root.querySelector('[data-input="batch-run"]');
      if (batchSel) {
        batchSel.addEventListener('change', async () => {
          uiMemory.showArchiveMap = true;
          orthoImageUrl = '';
          await loadRunDetail(root, batchSel.value);
          updateDom(root, store.state);
        });
      }

      if (mapCanvas) {
        mapCanvas.addEventListener('click', (e) => {
          const items = getActiveMapItems(store.state);
          if (!items.length) return;
          const rect = mapCanvas.getBoundingClientRect();
          const px = ((e.clientX - rect.left) / rect.width) * 420;
          const py = ((e.clientY - rect.top) / rect.height) * 420;
          const pad = 18;
          const span = 420 - pad * 2;
          const wx = ((px - pad) / span) * 3.0 - 1.5;
          const wy = 1.5 - ((py - pad) / span) * 3.0;
          let bestIdx = -1;
          let bestD = 0.32;
          items.forEach((it, idx) => {
            const x = Number(it.x_m ?? it.right_m ?? 0);
            const y = Number(it.y_m ?? it.fwd_m ?? 0);
            const d = Math.hypot(x - wx, y - wy);
            if (d < bestD) {
              bestD = d;
              bestIdx = idx;
            }
          });
          uiMemory.highlightedDetectionIdx = bestIdx;
          updateDom(root, store.state);
        });
      }

      root.addEventListener('click', async (e) => {
        const srcBtn = e.target.closest('[data-map-src]');
        if (srcBtn) {
          uiMemory.showArchiveMap = srcBtn.getAttribute('data-map-src') === 'archive';
          updateDom(root, store.state);
          return;
        }

        const detCard = e.target.closest('[data-det-idx]');
        if (detCard) {
          const idx = Number(detCard.getAttribute('data-det-idx'));
          uiMemory.highlightedDetectionIdx = uiMemory.highlightedDetectionIdx === idx ? -1 : idx;
          updateDom(root, store.state);
          return;
        }

        const actBtn = e.target.closest('[data-act]');
        if (!actBtn) return;
        const act = actBtn.getAttribute('data-act');
        const runId = root.querySelector('[data-input="batch-run"]')?.value || uiMemory.selectedRunId;

        if (act === 'stitch-run') {
          if (!runId || runId === 'DEMO_PREVIEW') {
            notify('Выберите реальный записанный вылет для сшивки SIFT+RANSAC', 'warn');
            return;
          }
          actBtn.disabled = true;
          setText(root, '[data-bind="ortho-status"]', 'СШИВКА МОЗАИКИ...');
          try {
            const res = await invokeApi('stitchRun', [runId], { run: runId });
            if (res?.ok) {
              orthoImageUrl = '';
              const fresh = await Api.getRun?.(runId);
              if (fresh?.run) {
                uiMemory.cachedRunPayloads[runId] = fresh;
                store?.patch?.({ selectedRunDetail: fresh });
              }
              uiMemory.showArchiveMap = true;
              notify(`Ортофотоплан ${runId} сшит`, 'ok');
            } else {
              notify(res?.error || 'Ошибка сшивки мозаики', 'error');
            }
          } finally {
            actBtn.disabled = false;
            updateDom(root, store.state);
          }
        } else if (act === 'detect-run') {
          if (!runId || runId === 'DEMO_PREVIEW') {
            notify('Выберите записанный вылет для пакетной детекции YOLO26', 'warn');
            return;
          }
          const v = getVision(store.state);
          const opts = {
            weights: v?.yolo_weights || 'yolo26x.pt',
            device: v?.yolo_device || 'auto',
            conf: v?.yolo_conf ?? 0.30,
          };
          actBtn.disabled = true;
          setText(root, '[data-bind="ortho-status"]', 'ИНФЕРЕНС YOLO26...');
          try {
            const res = await invokeApi('detectRun', [runId, opts], { run: runId, ...opts });
            if (res?.ok) {
              orthoImageUrl = '';
              const fresh = await Api.getRun?.(runId);
              if (fresh?.run) {
                uiMemory.cachedRunPayloads[runId] = fresh;
                store?.patch?.({ selectedRunDetail: fresh });
              }
              uiMemory.showArchiveMap = true;
              notify(`Пакетная детекция ${runId} завершена`, 'ok');
            } else {
              notify(res?.error || 'Ошибка пакетной детекции', 'error');
            }
          } finally {
            actBtn.disabled = false;
            updateDom(root, store.state);
          }
        } else if (act === 'pin-now') {
          const res = await Api.pinDetection?.('auto');
          notify(res?.ok !== false ? 'Объекты зафиксированы в живую карту' : (res?.error || 'В кадре нет детекций'), res?.ok !== false ? 'ok' : 'warn');
        } else if (act === 'clear-map') {
          await Api.clearMap?.();
          uiMemory.highlightedDetectionIdx = -1;
          notify('Живая сессия карты очищена', 'info');
        } else if (act === 'studio-extract') {
          const video = root.querySelector('[data-input="studio-video"]')?.value?.trim() || '';
          const out = root.querySelector('[data-input="studio-out"]')?.value?.trim() || 'datasets/raw_frames';
          const stride = Number(root.querySelector('[data-input="studio-stride"]')?.value || 10);
          const min_sharpness = Number(root.querySelector('[data-input="studio-sharp"]')?.value || 120);
          if (!video) {
            notify('Укажите путь к видеофайлу вылета (например runs/flight.mp4)', 'warn');
            return;
          }
          actBtn.disabled = true;
          setText(root, '[data-bind="studio-status"]', 'ИЗВЛЕЧЕНИЕ...');
          try {
            const res = await Api.extractDatasetFrames?.({ video, out, stride, min_sharpness, min_diff: 12.0 });
            if (res && res.ok !== false) {
              const saved = res.saved ?? res.count ?? 0;
              setText(root, '[data-bind="studio-status"]', `СОХРАНЕНО: ${saved}`);
              notify(`Датасет обновлён: сохранено ${saved} чётких кадров в ${out}`, 'ok');
            } else {
              setText(root, '[data-bind="studio-status"]', 'ОШИБКА');
              notify(res?.error || 'Не удалось извлечь кадры из видео', 'error');
            }
          } finally {
            actBtn.disabled = false;
          }
        }
      });

      updateDom(root, state);
      if (!autoLoadStarted) {
        autoLoadStarted = true;
        Api.listRuns?.().then(async (res) => {
          const runs = Array.isArray(res?.runs) ? res.runs : [];
          if (runs.length) {
            uiMemory.cachedRuns = runs;
            store?.patch?.({ runs });
            const best =
              runs.find((r) => r.run === uiMemory.selectedRunId && r.has_mosaic) ||
              runs.find((r) => r.run === 'team_full_cage_2026' && r.has_mosaic) ||
              runs.find((r) => r.run === '20261205_003834_385478' && r.has_mosaic) ||
              runs.find((r) => r.has_mosaic && Number(r.items_count || 0) > 0) ||
              runs.find((r) => r.has_mosaic) ||
              runs[0];
            if (best?.run) {
              const liveNow = getLiveItems(store.state);
              const vNow = getVision(store.state);
              if (!liveNow.length && !vNow?.has_live_mosaic) {
                uiMemory.showArchiveMap = true;
              }
              await loadRunDetail(root, best.run);
              if (rootEl) updateDom(rootEl, store.state);
            }
          }
        }).catch(() => {});
      }
    },
    onUpdate(arg1, arg2) {
      const { root, state } = resolveRootAndState(rootEl, arg1, arg2);
      updateDom(root, state);
    },
    onUnmount() {
      mapCanvas = null;
      rootEl = null;
    },
  };
}

/* ==========================================================================
   DIEGETIC HOVER QUICK-CARD FACTORY: renderHoverCard(id, containerEl, st, ctx)
   Appears immediately when hovering physical 3D drone nodes before clicking!
   ========================================================================== */
export function renderHoverCard(id, containerEl, initialState, ctx = {}) {
  if (!(containerEl instanceof HTMLElement) || !PANEL_META[id]) return () => {};
  const meta = PANEL_META[id];
  const sceneCtrl = ctx.sceneController || null;
  const openFull = () => {
    if (typeof ctx.onOpenFull === 'function') {
      ctx.onOpenFull(id);
    } else {
      containerEl.dispatchEvent(new CustomEvent('hud:open-node', { detail: { id }, bubbles: true }));
    }
  };

  let streamImg = null;
  let radarMini = null;
  let unsubStore = null;
  let disposed = false;

  if (id === 'power_link') {
    containerEl.innerHTML = `
      <div class="hc-wrap" data-hc="power_link">
        <div class="hc-head">
          <div>
            <div class="hc-code">${esc(meta.code)}</div>
            <div class="hc-title">${esc(meta.title)}</div>
          </div>
          <span class="hp-badge mono" data-hc-bind="mode">STANDBY</span>
        </div>
        <div class="hc-grid">
          <div class="hc-cell"><span class="k">СЕТЬ WI-FI</span><span class="v" data-hc-bind="ssid">—</span></div>
          <div class="hc-cell"><span class="k">АКБ 2S LI-ION</span><span class="v" data-hc-bind="batt">—</span></div>
        </div>
        <div class="hc-actions">
          <button type="button" class="hp-btn hp-btn-xs hp-btn-cyan" data-hc-act="toggle-sim">${iconSvg('sim', 11)} <span data-hc-bind="sim-btn">3D СИМУЛЯТОР</span></button>
          <button type="button" class="hp-btn hp-btn-xs" data-hc-act="scan-wifi">${iconSvg('wifi', 11)} <span>СКАН WI-FI</span></button>
          <button type="button" class="hp-btn hp-btn-xs" data-hc-act="reconnect">${iconSvg('link', 11)} <span>10.42.0.1</span></button>
        </div>
        <button type="button" class="hp-btn hp-btn-xs hp-btn-accent hc-open-btn" data-hc-act="open-full" data-action="open-panel">
          <span>Панель связи</span><span>↗</span>
        </button>
      </div>
    `;
  } else if (id === 'cam_main') {
    containerEl.innerHTML = `
      <div class="hc-wrap" data-hc="cam_main">
        <div class="hc-head">
          <div>
            <div class="hc-code">${esc(meta.code)}</div>
            <div class="hc-title">Курсовая камера</div>
          </div>
          <span class="hp-badge tone-orange mono" data-hc-bind="gimbal">+10°</span>
        </div>
        <div class="hc-stream-box">
          <img data-hc-role="stream-main" alt="Поток курсовой камеры OV13B10">
          <span class="hc-stream-tag">LIVE /STREAM/MAIN · OV13B10</span>
          <span class="hc-stream-metric" data-hc-bind="fps">0.0 FPS</span>
        </div>
        <div class="hc-actions">
          <button type="button" class="hp-btn hp-btn-xs" data-hc-gimbal="10">+10° КУРС</button>
          <button type="button" class="hp-btn hp-btn-xs" data-hc-gimbal="-30">-30°</button>
          <button type="button" class="hp-btn hp-btn-xs" data-hc-gimbal="-60">-60°</button>
          <button type="button" class="hp-btn hp-btn-xs" data-hc-gimbal="-80">-80° ПОЛ</button>
        </div>
        <button type="button" class="hp-btn hp-btn-xs hp-btn-accent hc-open-btn" data-hc-act="open-full" data-action="open-panel">
          <span>РАЗВЕРНУТЬ КАМЕРУ И СЕРВОПОДВЕС</span><span>↗</span>
        </button>
      </div>
    `;
    streamImg = containerEl.querySelector('[data-hc-role="stream-main"]');
    if (streamImg) Api.attachMjpegStream(streamImg, 'main');
  } else if (id === 'cam_opt') {
    containerEl.innerHTML = `
      <div class="hc-wrap" data-hc="cam_opt">
        <div class="hc-head">
          <div>
            <div class="hc-code">${esc(meta.code)}</div>
            <div class="hc-title">Надир −90°</div>
          </div>
          <span class="hp-badge tone-cyan mono" data-hc-bind="tof">TOF: 0.00 М</span>
        </div>
        <div class="hc-stream-box">
          <img data-hc-role="stream-opt" alt="Поток нижней камеры OV9281 -90°">
          <span class="hc-stream-tag">LIVE /STREAM/OPT · OV9281 −90°</span>
          <span class="hc-stream-metric" data-hc-bind="opt-fps">OPT: --</span>
        </div>
        <div class="hc-actions">
          <button type="button" class="hp-btn hp-btn-xs hp-btn-cyan" data-hc-act="pin-opt">${iconSvg('pin', 11)} <span>ЗАФИКСИРОВАТЬ МУСОР</span></button>
        </div>
        <button type="button" class="hp-btn hp-btn-xs hp-btn-accent hc-open-btn" data-hc-act="open-full" data-action="open-panel">
          <span>РАЗВЕРНУТЬ КАМЕРУ OPT И КАЛИБРОВКУ</span><span>↗</span>
        </button>
      </div>
    `;
    streamImg = containerEl.querySelector('[data-hc-role="stream-opt"]');
    if (streamImg) Api.attachMjpegStream(streamImg, 'opt');
  } else if (id === 'motors_front') {
    containerEl.innerHTML = `
      <div class="hc-wrap" data-hc="motors_front">
        <div class="hc-head">
          <div>
            <div class="hc-code">${esc(meta.code)}</div>
            <div class="hc-title">Поиск мусора</div>
          </div>
          <span class="hp-badge mono" data-hc-bind="pf">CHECK</span>
        </div>
        <div class="hc-grid">
          <div class="hc-cell"><span class="k">СТАТУС БОРТА</span><span class="v" data-hc-bind="fly">ON_LAND</span></div>
          <div class="hc-cell"><span class="k">МАРШРУТ FLU</span><span class="v" data-hc-bind="route">6 ЗОН · 1.35 М</span></div>
        </div>
        <div class="hc-actions">
          <button type="button" class="hp-btn hp-btn-xs hp-btn-accent" data-hc-act="start-mission">${iconSvg('play', 11)} <span>СТАРТ МИССИИ</span></button>
          <button type="button" class="hp-btn hp-btn-xs hp-btn-cyan" data-hc-act="takeoff">${iconSvg('takeoff', 11)} <span>ВЗЛЁТ</span></button>
          <button type="button" class="hp-btn hp-btn-xs hp-btn-danger" data-hc-act="soft-land">${iconSvg('land', 11)} <span>ПОСАДКА</span></button>
        </div>
        <button type="button" class="hp-btn hp-btn-xs hc-open-btn" data-hc-act="open-full" data-action="open-panel">
          <span>ОТКРЫТЬ 9 СЕКТОРОВ, D-PAD И YOLO26</span><span>↗</span>
        </button>
      </div>
    `;
  } else if (id === 'motors_rear') {
    containerEl.innerHTML = `
      <div class="hc-wrap" data-hc="motors_rear">
        <div class="hc-head">
          <div>
            <div class="hc-code">${esc(meta.code)}</div>
            <div class="hc-title">Телеметрия полёта</div>
          </div>
          <span class="hp-badge tone-cyan mono" data-hc-bind="net">СЕТКА: — М</span>
        </div>
        <div style="display:grid;grid-template-columns:96px 1fr;gap:7px;align-items:center;">
          <canvas data-hc-role="mini-radar" width="96" height="96" style="width:96px;height:96px;background:#080B10;border:1px solid var(--line-2);display:block;"></canvas>
          <div class="hc-grid" style="grid-template-columns:1fr;">
            <div class="hc-cell"><span class="k">FLU КООРД. (М)</span><span class="v" data-hc-bind="nose">0.00, 0.00, 0.00</span></div>
            <div class="hc-cell"><span class="k">КРЕН / ТАНГАЖ / КУРС</span><span class="v" data-hc-bind="rpy">0° / 0° / 0°</span></div>
          </div>
        </div>
        <button type="button" class="hp-btn hp-btn-xs hp-btn-accent hc-open-btn" data-hc-act="open-full" data-action="open-panel">
          <span>ОТКРЫТЬ 6-DOF ТЕЛЕМЕТРИЮ И АРХИВ</span><span>↗</span>
        </button>
      </div>
    `;
    radarMini = containerEl.querySelector('[data-hc-role="mini-radar"]');
  } else if (id === 'rk3576_core') {
    const geoHref = '/api/vision/export.geojson';
    containerEl.innerHTML = `
      <div class="hc-wrap" data-hc="rk3576_core">
        <div class="hc-head">
          <div>
            <div class="hc-code">${esc(meta.code)}</div>
            <div class="hc-title">Карта находок</div>
          </div>
          <span class="hp-badge tone-orange mono" data-hc-bind="count">0 ОБЪЕКТОВ</span>
        </div>
        <div class="hc-grid">
          <div class="hc-cell"><span class="k">ДЕТЕКТОР ИИ</span><span class="v" data-hc-bind="model">YOLO26</span></div>
          <div class="hc-cell"><span class="k">ПОСЛЕДНЯЯ ФРАКЦИЯ</span><span class="v" data-hc-bind="latest">ОЖИДАНИЕ</span></div>
        </div>
        <div class="hc-actions">
          <a class="hp-btn hp-btn-xs hp-btn-cyan mono" href="${geoHref}" download="tsundere_live_map.geojson">${iconSvg('download', 11)} <span>GEOJSON</span></a>
          <button type="button" class="hp-btn hp-btn-xs" data-hc-act="pin-opt">${iconSvg('pin', 11)} <span>ФИКСАЦИЯ</span></button>
        </div>
        <button type="button" class="hp-btn hp-btn-xs hp-btn-accent hc-open-btn" data-hc-act="open-full" data-action="open-panel">
          <span>ОТКРЫТЬ ОРТОФОТОПЛАН И РЕЕСТР</span><span>↗</span>
        </button>
      </div>
    `;
  }

  function updateCard(st) {
    if (disposed || !containerEl.isConnected) return;
    const d = getDrone(st);
    const v = getVision(st);
    const pf = getPreflight(st);
    const isSim = getSimEnabled(st);

    if (id === 'power_link') {
      const modeStr = isSim ? '3D SIM' : String(getMode(st)).toUpperCase();
      setText(containerEl, '[data-hc-bind="mode"]', modeStr);
      const wifi = getWifiInfo(st);
      setText(containerEl, '[data-hc-bind="ssid"]', wifi?.ssid || (isSim ? 'SIM_VIRTUAL' : 'НЕ ПОДКЛЮЧЕН'));
      setText(
        containerEl,
        '[data-hc-bind="batt"]',
        d?.battery_v ? `${fmtNum(d.battery_v, 2)} В` : '—'
      );
      setText(containerEl, '[data-hc-bind="sim-btn"]', isSim ? 'СИМ: ВКЛ' : '3D СИМУЛЯТОР');
    } else if (id === 'cam_main') {
      const g = Number(d?.gimbal_deg ?? 10);
      setText(containerEl, '[data-hc-bind="gimbal"]', `${g >= 0 ? '+' : ''}${Math.round(g)}°`);
      setText(
        containerEl,
        '[data-hc-bind="fps"]',
        `${fmtNum(v?.main_fps ?? d?.camera_fps ?? 0, 1)} FPS`
      );
    } else if (id === 'cam_opt') {
      const dist = Number(d?.dist_m ?? d?.position?.[2] ?? 0);
      setText(containerEl, '[data-hc-bind="tof"]', `TOF: ${fmtNum(dist, 2)} М`);
      setText(
        containerEl,
        '[data-hc-bind="opt-fps"]',
        `OPT ${d?.nav_status || 'OK'} · ${fmtNum(v?.opt_fps ?? d?.opt_camera_fps ?? 0, 1)} FPS`
      );
    } else if (id === 'motors_front') {
      setText(containerEl, '[data-hc-bind="pf"]', pf?.ready_to_fly ? 'READY' : 'WAIT');
      setText(containerEl, '[data-hc-bind="fly"]', d?.fly_state || 'ON_LAND');
      setText(
        containerEl,
        '[data-hc-bind="route"]',
        `${uiMemory.selectedSectors.length} ЗОН · ${fmtNum(uiMemory.missionAlt, 2)} М`
      );
    } else if (id === 'motors_rear') {
      const nm = Number(d?.net_ahead_m);
      setText(containerEl, '[data-hc-bind="net"]', Number.isFinite(nm) ? `СЕТКА: ${fmtNum(nm, 2)} М` : 'СЕТКА: — М');
      const np = d?.nose_position;
      setText(
        containerEl,
        '[data-hc-bind="nose"]',
        Array.isArray(np) ? `${fmtNum(np[0], 2, true)}, ${fmtNum(np[1], 2, true)}, ${fmtNum(np[2], 2)}` : '0.00, 0.00, 0.00'
      );
      const ori = d?.orientation;
      setText(
        containerEl,
        '[data-hc-bind="rpy"]',
        Array.isArray(ori) ? `${fmtNum(ori[0], 0)}° / ${fmtNum(ori[1], 0)}° / ${fmtNum(d?.yaw_deg ?? ori[2], 0)}°` : '0° / 0° / 0°'
      );
      if (radarMini) {
        const c = radarMini.getContext('2d');
        c.fillStyle = '#080B10';
        c.fillRect(0, 0, 96, 96);
        c.strokeStyle = 'rgba(220,228,236,0.28)';
        c.strokeRect(8, 8, 80, 80);
        c.strokeStyle = 'rgba(232,93,36,0.6)';
        c.setLineDash([3, 3]);
        c.strokeRect(20, 20, 56, 56);
        c.setLineDash([]);
        const fx = Array.isArray(np) ? Number(np[1] || 0) : 0;
        const fy = Array.isArray(np) ? Number(np[0] || 0) : 0;
        const px = 48 + (fx / 1.5) * 40;
        const py = 48 - (fy / 1.5) * 40;
        c.fillStyle = '#22C55E';
        c.beginPath();
        c.arc(px, py, 4, 0, Math.PI * 2);
        c.fill();
      }
    } else if (id === 'rk3576_core') {
      const items = getLiveItems(st);
      setText(containerEl, '[data-hc-bind="count"]', `${items.length} ОБЪЕКТОВ`);
      const wName = String(v?.yolo_weights || 'YOLO26').split('/').pop().replace('_int8_openvino_model', ' INT8');
      setText(containerEl, '[data-hc-bind="model"]', wName);
      if (items.length) {
        const last = items[items.length - 1];
        const cls = String(last.class || last.class_name || 'waste').toUpperCase();
        setText(containerEl, '[data-hc-bind="latest"]', `${cls} (${fmtNum(last.x_m ?? 0, 2, true)}, ${fmtNum(last.y_m ?? 0, 2, true)})`);
      } else {
        setText(containerEl, '[data-hc-bind="latest"]', 'КАРТА ЧИСТА');
      }
    }
  }

  const onClick = async (e) => {
    const gBtn = e.target.closest('[data-hc-gimbal]');
    if (gBtn) {
      e.stopPropagation();
      const deg = Number(gBtn.getAttribute('data-hc-gimbal'));
      sceneCtrl?.setGimbalAngle?.(deg);
      await Api.setGimbal(deg);
      store.refreshState();
      return;
    }
    const actBtn = e.target.closest('[data-hc-act]');
    if (!actBtn) return;
    const act = actBtn.getAttribute('data-hc-act');
    if (act === 'open-full') {
      e.stopPropagation();
      openFull();
    } else if (act === 'toggle-sim') {
      e.stopPropagation();
      const next = !getSimEnabled(store.state);
      await Api.toggleSim(next);
      Api.refreshAllStreams();
      await store.refreshState();
    } else if (act === 'scan-wifi') {
      e.stopPropagation();
      notify('Сканирование сетей PMINI2-*...', 'info');
      await store.refreshWifi(true);
    } else if (act === 'reconnect') {
      e.stopPropagation();
      notify('Рукопожатие с бортом 10.42.0.1:8866...', 'info');
      await Api.quickReconnect?.();
      await store.refreshState();
    } else if (act === 'pin-opt') {
      e.stopPropagation();
      const res = await Api.pinDetection('auto');
      notify(res?.ok !== false ? 'Находка зафиксирована на карте' : (res?.error || 'В кадре нет объектов'), res?.ok !== false ? 'ok' : 'warn');
      await store.refreshState();
    } else if (act === 'start-mission') {
      e.stopPropagation();
      const zones = uiMemory.selectedSectors.map((sid) => SECTOR_BY_ID[sid]).filter(Boolean).map((s) => ({
        name: s.name,
        fwd: s.fwd,
        right: s.right,
      }));
      const res = await Api.startMission({
        zones: zones.length ? zones : [{ name: 'ЦЕНТР', fwd: 0, right: 0 }],
        altitude_m: uiMemory.missionAlt,
        hover_s: uiMemory.missionHover,
        nose_first: true,
        start_pos: { fwd: uiMemory.startPos.fwd, right: uiMemory.startPos.right },
      });
      notify(res?.ok !== false ? 'Миссия облёта запущена' : (res?.error || 'Взлёт заблокирован preflight'), res?.ok !== false ? 'ok' : 'warn');
      await store.refreshState();
    } else if (act === 'takeoff') {
      e.stopPropagation();
      const res = await Api.takeoff(uiMemory.missionAlt, { fwd: uiMemory.startPos.fwd, right: uiMemory.startPos.right });
      notify(res?.ok !== false ? 'Ручной взлёт в зависание' : (res?.error || 'Взлёт заблокирован'), res?.ok !== false ? 'ok' : 'warn');
      await store.refreshState();
    } else if (act === 'soft-land') {
      e.stopPropagation();
      notify('Двухступенчатая мягкая посадка...', 'warn');
      await Api.stopMission();
      await store.refreshState();
    }
  };

  containerEl.addEventListener('click', onClick);
  updateCard(initialState || store.state);
  unsubStore = store.subscribe((nextSt) => updateCard(nextSt));

  const dispose = () => {
    if (disposed) return;
    disposed = true;
    containerEl.removeEventListener('click', onClick);
    if (unsubStore) {
      unsubStore();
      unsubStore = null;
    }
    if (streamImg) {
      Api.detachMjpegStream(streamImg);
      streamImg = null;
    }
    radarMini = null;
  };
  dispose.cleanup = dispose;
  dispose.destroy = dispose;
  dispose.unmount = dispose;
  dispose.update = updateCard;
  return dispose;
}

/* ==========================================================================
   PUBLIC FACTORY: getWindowSpec(id, { sceneController })
   ========================================================================== */
const TASK_TITLES = {
  power_link: 'Подключение',
  cam_main: 'Камера',
  cam_opt: 'Нижняя камера',
  motors_front: 'Полёт и поиск',
  motors_rear: 'Состояние дрона',
  rk3576_core: 'Карта находок',
};

function foldTaskSections(id, target) {
  const panel = target.querySelector('.hud-panel');
  if (!panel) return;
  const sections = Array.from(panel.children).filter((el) => el.classList.contains('hp-section'));
  const detail = (label, nodes) => {
    if (!nodes.length) return;
    const box = document.createElement('details');
    box.className = 'task-more';
    const summary = document.createElement('summary');
    summary.textContent = label;
    box.appendChild(summary);
    nodes.forEach((node) => box.appendChild(node));
    panel.appendChild(box);
  };

  if (id === 'motors_front') {
    // The flight controls remain visible. Mission planning and model settings
    // are available when the operator chooses autonomous search.
    const flight = sections[2];
    if (flight && sections[0]) sections[0].after(flight);
    const auto = [sections[1], sections[3]].filter(Boolean);
    detail('Автоматический поиск', auto);
    const start = flight?.querySelector('[data-act="start-mission"]');
    const autoBox = panel.querySelector('.task-more');
    if (start && autoBox) autoBox.insertBefore(start, autoBox.children[1] || null);
    detail('Параметры и диагностика', sections.slice(4));
  } else if (id === 'power_link') {
    if (sections[2] && sections[0]) panel.insertBefore(sections[2], sections[0]);
    if (sections[1] && sections[2]) sections[2].after(sections[1]);
    const status = sections[0]?.querySelector('[data-bind="preflight-blocker"]');
    if (status && sections[2]) panel.insertBefore(status, sections[2]);
    detail('Состояние и настройки', [sections[0], ...sections.slice(3)].filter(Boolean));
  } else if (id === 'rk3576_core') {
    const tools = sections[0]?.querySelector('[data-role="batch-tools"]');
    const clear = sections[0]?.querySelector('[data-act="clear-map"]');
    detail('Обработка снимков', [tools, clear, ...sections.slice(2)].filter(Boolean));
  } else if (id === 'cam_main') {
    const servoRow = sections[0]?.querySelector('.hp-row-between.hp-mt-sm');
    const note = servoRow?.querySelector('.hp-subnote');
    const sweep = servoRow?.querySelector('[data-act="sweep-gimbal"]');
    detail('Проверка привода', [note, sweep].filter(Boolean));
  } else {
    const visible = {
      cam_main: 1,
      cam_opt: 1,
      motors_rear: 2,
      rk3576_core: 2,
    }[id] ?? sections.length;
    detail('Дополнительные параметры', sections.slice(visible));
  }

  const names = {
    power_link: ['Состояние', 'Симулятор', 'Подключение Wi-Fi'],
    cam_main: ['Поворот камеры'],
    cam_opt: ['Положение и высота'],
    motors_front: ['Готовность к полёту', 'Маршрут', 'Управление', 'Распознавание'],
    motors_rear: ['Телеметрия', 'Положение в зоне'],
    rk3576_core: ['Экспорт карты', 'Находки'],
  }[id] || [];
  sections.forEach((section, index) => {
    const tag = section.querySelector('.hp-sec-tag');
    if (tag && names[index]) tag.textContent = names[index];
  });

  const actionLabels = {
    'start-mission': 'Начать поиск',
    'manual-takeoff': 'Взлёт',
    'soft-land': 'Посадка',
    'obstacle-brake': 'Остановить',
    'scan-wifi': 'Найти сеть',
    'connect-wifi': 'Подключить Wi-Fi',
    'connect-ssh': 'Подключить борт',
    'quick-reconnect': 'Повторить подключение',
    'stitch-run': 'Собрать снимки',
    'detect-run': 'Распознать мусор',
    'pin-now': 'Отметить находку',
    'pin-main': 'Отметить кадр',
    'sweep-gimbal': 'Проверить привод',
  };
  panel.querySelectorAll('[data-act]').forEach((button) => {
    const label = actionLabels[button.dataset.act];
    if (label) button.textContent = label;
  });
  const nudges = {
    '0,0,0,25': 'Z · Влево ↶',
    '0.25,0,0,0': 'W · Вперёд',
    '0,0,0,-25': 'X · Вправо ↷',
    '0,-0.25,0,0': 'A · Влево',
    '0,0.25,0,0': 'D · Вправо',
    '-0.25,0,0,0': 'S · Назад',
    '0,0,0.20,0': 'Space · Выше',
    '0,0,-0.20,0': 'Shift · Ниже',
  };
  panel.querySelectorAll('[data-nudge]').forEach((button) => {
    button.textContent = nudges[button.dataset.nudge] || button.textContent;
  });
}

function taskSpec(id, spec) {
  if (!spec) return null;
  const render = spec.renderContent;
  return {
    ...spec,
    title: TASK_TITLES[id] || spec.title,
    renderContent(target) {
      render.call(spec, target);
      foldTaskSections(id, target);
    },
  };
}

export function getWindowSpec(id, ctx = {}) {
  switch (id) {
    case 'power_link':
      return taskSpec(id, createPowerLinkSpec(ctx));
    case 'cam_main':
      return taskSpec(id, createCamMainSpec(ctx));
    case 'cam_opt':
      return taskSpec(id, createCamOptSpec(ctx));
    case 'motors_front':
      return taskSpec(id, createMotorsFrontSpec(ctx));
    case 'motors_rear':
      return taskSpec(id, createMotorsRearSpec(ctx));
    case 'rk3576_core':
      return taskSpec(id, createRk3576CoreSpec(ctx));
    default:
      return null;
  }
}
