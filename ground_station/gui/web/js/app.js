import { createSceneContext } from './webgl_context.js';
import { store, Api } from './api.js?v=web-final-4';
import { HOTSPOT_META, LeaderOverlay, HudWindowManager } from './hotspots_hud.js?v=web-final-4';
import { PANEL_ORDER, getWindowSpec, iconSvg } from './panels.js?v=station-1';

/* ============================================================================
   TECH-TSUNDERE // GEOSCAN PIONEER MINI 2 — MAIN MISSION CONTROL ORCHESTRATOR
   - Zero-UI Entry until two-stage soft-landing touchdown completes
   - Diegetic 3D->2D 1px SVG leader lines & multi-window floating HUD OS
   - Quick-Switch Dock (Hotkeys 1..6, 0 overview, Esc immediate soft landing)
   - Scroll-driven CAD exploded view synced with Editorial Engineering Showcase
   ============================================================================ */

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

let sceneController = null;
let leaderOverlay = null;
let windowManager = null;
let lastToastIds = new Set();
let manualExplode = 0;
let lastNudgeTs = 0;
let nudgeInFlight = false;
let currentPollMs = 950;

function applyCombinedExplode() {
  const effective = manualExplode;
  sceneController?.setScrollExplode(effective);
  const rng = $('#rngStageExplode');
  const lbl = $('#lblStageExplode');
  if (rng && document.activeElement !== rng) {
    rng.value = String(Math.round(effective * 100));
  }
  if (lbl) {
    lbl.textContent = `${Math.round(effective * 100)}%`;
  }
}

function openOrFocusNode(hotspotId) {
  if (!hotspotId || !HOTSPOT_META[hotspotId]) return;
  if (!windowManager.isOpen(hotspotId)) windowManager.closeAll();
  sceneController?.focusHotspot(hotspotId);

  if (windowManager.isOpen(hotspotId)) {
    windowManager.focusWindow(hotspotId);
  } else {
    const spec = getWindowSpec(hotspotId, { sceneController });
    if (spec) {
      windowManager.openWindow(hotspotId, spec);
      windowManager.updateAll(store.state);
    }
  }
  syncQuickDockActive();
}

function toggleNodeFromDock(hotspotId) {
  if (!hotspotId || !HOTSPOT_META[hotspotId]) return;
  if (windowManager.isOpen(hotspotId)) {
    windowManager.closeWindow(hotspotId);
    const remaining = windowManager.getOpenIds();
    sceneController?.focusHotspot(remaining.length ? remaining[remaining.length - 1] : null);
  } else {
    openOrFocusNode(hotspotId);
  }
  syncQuickDockActive();
}

function syncQuickDockActive() {
  const openIds = new Set(windowManager ? windowManager.getOpenIds() : []);
  document.body.classList.toggle('has-task-window', openIds.size > 0);
  for (const button of $$('.qd-item')) {
    const hotspotId = button.dataset.hotspot;
    const active = hotspotId ? openIds.has(hotspotId) : openIds.size === 0;
    button.classList.toggle('is-active', active);
    button.setAttribute('aria-pressed', String(active));
  }
}

function updateTopTelemetryBar(st) {
  const d = st.drone || null;
  const v = st.vision || null;
  const mode = String(st.mode || 'offline').toLowerCase();
  const isSim = Boolean(st.simEnabled || mode === 'simulator');
  const isRelay = Boolean(st.relayActive || mode === 'relay');
  const hasTele = Boolean(d && d.fly_state);

  const pulseEl = $('#tbPulse');
  const modeEl = $('#tbMode');
  if (modeEl) {
    if (isSim) {
      modeEl.textContent = 'Демо';
      modeEl.className = 'tb-v tone-cyan';
      if (pulseEl) pulseEl.className = 'tb-pulse is-cyan';
    } else if (isRelay && hasTele) {
      modeEl.textContent = 'Удалённо';
      modeEl.className = 'tb-v tone-cyan';
      if (pulseEl) pulseEl.className = 'tb-pulse is-cyan';
    } else if (hasTele) {
      modeEl.textContent = 'Подключён';
      modeEl.className = 'tb-v tone-ok';
      if (pulseEl) pulseEl.className = 'tb-pulse';
    } else {
      modeEl.textContent = isRelay ? 'Ожидание' : 'Нет связи';
      modeEl.className = 'tb-v tone-warn';
      if (pulseEl) pulseEl.className = 'tb-pulse is-warn';
    }
  }

  const battEl = $('#tbBattery');
  if (battEl) {
    const bv = d && typeof d.battery_v === 'number' ? d.battery_v : null;
    if (bv !== null && bv > 0) {
      const bt = d.battery_temp_c != null ? ` · ${Math.round(d.battery_temp_c)}°C` : '';
      battEl.textContent = `${bv.toFixed(2)} В${bt}`;
      battEl.className = `tb-v ${bv < 7.42 ? 'tone-err' : (bv < 7.6 ? 'tone-warn' : 'tone-ok')}`;
    } else {
      battEl.textContent = '--.-- В';
      battEl.className = 'tb-v';
    }
  }

  const navEl = $('#tbNav');
  if (navEl) {
    const sys = d && d.nav_system ? String(d.nav_system).toUpperCase() : 'OPT';
    const raw = d && d.nav_status ? String(d.nav_status).toUpperCase() : '--';
    navEl.textContent = `${sys}: ${raw}`;
    navEl.className = `tb-v ${raw === 'OK' ? 'tone-ok' : (raw === '--' ? '' : 'tone-warn')}`;
  }

  const altEl = $('#tbAlt');
  if (altEl) {
    const dist = d && typeof d.dist_m === 'number'
      ? d.dist_m
      : (d && Array.isArray(d.position) ? Number(d.position[2]) : null);
    const fs = d && d.fly_state ? String(d.fly_state) : 'ON_LAND';
    altEl.textContent = dist !== null && Number.isFinite(dist)
      ? `${dist.toFixed(2)} М · ${fs}`
      : `0.00 М · ${fs}`;
  }

  const yoloEl = $('#tbYolo');
  if (yoloEl) {
    if (v && v.yolo_enabled !== false) {
      const wName = String(v.yolo_weights || 'yolo26x').split('/').pop().replace('_int8_openvino_model', ' INT8');
      const ms = Number(v.yolo_ms || 0);
      const fps = Number(v.vision_fps || v.opt_fps || v.main_fps || 0);
      yoloEl.textContent = `${wName} · ${fps.toFixed(1)} FPS${ms > 0 ? ` · ${Math.round(ms)} МС` : ''}`;
      yoloEl.className = 'tb-v tone-cyan';
    } else {
      yoloEl.textContent = 'YOLO OFF';
      yoloEl.className = 'tb-v';
    }
  }

  const simBtn = $('#btnToggleSimQuick');
  if (simBtn) {
    simBtn.classList.toggle('is-active', isSim);
  }

  const syncBtn = $('#btnSync3D');
  if (syncBtn) {
    syncBtn.classList.toggle('is-active', Boolean(st.liveSync3D));
  }
}

function renderToasts(st) {
  const stack = $('#toast-stack');
  if (!stack || !Array.isArray(st.toasts)) return;
  const activeIds = new Set(st.toasts.map((t) => t.id));
  if (
    activeIds.size === lastToastIds.size &&
    Array.from(activeIds).every((id) => lastToastIds.has(id))
  ) {
    return;
  }
  lastToastIds = activeIds;
  stack.innerHTML = st.toasts
    .slice(-4)
    .map((t) => `<div class="toast-item tone-${t.level || 'info'}">${String(t.msg || '')}</div>`)
    .join('');
}

function bindScrollChoreography() {
  const updateScroll = () => {
    const vh = Math.max(1, window.innerHeight);
    const y = window.scrollY || window.pageYOffset || 0;
    // Start exploding smoothly as Editorial Showcase enters viewport
    document.body.classList.toggle('is-scrolled-deep', y > vh * 0.32);
    if (leaderOverlay) {
      leaderOverlay.setVisible(sceneController.landed && y <= vh * 0.32);
    }
  };
  window.addEventListener('scroll', updateScroll, { passive: true });
  updateScroll();
}

function bindGlobalControls() {
  for (const icon of $$('[data-station-icon]')) {
    icon.innerHTML = iconSvg(icon.dataset.stationIcon, 18);
  }
  const aboutBtn = $('#btnAbout');
  aboutBtn?.addEventListener('click', () => {
    windowManager.closeAll();
    $('#project-title')?.focus({ preventScroll: true });
    $('#architecture-showcase')?.scrollIntoView();
  });

  // Quick-Switch Dock buttons
  for (const btn of $$('.qd-item[data-hotspot]')) {
    const id = btn.getAttribute('data-hotspot');
    btn.addEventListener('mouseenter', () => sceneController?.setHoveredHotspot(id));
    btn.addEventListener('mouseleave', () => sceneController?.setHoveredHotspot(null));
    btn.addEventListener('click', () => {
      if (window.scrollY > 40) window.scrollTo({ top: 0, behavior: 'smooth' });
      toggleNodeFromDock(id);
    });
  }

  const resetBtn = $('#btnResetCamera');
  if (resetBtn) {
    resetBtn.addEventListener('click', () => {
      if (window.scrollY > 40) window.scrollTo({ top: 0, behavior: 'smooth' });
      windowManager.closeAll();
      sceneController?.focusHotspot(null);
      syncQuickDockActive();
    });
  }

  // Top Bar Quick Simulator Toggle
  const simBtn = $('#btnToggleSimQuick');
  if (simBtn) {
    simBtn.addEventListener('click', async () => {
      const next = !store.state.simEnabled;
      simBtn.disabled = true;
      try {
        const res = await Api.toggleSim(next);
        if (res && res.ok !== false) {
          Api.refreshAllStreams();
          await store.refreshState();
          store.toast(next ? '3D-Симулятор двух камер активирован' : '3D-Симулятор выключен', 'ok');
        }
      } finally {
        simBtn.disabled = false;
      }
    });
  }

  // Live 3D Telemetry Sync Toggle
  const syncBtn = $('#btnSync3D');
  if (syncBtn) {
    syncBtn.addEventListener('click', () => {
      const next = !store.state.liveSync3D;
      store.patch({ liveSync3D: next });
      sceneController?.setLiveSync(next);
      store.toast(next ? 'Синхронизация 3D-дрона с телеметрией включена' : 'Синхронизация 3D-дрона отключена', 'info');
    });
  }

  // Replay Two-Stage Soft Landing
  const replayBtn = $('#btnReplayLanding');
  if (sceneController && replayBtn) {
    replayBtn.addEventListener('click', () => {
      if (window.scrollY > 20) window.scrollTo({ top: 0, behavior: 'smooth' });
      document.body.classList.remove('is-landed');
      if (leaderOverlay) leaderOverlay.setVisible(false);
      sceneController.replayLanding();
    });
  }

  // Emergency Two-Stage Soft Landing (never disarms in air!)
  const landBtn = $('#btnEmergencySoftLand');
  if (landBtn) {
    landBtn.addEventListener('click', async () => {
      store.toast('Команда двухступенчатой мягкой посадки отправлена', 'warn');
      await Api.stopMission();
      await store.refreshState();
    });
  }

  const backBtn = $('#btnBackToStage');
  if (backBtn) {
    backBtn.addEventListener('click', (e) => {
      e.preventDefault();
      aboutBtn?.focus({ preventScroll: true });
      window.scrollTo({ top: 0 });
    });
  }

  // Studio Hardware Pod: Stage Theme ('tactical' | 'cyclorama')
  for (const btn of $$('[data-stage-theme]')) {
    btn.addEventListener('click', () => {
      const theme = btn.getAttribute('data-stage-theme') || 'tactical';
      for (const b of $$('[data-stage-theme]')) {
        b.classList.toggle('is-active', b === btn);
      }
      document.body.classList.toggle('theme-cyclorama', theme === 'cyclorama');
      sceneController?.setTheme?.(theme);
    });
  }

  // Studio Hardware Pod: Removable Canopy Shell Skin ('white' | 'orange' | 'carbon')
  for (const btn of $$('[data-shell-skin]')) {
    btn.addEventListener('click', () => {
      const skin = btn.getAttribute('data-shell-skin') || 'white';
      for (const b of $$('[data-shell-skin]')) {
        b.classList.toggle('is-active', b === btn);
      }
      sceneController?.setShellSkin?.(skin);
    });
  }

  // Studio Hardware Pod: Live 3D CAD Explode Slider & Quick Toggle
  const rngExplode = $('#rngStageExplode');
  if (rngExplode) {
    rngExplode.addEventListener('input', () => {
      manualExplode = Math.max(0, Math.min(1, Number(rngExplode.value || 0) / 100));
      applyCombinedExplode();
    });
  }
  const btnExplode = $('#btnToggleExplode');
  if (btnExplode) {
    btnExplode.addEventListener('click', () => {
      manualExplode = manualExplode > 0.15 ? 0 : 0.85;
      applyCombinedExplode();
    });
  }

  window.addEventListener('hud:open-node', (e) => {
    const nid = e?.detail?.id;
    if (nid) openOrFocusNode(nid);
  });

  // Keyboard shortcuts: 1..6 nodes, 0 overview, WASD/QE/RF flight nudge, Esc immediate soft landing
  window.addEventListener('keydown', async (e) => {
    if (e.key === 'Escape') {
      e.preventDefault();
      store.toast('ESC: Двухступенчатая мягкая посадка', 'warn');
      await Api.stopMission();
      await store.refreshState();
      return;
    }

    const tag = (e.target && e.target.tagName) ? e.target.tagName.toLowerCase() : '';
    if (tag === 'input' || tag === 'textarea' || tag === 'select' || (e.target && e.target.isContentEditable)) {
      return;
    }
    if (e.metaKey || e.ctrlKey || e.altKey) return;

    if (e.key >= '1' && e.key <= '6') {
      const idx = Number(e.key) - 1;
      const nodeId = PANEL_ORDER[idx];
      if (nodeId) {
        e.preventDefault();
        if (window.scrollY > 40) window.scrollTo({ top: 0, behavior: 'smooth' });
        openOrFocusNode(nodeId);
      }
      return;
    }
    if (e.key === '0') {
      e.preventDefault();
      manualExplode = 0;
      applyCombinedExplode();
      windowManager.closeAll();
      sceneController?.focusHotspot(null);
      syncQuickDockActive();
      return;
    }

    // Ручное управление с клавиатуры (физические коды клавиш — работают на RU и EN раскладках!):
    // WASD — направление по курсу дрона, Space — вверх, Shift — вниз, Z/X — поворот на месте
    const code = e.code || '';
    const flightKeyMap = {
      KeyW: { fwd_m: 0.25, label: 'W · Вперёд +0.25 м', cooldown: 220, nudgeKey: '0.25,0,0,0' },
      KeyS: { fwd_m: -0.25, label: 'S · Назад −0.25 м', cooldown: 220, nudgeKey: '-0.25,0,0,0' },
      KeyA: { right_m: -0.25, label: 'A · Влево −0.25 м', cooldown: 220, nudgeKey: '0,-0.25,0,0' },
      KeyD: { right_m: 0.25, label: 'D · Вправо +0.25 м', cooldown: 220, nudgeKey: '0,0.25,0,0' },
      Space: { up_m: 0.20, label: 'Space · Вверх +0.20 м', cooldown: 220, nudgeKey: '0,0,0.20,0' },
      ShiftLeft: { up_m: -0.20, label: 'Shift · Вниз −0.20 м', cooldown: 220, nudgeKey: '0,0,-0.20,0' },
      ShiftRight: { up_m: -0.20, label: 'Shift · Вниз −0.20 м', cooldown: 220, nudgeKey: '0,0,-0.20,0' },
      KeyZ: { yaw_deg: 25, label: 'Z · Поворот влево +25°', cooldown: 520, nudgeKey: '0,0,0,25' },
      KeyX: { yaw_deg: -25, label: 'X · Поворот вправо −25°', cooldown: 520, nudgeKey: '0,0,0,-25' },
    };
    const binding = flightKeyMap[code];
    if (binding) {
      const flyState = store.state?.drone?.fly_state || '';
      const flightOpen = Boolean(windowManager && windowManager.isOpen('motors_front'));
      if (flyState === 'IN_SKY' || flyState === 'ARMED' || (flightOpen && code === 'Space')) {
        e.preventDefault();
        if (document.activeElement && document.activeElement.tagName === 'BUTTON') {
          document.activeElement.blur();
        }
      }
      if (flyState === 'IN_SKY' || flyState === 'ARMED') {
        const dpadBtn = document.querySelector(`[data-nudge="${binding.nudgeKey}"]`);
        if (dpadBtn) dpadBtn.classList.add('is-key-down');
        if (e.repeat && (code === 'KeyZ' || code === 'KeyX')) return;
        const now = Date.now();
        if (nudgeInFlight || (now - lastNudgeTs < binding.cooldown)) return;
        lastNudgeTs = now;
        nudgeInFlight = true;
        const { label, cooldown: _cd, nudgeKey: _nk, ...step } = binding;
        store.toast(label, 'info');
        try {
          const res = await Api.nudge(step);
          if (res && res.ok === false) {
            store.toast(res.error || 'Команда сдвига отклонена', 'warn');
          }
          await store.refreshState();
        } catch (err) {
          store.toast(err?.message || 'Ошибка отправки команды сдвига', 'error');
        } finally {
          nudgeInFlight = false;
        }
      } else if (code !== 'ShiftLeft' && code !== 'ShiftRight' && !e.repeat) {
        if (code !== 'Space' || flightOpen) {
          const now = Date.now();
          if (now - lastNudgeTs > 2200) {
            lastNudgeTs = now;
            store.toast('Для ручного управления сначала нажмите «Взлёт» в разделе «Поиск»', 'info');
          }
        }
      }
    }
  });

  const clearKeyHighlights = (e) => {
    const code = e?.code || '';
    const map = {
      KeyW: '0.25,0,0,0',
      KeyS: '-0.25,0,0,0',
      KeyA: '0,-0.25,0,0',
      KeyD: '0,0.25,0,0',
      Space: '0,0,0.20,0',
      ShiftLeft: '0,0,-0.20,0',
      ShiftRight: '0,0,-0.20,0',
      KeyZ: '0,0,0,25',
      KeyX: '0,0,0,-25',
    };
    if (code && map[code]) {
      document.querySelector(`[data-nudge="${map[code]}"]`)?.classList.remove('is-key-down');
    } else if (!code) {
      document.querySelectorAll('[data-nudge].is-key-down').forEach((el) => el.classList.remove('is-key-down'));
    }
  };
  window.addEventListener('keyup', clearKeyHighlights);
  window.addEventListener('blur', () => clearKeyHighlights(null));
}

async function initializeAircraftScene() {
  const canvas = $('#webgl-canvas');
  const context = createSceneContext(canvas);
  if (!context) return;

  const { sceneController: aircraftScene } = await import('./scene.js?v=station-2');
  leaderOverlay = new LeaderOverlay($('#leader-svg'), $('#hotspot-badges'), {
    onHoverNode: (id) => aircraftScene.setHoveredHotspot(id),
    onSelectNode: openOrFocusNode,
  });
  leaderOverlay.setVisible(false);
  aircraftScene.init(canvas, {
    onLanded: () => {
      document.body.classList.add('is-landed');
      if ((window.scrollY || 0) <= window.innerHeight * 0.32) {
        leaderOverlay.setVisible(true);
      }
    },
    onHotspotHover: () => {
      // LeaderOverlay receives hovered state on next animation frame
    },
    onHotspotClick: (id) => {
      openOrFocusNode(id);
    },
    onFrame: (projectedNodes) => {
      if (leaderOverlay) {
        leaderOverlay.update(
          projectedNodes,
          store.state,
          windowManager.getOpenIds(),
          aircraftScene.hoveredHotspot
        );
      }
    },
  }, context);
  sceneController = aircraftScene;
  if (aircraftScene.landed) {
    document.body.classList.add('is-landed');
    leaderOverlay.setVisible(true);
  }
  if (new URLSearchParams(location.search).get('debug') === '1') {
    window.__scene = aircraftScene;
  }
}

function showAircraftPoster() {
  $('#webgl-canvas').after($('#aircraft-poster-template').content.cloneNode(true));
  document.body.classList.add('static-aircraft', 'is-landed');
  $('.orbit-instruction').textContent = 'Статичный вид борта';
  const mapLink = $('.reconstruction-link');
  mapLink.href = '/?panel=map';
  mapLink.querySelector('.reconstruction-label').textContent = 'Карта находок';
  mapLink.addEventListener('click', (event) => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    openOrFocusNode('rk3576_core');
    $('#quick-dock [data-hotspot="rk3576_core"]').focus();
  });
}

async function bootstrap() {
  windowManager = new HudWindowManager($('#hud-windows'), {
    onFocusWindow: (id) => {
      sceneController?.focusHotspot(id);
      syncQuickDockActive();
    },
    onCloseWindow: () => {
      const openIds = windowManager.getOpenIds();
      sceneController?.focusHotspot(openIds.length ? openIds[openIds.length - 1] : null);
      syncQuickDockActive();
    },
  });

  try {
    await initializeAircraftScene();
  } catch (error) {
    console.warn('Не удалось открыть 3D-сцену.', error);
    leaderOverlay = null;
  }
  if (!sceneController) showAircraftPoster();

  store.subscribe((st) => {
    updateTopTelemetryBar(st);
    renderToasts(st);
    sceneController?.syncTelemetry(st);
    windowManager.updateAll(st);
    const airborne = st?.drone?.fly_state === 'IN_SKY' || st?.drone?.fly_state === 'ARMED';
    const wantPoll = airborne ? 420 : 950;
    if (wantPoll !== currentPollMs) {
      currentPollMs = wantPoll;
      store.startPolling(wantPoll);
    }
  });

  bindGlobalControls();
  bindScrollChoreography();
  if (new URLSearchParams(location.search).get('panel') === 'map') {
    openOrFocusNode('rk3576_core');
  }

  store.startPolling(950);
  store.refreshWifi(false);
  store.refreshRuns();

  /* Студийные настройки (тема сцены, цвет корпуса, CAD-разбор) убраны
     с главного экрана: открываются по ?studio=1 для отладки и демонстрации. */
  if (sceneController && /(^|[?&])studio=1/.test(location.search)) {
    const pod = $('#studio-pod');
    if (pod) pod.removeAttribute('hidden');
    document.body.classList.add('studio-open');
  }
}

bootstrap();
