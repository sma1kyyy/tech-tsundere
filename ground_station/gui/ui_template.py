"""
Флагманский веб-интерфейс центра управления БПЛА «Геоскан Пионер Мини 2» (2026 Aerospace Mission Control).
Команда «Цундере» (tech-tsundere) — кейс «Обнаружение и картографирование мусора».

Экспортирует константу `HTML_PAGE: str` (чистый HTML5 + CSS3 Glassmorphic Bento + SVG/Canvas + ES2024).
"""

from __future__ import annotations

HTML_PAGE: str = r"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>ПИОНЕР МИНИ 2 · MISSION CONTROL | Команда «Цундере»</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@500;700&family=Montserrat:wght@400;500;600;700&family=Tektur:wght@600;700;800&display=swap" rel="stylesheet">
<style>
  :root {
    --bg-deep: #050711;
    --bg-mid: #0a0f22;
    --glass: rgba(16, 23, 50, 0.72);
    --glass-strong: rgba(12, 18, 40, 0.88);
    --glass-soft: rgba(24, 34, 72, 0.48);
    --border: rgba(120, 150, 255, 0.16);
    --border-bright: rgba(56, 189, 248, 0.42);
    --text: #eef3ff;
    --text-dim: #94a3cc;
    --text-muted: #64749e;
    --cyan: #22d3ee;
    --cobalt: #3b82f6;
    --emerald: #10b981;
    --amber: #f59e0b;
    --crimson: #ef4444;
    --violet: #8b5cf6;
    --font-display: 'Tektur', 'Montserrat', system-ui, -apple-system, sans-serif;
    --font-sans: 'Montserrat', system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
    --font-mono: 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    --ease-out: cubic-bezier(0.22, 1, 0.36, 1);
    --radius-lg: 16px;
    --radius-md: 11px;
    --radius-sm: 8px;
  }

  * {
    box-sizing: border-box;
    margin: 0;
    padding: 0;
  }

  html, body {
    min-height: 100%;
    background-color: var(--bg-deep);
    color: var(--text);
    font-family: var(--font-sans);
    font-size: 13.5px;
    line-height: 1.45;
    -webkit-font-smoothing: antialiased;
    overflow-x: hidden;
  }

  /* Ambient Aerospace Aurora + Perspective Grid Background */
  body::before {
    content: "";
    position: fixed;
    inset: 0;
    z-index: -2;
    background:
      radial-gradient(circle at 14% 12%, rgba(34, 211, 238, 0.11) 0%, transparent 42%),
      radial-gradient(circle at 86% 16%, rgba(59, 130, 246, 0.13) 0%, transparent 46%),
      radial-gradient(circle at 50% 92%, rgba(16, 185, 129, 0.08) 0%, transparent 48%),
      linear-gradient(180deg, #050711 0%, #080d1e 52%, #050711 100%);
    pointer-events: none;
  }

  body::after {
    content: "";
    position: fixed;
    inset: 0;
    z-index: -1;
    background-image:
      linear-gradient(rgba(120, 150, 255, 0.045) 1px, transparent 1px),
      linear-gradient(90deg, rgba(120, 150, 255, 0.045) 1px, transparent 1px);
    background-size: 44px 44px;
    mask-image: radial-gradient(ellipse at 50% 35%, rgba(0,0,0,0.85) 15%, transparent 82%);
    -webkit-mask-image: radial-gradient(ellipse at 50% 35%, rgba(0,0,0,0.85) 15%, transparent 82%);
    pointer-events: none;
  }

  .num, .mono {
    font-family: var(--font-mono);
    font-variant-numeric: tabular-nums;
  }

  /* Custom Scrollbars */
  ::-webkit-scrollbar { width: 6px; height: 6px; }
  ::-webkit-scrollbar-track { background: rgba(6, 10, 25, 0.6); }
  ::-webkit-scrollbar-thumb { background: rgba(120, 150, 255, 0.25); border-radius: 999px; }
  ::-webkit-scrollbar-thumb:hover { background: rgba(34, 211, 238, 0.5); }

  /* ==================== GLOBAL STICKY TELEMETRY HEADER ==================== */
  .topbar {
    position: sticky;
    top: 0;
    z-index: 100;
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 12px;
    padding: 10px 20px;
    background: rgba(7, 11, 26, 0.84);
    backdrop-filter: blur(18px);
    -webkit-backdrop-filter: blur(18px);
    border-bottom: 1px solid var(--border);
    box-shadow: 0 10px 30px -12px rgba(0, 0, 0, 0.75);
  }

  .brand-cluster {
    display: flex;
    align-items: center;
    gap: 12px;
    flex-wrap: wrap;
  }

  .brand-emblem {
    width: 36px;
    height: 36px;
    border-radius: 10px;
    background: linear-gradient(135deg, rgba(34, 211, 238, 0.18), rgba(59, 130, 246, 0.24));
    border: 1px solid rgba(34, 211, 238, 0.4);
    display: grid;
    place-items: center;
    box-shadow: 0 0 18px rgba(34, 211, 238, 0.18);
    flex-shrink: 0;
  }

  .brand-title-wrap {
    display: flex;
    flex-direction: column;
    gap: 1px;
  }

  .brand-title {
    font-family: var(--font-display);
    font-weight: 800;
    font-size: 15.5px;
    letter-spacing: 0.7px;
    color: #fff;
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
  }

  .brand-sub {
    font-size: 11px;
    color: var(--text-dim);
    letter-spacing: 0.2px;
  }

  /* Badges & Pills */
  .badge {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 3px 10px;
    border-radius: 999px;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.3px;
    border: 1px solid rgba(120, 150, 255, 0.26);
    background: rgba(30, 41, 82, 0.55);
    color: #cbd8ff;
    white-space: nowrap;
  }

  .badge.team {
    background: linear-gradient(90deg, rgba(239, 68, 68, 0.22), rgba(139, 92, 246, 0.24));
    border-color: rgba(244, 63, 94, 0.5);
    color: #ffd5dc;
  }

  .badge.cyan {
    background: rgba(34, 211, 238, 0.14);
    border-color: rgba(34, 211, 238, 0.45);
    color: #7ef3ff;
  }

  .badge.emerald {
    background: rgba(16, 185, 129, 0.16);
    border-color: rgba(16, 185, 129, 0.48);
    color: #6ee7b7;
  }

  .badge.amber {
    background: rgba(245, 158, 11, 0.16);
    border-color: rgba(245, 158, 11, 0.48);
    color: #fcd34d;
  }

  .badge.crimson {
    background: rgba(239, 68, 68, 0.18);
    border-color: rgba(239, 68, 68, 0.55);
    color: #fca5a5;
  }

  .badge.violet {
    background: rgba(139, 92, 246, 0.18);
    border-color: rgba(139, 92, 246, 0.52);
    color: #ddd6fe;
  }

  .dot {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: currentColor;
    box-shadow: 0 0 8px currentColor;
  }

  .dot.pulse {
    animation: beaconPulse 1.8s infinite ease-in-out;
  }

  @keyframes beaconPulse {
    0%, 100% { transform: scale(1); opacity: 1; }
    50% { transform: scale(1.45); opacity: 0.45; }
  }

  .public-url-pill {
    display: none;
    align-items: center;
    gap: 6px;
    padding: 3px 6px 3px 10px;
    border-radius: 999px;
    background: rgba(34, 211, 238, 0.11);
    border: 1px solid rgba(34, 211, 238, 0.38);
    color: #a5f3fc;
    font-size: 11px;
    font-family: var(--font-mono);
  }

  .public-url-pill.visible {
    display: inline-flex;
  }

  .public-url-pill button {
    background: rgba(34, 211, 238, 0.22);
    color: #fff;
    border: none;
    border-radius: 999px;
    padding: 2px 8px;
    font-size: 10.5px;
    font-weight: 700;
    cursor: pointer;
    transition: background 0.15s;
  }

  .public-url-pill button:hover {
    background: rgba(34, 211, 238, 0.42);
  }

  /* Header Right Mini Telemetry Strip */
  .hdr-right {
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
  }

  .hdr-tele-strip {
    display: flex;
    align-items: center;
    gap: 6px;
    flex-wrap: wrap;
    background: rgba(8, 12, 28, 0.72);
    border: 1px solid var(--border);
    padding: 5px 10px;
    border-radius: 11px;
  }

  .hdr-kv {
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 0 7px;
    border-right: 1px solid rgba(120, 150, 255, 0.14);
    font-size: 11.5px;
  }

  .hdr-kv:last-child {
    border-right: none;
  }

  .hdr-kv .lbl {
    color: var(--text-muted);
    font-size: 10px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.4px;
  }

  .hdr-kv .val {
    font-family: var(--font-mono);
    font-variant-numeric: tabular-nums;
    font-weight: 700;
    color: var(--text);
  }

  .batt-meter {
    width: 34px;
    height: 11px;
    border-radius: 3px;
    border: 1px solid rgba(255,255,255,0.28);
    padding: 1px;
    position: relative;
    display: inline-flex;
    align-items: center;
  }

  .batt-meter::after {
    content: "";
    position: absolute;
    right: -4px;
    top: 2px;
    width: 2px;
    height: 5px;
    background: rgba(255,255,255,0.32);
    border-radius: 0 1px 1px 0;
  }

  .batt-fill {
    height: 100%;
    width: 0%;
    background: var(--emerald);
    border-radius: 1.5px;
    transition: width 0.4s var(--ease-out), background-color 0.3s;
  }

  .btn-estop-hdr {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    background: linear-gradient(135deg, #dc2626 0%, #b91c1c 100%);
    color: #fff;
    border: 1px solid rgba(252, 165, 165, 0.45);
    padding: 8px 15px;
    border-radius: 10px;
    font-family: var(--font-display);
    font-weight: 700;
    font-size: 12.5px;
    letter-spacing: 0.5px;
    cursor: pointer;
    box-shadow: 0 0 20px rgba(239, 68, 68, 0.35);
    transition: transform 0.14s var(--ease-out), box-shadow 0.2s;
  }

  .btn-estop-hdr:hover {
    transform: translateY(-1px);
    box-shadow: 0 0 28px rgba(239, 68, 68, 0.6);
  }

  .btn-estop-hdr:active {
    transform: scale(0.97);
  }

  .kbd-tag {
    font-family: var(--font-mono);
    font-size: 10px;
    padding: 1px 5px;
    border-radius: 4px;
    background: rgba(0, 0, 0, 0.35);
    border: 1px solid rgba(255, 255, 255, 0.25);
  }

  /* ==================== TABS NAVIGATION BAR ==================== */
  .subnav {
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 10px;
    padding: 9px 20px;
    background: rgba(9, 13, 31, 0.72);
    backdrop-filter: blur(12px);
    border-bottom: 1px solid var(--border);
  }

  .tabs-bar {
    display: flex;
    gap: 7px;
    flex-wrap: wrap;
  }

  .tab-btn {
    position: relative;
    background: rgba(16, 23, 50, 0.55);
    color: var(--text-dim);
    border: 1px solid var(--border);
    padding: 8px 15px;
    border-radius: 10px;
    cursor: pointer;
    font-family: var(--font-sans);
    font-weight: 700;
    font-size: 12.5px;
    display: inline-flex;
    align-items: center;
    gap: 7px;
    transition: all 0.2s var(--ease-out);
  }

  .tab-btn:hover {
    color: #fff;
    border-color: rgba(120, 150, 255, 0.36);
    background: rgba(28, 40, 84, 0.65);
  }

  .tab-btn.active {
    color: #fff;
    background: linear-gradient(135deg, rgba(59, 130, 246, 0.32), rgba(34, 211, 238, 0.22));
    border-color: rgba(34, 211, 238, 0.6);
    box-shadow: 0 4px 18px -4px rgba(34, 211, 238, 0.28), inset 0 1px 0 rgba(255, 255, 255, 0.14);
  }

  .tab-num {
    font-family: var(--font-mono);
    font-size: 10.5px;
    padding: 1px 6px;
    border-radius: 5px;
    background: rgba(255, 255, 255, 0.08);
    color: var(--cyan);
  }

  .safety-rule-hint {
    font-size: 11.5px;
    color: var(--text-dim);
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
  }

  /* ==================== MAIN CONTAINER & PAGE TRANSITIONS ==================== */
  main.workspace {
    max-width: 1620px;
    margin: 0 auto;
    padding: 16px 20px 36px;
  }

  .page-view {
    display: none;
    opacity: 0;
    transform: translateY(8px);
  }

  .page-view.active {
    display: block;
    animation: pageEnter 0.34s var(--ease-out) forwards;
  }

  @keyframes pageEnter {
    from { opacity: 0; transform: translateY(8px); }
    to { opacity: 1; transform: translateY(0); }
  }

  /* ==================== BENTO GLASS CARDS & SHARED CONTROLS ==================== */
  .bento-card {
    background: var(--glass);
    backdrop-filter: blur(16px);
    -webkit-backdrop-filter: blur(16px);
    border: 1px solid var(--border);
    border-radius: var(--radius-lg);
    padding: 15px 16px;
    box-shadow: 0 14px 36px -14px rgba(0, 0, 0, 0.68), inset 0 1px 0 rgba(255, 255, 255, 0.06);
    transition: border-color 0.22s var(--ease-out);
  }

  .bento-card:hover {
    border-color: rgba(120, 150, 255, 0.26);
  }

  .card-hdr {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    flex-wrap: wrap;
    margin-bottom: 12px;
  }

  .card-title {
    font-family: var(--font-display);
    font-size: 14px;
    font-weight: 700;
    letter-spacing: 0.45px;
    color: #f8faff;
    display: flex;
    align-items: center;
    gap: 8px;
  }

  .card-title .accent-bar {
    width: 3px;
    height: 15px;
    border-radius: 2px;
    background: linear-gradient(180deg, var(--cyan), var(--cobalt));
    box-shadow: 0 0 8px rgba(34, 211, 238, 0.6);
  }

  .row {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
  }

  .row-between {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    flex-wrap: wrap;
  }

  /* Buttons */
  .btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 7px;
    padding: 8px 14px;
    border-radius: 9px;
    font-family: var(--font-sans);
    font-weight: 700;
    font-size: 12.5px;
    color: #fff;
    background: linear-gradient(135deg, #2563eb, #1d4ed8);
    border: 1px solid rgba(96, 165, 250, 0.38);
    cursor: pointer;
    transition: all 0.16s var(--ease-out);
    user-select: none;
    white-space: nowrap;
  }

  .btn:hover:not(:disabled) {
    transform: translateY(-1px);
    filter: brightness(1.1);
    box-shadow: 0 6px 18px -4px rgba(59, 130, 246, 0.45);
  }

  .btn:active:not(:disabled) {
    transform: translateY(0) scale(0.98);
  }

  .btn:disabled {
    opacity: 0.45;
    cursor: not-allowed;
  }

  .btn.ghost {
    background: rgba(20, 29, 62, 0.72);
    border-color: var(--border);
    color: #d6e1ff;
  }

  .btn.ghost:hover:not(:disabled) {
    border-color: rgba(34, 211, 238, 0.48);
    color: #fff;
    box-shadow: 0 4px 14px -4px rgba(34, 211, 238, 0.22);
  }

  .btn.ghost.active {
    background: linear-gradient(135deg, rgba(34, 211, 238, 0.25), rgba(59, 130, 246, 0.28));
    border-color: var(--cyan);
    color: #fff;
    box-shadow: 0 0 14px rgba(34, 211, 238, 0.24);
  }

  .btn.emerald {
    background: linear-gradient(135deg, #059669, #10b981);
    border-color: rgba(110, 231, 183, 0.42);
  }

  .btn.emerald:hover:not(:disabled) {
    box-shadow: 0 6px 20px -4px rgba(16, 185, 129, 0.5);
  }

  .btn.crimson {
    background: linear-gradient(135deg, #dc2626, #ef4444);
    border-color: rgba(252, 165, 165, 0.45);
  }

  .btn.crimson:hover:not(:disabled) {
    box-shadow: 0 6px 20px -4px rgba(239, 68, 68, 0.55);
  }

  .btn.cyan {
    background: linear-gradient(135deg, #0891b2, #06b6d4);
    border-color: rgba(103, 232, 249, 0.45);
  }

  .btn.violet {
    background: linear-gradient(135deg, #6d28d9, #7c3aed);
    border-color: rgba(196, 181, 253, 0.42);
  }

  .btn.amber {
    background: linear-gradient(135deg, #d97706, #f59e0b);
    border-color: rgba(253, 224, 71, 0.42);
  }

  .btn.sm {
    padding: 5px 10px;
    font-size: 11.5px;
    border-radius: 7px;
  }

  .btn.lg {
    padding: 12px 18px;
    font-size: 13.5px;
    font-family: var(--font-display);
    letter-spacing: 0.4px;
    border-radius: 11px;
  }

  /* Inputs & Selects */
  .field {
    display: flex;
    flex-direction: column;
    gap: 4px;
    font-size: 11px;
    font-weight: 600;
    color: var(--text-dim);
  }

  input[type="text"],
  input[type="password"],
  input[type="number"],
  select {
    background: rgba(7, 11, 26, 0.82);
    color: var(--text);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 7px 10px;
    font-family: var(--font-sans);
    font-size: 12.5px;
    outline: none;
    transition: border-color 0.16s, box-shadow 0.16s;
  }

  input:focus, select:focus {
    border-color: var(--cyan);
    box-shadow: 0 0 0 2px rgba(34, 211, 238, 0.16);
  }

  input[type="range"] {
    accent-color: var(--cyan);
    cursor: pointer;
  }

  /* Modern Toggle Switch */
  .switch-lbl {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    cursor: pointer;
    font-size: 12px;
    font-weight: 600;
    color: var(--text);
    user-select: none;
  }

  .switch-lbl input[type="checkbox"] {
    appearance: none;
    -webkit-appearance: none;
    width: 34px;
    height: 19px;
    background: rgba(30, 41, 75, 0.9);
    border: 1px solid var(--border);
    border-radius: 999px;
    position: relative;
    cursor: pointer;
    transition: all 0.2s var(--ease-out);
  }

  .switch-lbl input[type="checkbox"]::after {
    content: "";
    position: absolute;
    top: 2px;
    left: 2px;
    width: 13px;
    height: 13px;
    border-radius: 50%;
    background: #94a3cc;
    transition: transform 0.2s var(--ease-out), background 0.2s;
  }

  .switch-lbl input[type="checkbox"]:checked {
    background: rgba(16, 185, 129, 0.35);
    border-color: var(--emerald);
  }

  .switch-lbl input[type="checkbox"]:checked::after {
    transform: translateX(15px);
    background: #34d399;
    box-shadow: 0 0 8px rgba(52, 211, 153, 0.8);
  }

  /* Terminal Log Console */
  .terminal-box {
    background: rgba(5, 8, 19, 0.88);
    border: 1px solid rgba(120, 150, 255, 0.14);
    border-radius: 10px;
    padding: 10px 12px;
    font-family: var(--font-mono);
    font-size: 11px;
    line-height: 1.55;
    color: #9fb4e8;
    height: 128px;
    overflow-y: auto;
    white-space: pre-wrap;
    word-break: break-word;
  }

  /* ==================== TAB 1: CONNECT, WIFI RADAR & CLOUD ==================== */
  .connect-layout {
    display: grid;
    grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr);
    gap: 16px;
    align-items: start;
  }

  .bento-card,
  .stack-col {
    min-width: 0;
  }

  .stack-col {
    display: flex;
    flex-direction: column;
    gap: 16px;
  }

  .radar-sweep-pill {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    padding: 4px 10px;
    border-radius: 999px;
    background: rgba(34, 211, 238, 0.08);
    border: 1px solid rgba(34, 211, 238, 0.28);
    font-size: 11px;
    color: var(--cyan);
  }

  .radar-icon {
    width: 16px;
    height: 16px;
    border-radius: 50%;
    border: 1.5px solid rgba(34, 211, 238, 0.55);
    position: relative;
    overflow: hidden;
  }

  .radar-icon::after {
    content: "";
    position: absolute;
    inset: 0;
    background: conic-gradient(from 0deg, transparent 55%, rgba(34, 211, 238, 0.85) 100%);
    border-radius: 50%;
  }

  .radar-sweep-pill.scanning .radar-icon::after {
    animation: spinRadar 1.1s linear infinite;
  }

  @keyframes spinRadar {
    to { transform: rotate(360deg); }
  }

  .creds-grid {
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 10px;
    padding: 11px;
    background: rgba(8, 12, 28, 0.56);
    border: 1px solid var(--border);
    border-radius: 11px;
    margin-bottom: 12px;
  }

  .wifi-list {
    display: flex;
    flex-direction: column;
    gap: 8px;
    max-height: 440px;
    overflow-y: auto;
    padding-right: 3px;
  }

  .wifi-card {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 11px 14px;
    border-radius: 12px;
    background: rgba(14, 20, 44, 0.72);
    border: 1px solid var(--border);
    transition: all 0.18s var(--ease-out);
  }

  .wifi-card:hover {
    border-color: rgba(120, 150, 255, 0.34);
    transform: translateX(2px);
  }

  .wifi-card.is-drone {
    background: linear-gradient(90deg, rgba(16, 185, 129, 0.12), rgba(34, 211, 238, 0.08));
    border-color: rgba(16, 185, 129, 0.45);
    box-shadow: 0 4px 18px -6px rgba(16, 185, 129, 0.25);
  }

  .wifi-meta {
    display: flex;
    align-items: center;
    gap: 12px;
  }

  .signal-bars {
    display: inline-flex;
    align-items: flex-end;
    gap: 2.5px;
    height: 16px;
    padding: 1px;
  }

  .signal-bars span {
    width: 3.5px;
    border-radius: 1.5px;
    background: rgba(148, 163, 204, 0.22);
    transition: background 0.2s;
  }

  .signal-bars span:nth-child(1) { height: 28%; }
  .signal-bars span:nth-child(2) { height: 52%; }
  .signal-bars span:nth-child(3) { height: 76%; }
  .signal-bars span:nth-child(4) { height: 100%; }

  .signal-bars.lvl-1 span:nth-child(-n+1) { background: var(--crimson); }
  .signal-bars.lvl-2 span:nth-child(-n+2) { background: var(--amber); }
  .signal-bars.lvl-3 span:nth-child(-n+3) { background: var(--cyan); }
  .signal-bars.lvl-4 span:nth-child(-n+4) { background: var(--emerald); }

  .net-diag-grid {
    display: grid;
    grid-template-columns: repeat(2, 1fr);
    gap: 8px;
    margin-bottom: 12px;
  }

  .diag-tile {
    background: rgba(8, 12, 28, 0.65);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 9px 11px;
  }

  .diag-tile .k {
    font-size: 10.5px;
    color: var(--text-muted);
    text-transform: uppercase;
    letter-spacing: 0.4px;
  }

  .diag-tile .v {
    font-family: var(--font-mono);
    font-size: 12.5px;
    font-weight: 700;
    margin-top: 2px;
    color: var(--text);
  }

  /* ==================== TAB 2: DUAL-CAMERA FLIGHT DECK ==================== */
  .flight-deck {
    display: grid;
    grid-template-columns: minmax(0, 1.42fr) minmax(0, 1fr);
    gap: 14px;
    align-items: start;
  }

  /* View Mode Switcher Bar */
  .viewport-toolbar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    flex-wrap: wrap;
    margin-bottom: 10px;
  }

  .mode-seg {
    display: flex;
    gap: 5px;
    flex-wrap: wrap;
    background: rgba(7, 11, 25, 0.78);
    padding: 4px;
    border-radius: 10px;
    border: 1px solid var(--border);
  }

  .seg-btn {
    background: transparent;
    color: var(--text-dim);
    border: none;
    padding: 6px 10px;
    border-radius: 7px;
    font-size: 11.5px;
    font-weight: 700;
    cursor: pointer;
    transition: all 0.16s var(--ease-out);
    white-space: nowrap;
  }

  .seg-btn:hover {
    color: #fff;
  }

  .seg-btn.active {
    background: linear-gradient(135deg, rgba(59, 130, 246, 0.42), rgba(34, 211, 238, 0.3));
    color: #fff;
    box-shadow: 0 2px 10px rgba(34, 211, 238, 0.25);
  }

  /* Dual Camera Stage */
  .dual-viewport {
    position: relative;
    width: 100%;
    min-height: 370px;
    background: #04060e;
    border: 1px solid rgba(56, 189, 248, 0.26);
    border-radius: 13px;
    overflow: hidden;
    display: grid;
    gap: 2px;
    box-shadow: inset 0 0 40px rgba(0, 0, 0, 0.85);
  }

  .dual-viewport.layout-split {
    grid-template-columns: 1fr 1fr;
    aspect-ratio: 21 / 10;
  }

  .dual-viewport.layout-main,
  .dual-viewport.layout-opt,
  .dual-viewport.layout-pip {
    grid-template-columns: 1fr;
    aspect-ratio: 16 / 10;
  }

  .dual-viewport:fullscreen,
  .dual-viewport:-webkit-full-screen {
    aspect-ratio: auto;
    height: 100vh;
    border-radius: 0;
  }

  .cam-pane {
    position: relative;
    width: 100%;
    height: 100%;
    background: radial-gradient(circle at 50% 50%, #0b1126 0%, #04060e 100%);
    overflow: hidden;
    display: flex;
    align-items: center;
    justify-content: center;
  }

  .dual-viewport.layout-main #paneOpt { display: none; }
  .dual-viewport.layout-opt #paneMain { display: none; }

  /* PiP Inset styling */
  .dual-viewport.layout-pip .cam-pane.pip-primary {
    width: 100%;
    height: 100%;
    z-index: 1;
  }

  .dual-viewport.layout-pip .cam-pane.pip-inset {
    position: absolute;
    right: 14px;
    bottom: 14px;
    width: 33%;
    min-width: 195px;
    max-width: 310px;
    aspect-ratio: 16 / 10;
    height: auto;
    z-index: 12;
    border-radius: 11px;
    border: 1.5px solid rgba(34, 211, 238, 0.65);
    box-shadow: 0 12px 32px rgba(0, 0, 0, 0.82), 0 0 18px rgba(34, 211, 238, 0.22);
    cursor: grab;
  }

  .dual-viewport.layout-pip .cam-pane.pip-inset:active {
    cursor: grabbing;
  }

  .cam-pane img.stream-img {
    width: 100%;
    height: 100%;
    object-fit: contain;
    display: block;
    position: relative;
    z-index: 2;
  }

  /* HUD Overlays */
  .hud-layer {
    position: absolute;
    inset: 0;
    z-index: 5;
    pointer-events: none;
    transition: opacity 0.2s;
  }

  .dual-viewport.hud-off .hud-layer {
    opacity: 0;
  }

  /* HUD Corner Reticles */
  .hud-corner {
    position: absolute;
    width: 18px;
    height: 18px;
    border-color: rgba(34, 211, 238, 0.65);
    border-style: solid;
  }
  .hud-corner.tl { top: 9px; left: 9px; border-width: 2px 0 0 2px; }
  .hud-corner.tr { top: 9px; right: 9px; border-width: 2px 2px 0 0; }
  .hud-corner.bl { bottom: 9px; left: 9px; border-width: 0 0 2px 2px; }
  .hud-corner.br { bottom: 9px; right: 9px; border-width: 0 2px 2px 0; }

  #paneOpt .hud-corner {
    border-color: rgba(16, 185, 129, 0.65);
  }

  .hud-top-bar {
    position: absolute;
    top: 12px;
    left: 14px;
    right: 14px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 6px;
    flex-wrap: wrap;
  }

  .hud-tag {
    background: rgba(5, 9, 22, 0.76);
    backdrop-filter: blur(6px);
    border: 1px solid rgba(34, 211, 238, 0.38);
    color: #dff9ff;
    font-family: var(--font-mono);
    font-size: 10.5px;
    font-weight: 700;
    padding: 2.5px 8px;
    border-radius: 6px;
    letter-spacing: 0.35px;
  }

  .hud-tag.opt-tag {
    border-color: rgba(16, 185, 129, 0.45);
    color: #a7f3d0;
  }

  .hud-center-svg {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    pointer-events: none;
  }

  .pip-swap-btn {
    display: none;
    position: absolute;
    bottom: 8px;
    right: 8px;
    z-index: 15;
    pointer-events: auto;
    background: rgba(6, 11, 28, 0.86);
    color: var(--cyan);
    border: 1px solid rgba(34, 211, 238, 0.55);
    border-radius: 6px;
    padding: 3px 8px;
    font-size: 10.5px;
    font-weight: 700;
    cursor: pointer;
  }

  .dual-viewport.layout-pip .cam-pane.pip-inset .pip-swap-btn {
    display: inline-flex;
  }

  .dual-viewport.layout-pip .cam-pane.pip-inset .hud-top-bar {
    top: 6px;
    left: 8px;
    right: 8px;
  }

  .dual-viewport.layout-pip .cam-pane.pip-inset .hud-tag {
    font-size: 9px;
    padding: 1.5px 6px;
  }

  .dual-viewport.layout-pip .cam-pane.pip-inset .hud-tag:nth-child(2),
  .dual-viewport.layout-pip .cam-pane.pip-inset .hud-center-svg text {
    display: none;
  }

  .cam-standby {
    position: absolute;
    inset: 0;
    z-index: 3;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    text-align: center;
    padding: 18px;
    background: radial-gradient(circle at 50% 50%, rgba(16, 25, 56, 0.78), rgba(4, 6, 15, 0.92));
    color: var(--text-dim);
    gap: 6px;
  }

  .cam-standby.hidden {
    display: none;
  }

  /* Live YOLO26 Control Bar */
  .yolo-bar {
    margin-top: 11px;
    padding: 11px 13px;
    background: rgba(8, 13, 30, 0.75);
    border: 1px solid var(--border);
    border-radius: 12px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    flex-wrap: wrap;
  }

  /* Live Detections & Crops Carousel */
  .det-ticker {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    min-height: 28px;
    align-items: center;
    margin-top: 7px;
  }

  .det-chip {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 3.5px 9px;
    border-radius: 7px;
    font-family: var(--font-mono);
    font-size: 11.5px;
    font-weight: 700;
    background: rgba(34, 211, 238, 0.14);
    border: 1px solid rgba(34, 211, 238, 0.45);
    color: #a5f3fc;
  }

  .det-chip.cam-opt {
    background: rgba(16, 185, 129, 0.16);
    border-color: rgba(16, 185, 129, 0.48);
    color: #a7f3d0;
  }

  .crops-carousel {
    display: flex;
    gap: 9px;
    overflow-x: auto;
    padding: 8px 2px 4px;
    min-height: 92px;
    align-items: center;
  }

  .crop-item {
    flex: 0 0 auto;
    width: 122px;
    background: rgba(10, 15, 35, 0.86);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 6px;
    font-size: 10.5px;
    transition: transform 0.16s var(--ease-out), border-color 0.16s;
  }

  .crop-item:hover {
    transform: translateY(-2px);
    border-color: var(--cyan);
  }

  .crop-item img {
    width: 100%;
    height: 68px;
    object-fit: cover;
    border-radius: 6px;
    background: #060914;
    display: block;
    margin-bottom: 5px;
  }

  /* Right Column Telemetry & Mission Controls */
  .tele-tiles-4 {
    display: grid;
    grid-template-columns: repeat(2, 1fr);
    gap: 8px;
    margin-bottom: 11px;
  }

  .tele-tile {
    background: rgba(8, 12, 28, 0.72);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 8px 11px;
  }

  .tele-tile .t-lbl {
    font-size: 10px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.45px;
    color: var(--text-muted);
  }

  .tele-tile .t-val {
    font-family: var(--font-mono);
    font-variant-numeric: tabular-nums;
    font-size: 14px;
    font-weight: 700;
    color: #dbeafe;
    margin-top: 2px;
  }

  .mission-cta-row {
    display: grid;
    grid-template-columns: 1.15fr 1fr;
    gap: 9px;
    margin-bottom: 10px;
  }

  /* Preflight Readiness Checklist Strip */
  .preflight-bar {
    display: flex;
    flex-direction: column;
    gap: 6px;
    margin-bottom: 10px;
    padding: 8px 10px;
    border-radius: 11px;
    background: rgba(7, 11, 26, 0.80);
    border: 1px solid var(--border);
    transition: border-color 0.22s var(--ease-out), box-shadow 0.22s var(--ease-out);
  }

  .preflight-bar.pf-ready {
    border-color: rgba(16, 185, 129, 0.44);
    box-shadow: 0 0 16px rgba(16, 185, 129, 0.10);
  }

  .preflight-bar.pf-warn {
    border-color: rgba(245, 158, 11, 0.46);
  }

  .preflight-bar.pf-err {
    border-color: rgba(239, 68, 68, 0.52);
    box-shadow: 0 0 16px rgba(239, 68, 68, 0.12);
  }

  .pf-chips-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(128px, 1fr));
    gap: 6px;
  }

  .pf-chip {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 4.5px 8px;
    border-radius: 8px;
    font-family: var(--font-mono);
    font-size: 11px;
    font-weight: 700;
    background: rgba(18, 26, 56, 0.72);
    border: 1px solid rgba(120, 150, 255, 0.20);
    color: var(--text-dim);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    transition: all 0.2s var(--ease-out);
  }

  .pf-chip.ok {
    background: rgba(16, 185, 129, 0.16);
    border-color: rgba(16, 185, 129, 0.48);
    color: #6ee7b7;
  }

  .pf-chip.warn {
    background: rgba(245, 158, 11, 0.16);
    border-color: rgba(245, 158, 11, 0.48);
    color: #fcd34d;
  }

  .pf-chip.err {
    background: rgba(239, 68, 68, 0.18);
    border-color: rgba(239, 68, 68, 0.54);
    color: #fca5a5;
  }

  .pf-chip.sim {
    background: rgba(139, 92, 246, 0.18);
    border-color: rgba(139, 92, 246, 0.52);
    color: #ddd6fe;
  }

  .pf-chip.cyan {
    background: rgba(34, 211, 238, 0.15);
    border-color: rgba(34, 211, 238, 0.46);
    color: #7ef3ff;
  }

  .pf-blocker-note {
    font-size: 11px;
    font-weight: 600;
    line-height: 1.36;
    padding: 5px 9px;
    border-radius: 7px;
    background: rgba(18, 26, 56, 0.55);
    border: 1px solid rgba(120, 150, 255, 0.18);
    color: var(--text-dim);
  }

  .pf-blocker-note.hidden {
    display: none;
  }

  .pf-blocker-note.ok {
    background: rgba(16, 185, 129, 0.13);
    border-color: rgba(16, 185, 129, 0.40);
    color: #6ee7b7;
  }

  .pf-blocker-note.warn {
    background: rgba(245, 158, 11, 0.14);
    border-color: rgba(245, 158, 11, 0.44);
    color: #fde68a;
  }

  .pf-blocker-note.err {
    background: rgba(239, 68, 68, 0.17);
    border-color: rgba(239, 68, 68, 0.52);
    color: #fecaca;
  }

  .mission-stage-line {
    font-size: 11.5px;
    color: var(--text-dim);
    margin-bottom: 8px;
    padding: 5px 8px;
    border-radius: 7px;
    background: rgba(8, 12, 28, 0.45);
    border: 1px solid transparent;
    transition: all 0.2s var(--ease-out);
  }

  .mission-stage-line.has-error {
    color: #fecaca;
    background: rgba(239, 68, 68, 0.17);
    border-color: rgba(239, 68, 68, 0.54);
    font-weight: 600;
  }

  /* 3-Stage Soft Landing Visual Bar */
  .soft-land-bar {
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 6px;
    padding: 8px;
    border-radius: 10px;
    background: rgba(8, 12, 28, 0.68);
    border: 1px solid var(--border);
    transition: border-color 0.25s, box-shadow 0.25s;
  }

  .soft-land-bar.active-landing {
    border-color: rgba(245, 158, 11, 0.65);
    box-shadow: 0 0 20px rgba(245, 158, 11, 0.2);
  }

  .sl-step {
    padding: 6px 7px;
    border-radius: 7px;
    background: rgba(18, 25, 54, 0.55);
    border: 1px solid rgba(120, 150, 255, 0.12);
    font-size: 10px;
    font-weight: 700;
    color: var(--text-muted);
    text-align: center;
    transition: all 0.25s var(--ease-out);
  }

  .sl-step.lit {
    background: rgba(245, 158, 11, 0.22);
    border-color: var(--amber);
    color: #fef3c7;
    box-shadow: 0 0 12px rgba(245, 158, 11, 0.25);
  }

  .sl-step.done {
    background: rgba(16, 185, 129, 0.22);
    border-color: var(--emerald);
    color: #d1fae5;
  }

  /* Visual Servo Gimbal SVG Box */
  .gimbal-viz-wrap {
    display: grid;
    grid-template-columns: 165px 1fr;
    gap: 12px;
    align-items: center;
  }

  .gimbal-svg-box {
    background: rgba(7, 11, 25, 0.8);
    border: 1px solid var(--border);
    border-radius: 11px;
    height: 118px;
    display: flex;
    align-items: center;
    justify-content: center;
    cursor: ns-resize;
  }

  .gimbal-presets {
    display: flex;
    flex-wrap: wrap;
    gap: 5px;
    margin-bottom: 8px;
  }

  /* Nose-Aligned 3x3 Cage Radar */
  .nose-banner {
    background: linear-gradient(90deg, rgba(34, 211, 238, 0.14), rgba(59, 130, 246, 0.18), rgba(34, 211, 238, 0.14));
    border: 1px solid rgba(34, 211, 238, 0.42);
    color: #a5f3fc;
    text-align: center;
    padding: 5px 10px;
    border-radius: 8px;
    font-family: var(--font-display);
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.5px;
    margin-bottom: 8px;
  }

  .radar-canvas-wrap {
    position: relative;
    width: 100%;
    max-width: 360px;
    aspect-ratio: 1 / 1;
    margin: 0 auto 10px;
    border-radius: 12px;
    overflow: hidden;
    border: 1px solid rgba(56, 189, 248, 0.28);
    background: #050919;
  }

  #cageRadarCanvas {
    width: 100%;
    height: 100%;
    display: block;
    cursor: pointer;
  }

  .zone-matrix-3x3 {
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 5px;
    margin-bottom: 10px;
  }

  .z-pill {
    background: rgba(11, 17, 38, 0.85);
    border: 1px solid var(--border);
    color: var(--text-dim);
    border-radius: 8px;
    padding: 6px 5px;
    font-size: 11px;
    font-weight: 700;
    text-align: center;
    cursor: pointer;
    transition: all 0.15s var(--ease-out);
  }

  .z-pill:hover {
    border-color: rgba(34, 211, 238, 0.45);
    color: #fff;
  }

  .z-pill.selected {
    background: rgba(59, 130, 246, 0.28);
    border-color: var(--cyan);
    color: #fff;
  }

  .z-pill.active-now {
    background: rgba(16, 185, 129, 0.34);
    border-color: #34d399;
    color: #fff;
    box-shadow: 0 0 14px rgba(16, 185, 129, 0.45);
  }

  .z-pill small {
    display: block;
    font-family: var(--font-mono);
    font-size: 9.5px;
    font-weight: 500;
    opacity: 0.78;
    margin-top: 1px;
  }

  /* Manual Micro-Control D-Pad */
  .nudge-grid {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 6px;
    margin-top: 8px;
  }

  /* ==================== TAB 3: ORTHOMOSAIC & ARCHIVE ==================== */
  .kpi-row-4 {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 12px;
    margin-bottom: 14px;
  }

  .kpi-card {
    background: var(--glass);
    border: 1px solid var(--border);
    border-radius: 13px;
    padding: 12px 14px;
  }

  .kpi-card .k-lbl {
    font-size: 11px;
    color: var(--text-dim);
    font-weight: 600;
  }

  .kpi-card .k-val {
    font-family: var(--font-display);
    font-size: 22px;
    font-weight: 800;
    color: #fff;
    margin: 3px 0 2px;
    font-variant-numeric: tabular-nums;
  }

  .kpi-card .k-sub {
    font-size: 11px;
    color: var(--text-muted);
    font-family: var(--font-mono);
  }

  .archive-layout {
    display: grid;
    grid-template-columns: 1.55fr 1fr;
    gap: 16px;
    align-items: start;
  }

  .map-stage-box {
    position: relative;
    width: 100%;
    height: 490px;
    background: radial-gradient(circle at 50% 50%, #0d1430 0%, #050814 100%);
    border: 1px solid var(--border);
    border-radius: 12px;
    overflow: hidden;
    display: flex;
    align-items: center;
    justify-content: center;
  }

  .map-stage-box img {
    max-width: 100%;
    max-height: 100%;
    object-fit: contain;
  }

  .data-table-wrap {
    max-height: 435px;
    overflow-y: auto;
  }

  table.aero-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 12px;
  }

  table.aero-table th {
    position: sticky;
    top: 0;
    background: rgba(10, 15, 34, 0.96);
    color: var(--text-dim);
    font-size: 10.5px;
    text-transform: uppercase;
    letter-spacing: 0.4px;
    text-align: left;
    padding: 8px 7px;
    border-bottom: 1px solid var(--border);
  }

  table.aero-table td {
    padding: 8px 7px;
    border-bottom: 1px solid rgba(120, 150, 255, 0.1);
    vertical-align: middle;
  }

  table.aero-table tr:hover td {
    background: rgba(34, 211, 238, 0.07);
  }

  .thumb-mini {
    width: 42px;
    height: 32px;
    border-radius: 5px;
    object-fit: cover;
    border: 1px solid var(--border);
    background: #070b1a;
    display: block;
  }

  /* ==================== TAB 4: CALIBRATION & DATASET STUDIO ==================== */
  .calib-layout {
    display: grid;
    grid-template-columns: 1.2fr 1fr;
    gap: 16px;
    align-items: start;
  }

  .cam-compare-grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 10px;
    margin-top: 12px;
  }

  .cam-spec-card {
    background: rgba(8, 13, 30, 0.75);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 12px;
  }

  .arch-grid {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 12px;
    margin-top: 16px;
  }

  .arch-card {
    background: var(--glass);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 14px;
  }

  .arch-card h3 {
    font-family: var(--font-display);
    font-size: 13px;
    color: var(--cyan);
    margin-bottom: 6px;
  }

  .arch-card p {
    font-size: 12px;
    color: var(--text-dim);
    line-height: 1.52;
  }

  /* ==================== TOAST NOTIFICATIONS ==================== */
  .toast-stack {
    position: fixed;
    right: 18px;
    bottom: 18px;
    z-index: 9999;
    display: flex;
    flex-direction: column;
    gap: 8px;
    max-width: 360px;
    pointer-events: none;
  }

  .toast {
    pointer-events: auto;
    background: rgba(11, 17, 38, 0.94);
    backdrop-filter: blur(14px);
    border: 1px solid var(--border-bright);
    border-left: 4px solid var(--cyan);
    border-radius: 11px;
    padding: 10px 13px;
    color: var(--text);
    box-shadow: 0 14px 34px rgba(0, 0, 0, 0.72);
    animation: toastIn 0.26s var(--ease-out) forwards;
  }

  .toast.ok { border-left-color: var(--emerald); }
  .toast.warn { border-left-color: var(--amber); }
  .toast.err { border-left-color: var(--crimson); }

  .toast-title {
    font-weight: 700;
    font-size: 12px;
    margin-bottom: 2px;
  }

  .toast-msg {
    font-size: 11.5px;
    color: var(--text-dim);
  }

  @keyframes toastIn {
    from { opacity: 0; transform: translateX(24px) scale(0.96); }
    to { opacity: 1; transform: translateX(0) scale(1); }
  }

  /* ==================== RESPONSIVE BREAKPOINTS ==================== */
  @media (max-width: 1220px) {
    .flight-deck, .connect-layout, .archive-layout, .calib-layout {
      grid-template-columns: 1fr;
    }
    .kpi-row-4, .arch-grid {
      grid-template-columns: repeat(2, 1fr);
    }
  }

  @media (max-width: 720px) {
    .topbar, .subnav, main.workspace {
      padding-left: 12px;
      padding-right: 12px;
    }
    .dual-viewport.layout-split {
      grid-template-columns: 1fr;
      aspect-ratio: 16 / 18;
    }
    .creds-grid, .kpi-row-4, .arch-grid, .cam-compare-grid, .gimbal-viz-wrap {
      grid-template-columns: 1fr;
    }
    .mission-cta-row {
      grid-template-columns: 1fr;
    }
  }
</style>
</head>
<body>

<!-- ==================== STICKY GLOBAL TELEMETRY & SAFETY HEADER ==================== -->
<header class="topbar">
  <div class="brand-cluster">
    <div class="brand-emblem" aria-hidden="true">
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#22d3ee" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
        <circle cx="6" cy="6" r="3"/><circle cx="18" cy="6" r="3"/>
        <circle cx="6" cy="18" r="3"/><circle cx="18" cy="18" r="3"/>
        <path d="M8.5 8.5l7 7M15.5 8.5l-7 7"/>
        <polygon points="12,9 14,13 10,13" fill="#22d3ee" stroke="none"/>
      </svg>
    </div>
    <div class="brand-title-wrap">
      <div class="brand-title">
        <span>ПИОНЕР МИНИ 2 · MISSION CONTROL</span>
        <span class="badge team">Команда «Цундере»</span>
        <span class="badge" id="hdrModeBadge"><span class="dot pulse"></span><span id="hdrModeText">ОЖИДАНИЕ</span></span>
      </div>
      <div class="brand-sub">Кейс «Обнаружение и картографирование мусора» · Dual-Cam OV13B10 + OV9281 · Live YOLO26x</div>
    </div>

    <div class="public-url-pill" id="publicUrlPill" title="Публичный облачный адрес станции">
      <span>🌐</span>
      <span id="publicUrlText">—</span>
      <button type="button" onclick="copyPublicUrl()">Копировать</button>
    </div>
  </div>

  <div class="hdr-right">
    <div class="hdr-tele-strip">
      <div class="hdr-kv" title="Напряжение и температура АКБ">
        <span class="lbl">АКБ</span>
        <span class="batt-meter"><span class="batt-fill" id="hdrBattFill"></span></span>
        <span class="val" id="hdrBattText">— В</span>
      </div>
      <div class="hdr-kv" title="Состояние автопилота">
        <span class="lbl">Статус</span>
        <span class="badge" id="hdrFlyBadge" style="padding:1px 7px;font-size:10.5px;">ON_LAND</span>
      </div>
      <div class="hdr-kv" title="Система локальной навигации">
        <span class="lbl">Нав</span>
        <span class="val" id="hdrNavText">OPT: —</span>
      </div>
      <div class="hdr-kv" title="Лазерный дальномер ToF / Высота">
        <span class="lbl">ToF</span>
        <span class="val" id="hdrTofText">— м</span>
      </div>
      <div class="hdr-kv" title="Частота кадров и задержка инференса YOLO26">
        <span class="lbl">ИИ</span>
        <span class="val" id="hdrYoloText">YOLO26 · — мс</span>
      </div>
    </div>

    <button type="button" class="btn-estop-hdr" onclick="triggerSoftLanding()" title="Плавное двухступенчатое снижение и мягкая посадка (горячая клавиша Esc)">
      <span>⏹ МЯГКАЯ ПОСАДКА</span>
      <span class="kbd-tag">Esc</span>
    </button>
  </div>
</header>

<!-- ==================== 4 SEAMLESS TABS BAR ==================== -->
<nav class="subnav">
  <div class="tabs-bar" role="tablist">
    <button type="button" class="tab-btn active" id="tabBtn-connect" onclick="switchTab('connect')">
      <span class="tab-num">01</span><span>1. Связь · Wi-Fi · Облако</span>
    </button>
    <button type="button" class="tab-btn" id="tabBtn-flight" onclick="switchTab('flight')">
      <span class="tab-num">02</span><span>2. Полёт · 2 Камеры · Live YOLO26</span>
    </button>
    <button type="button" class="tab-btn" id="tabBtn-archive" onclick="switchTab('archive')">
      <span class="tab-num">03</span><span>3. Карта Мусора · Архив</span>
    </button>
    <button type="button" class="tab-btn" id="tabBtn-calib" onclick="switchTab('calib')">
      <span class="tab-num">04</span><span>4. Калибровка · Датасет ИИ</span>
    </button>
  </div>
  <div class="safety-rule-hint">
    <span>Клетка: <b class="mono">3.0 × 3.0 м</b></span>
    <span>·</span>
    <span>Геофенсинг: <b class="mono" style="color:#fca5a5;">±0.85 м</b></span>
    <span>·</span>
    <span>Мягкая посадка без дизарма в воздухе (<b class="mono">Esc</b>)</span>
  </div>
</nav>

<main class="workspace">

  <!-- ===================================================================== -->
  <!-- TAB 1: СВЯЗЬ · WI-FI · ОБЛАКО                                         -->
  <!-- ===================================================================== -->
  <section id="page-connect" class="page-view active">
    <div class="connect-layout">

      <!-- LEFT BENTO: WI-FI РАДАР ДРОНОВ -->
      <div class="bento-card">
        <div class="card-hdr">
          <div class="card-title">
            <span class="accent-bar"></span>
            <span>Wi-Fi Радар Дронов (PMINI2 / Geoscan)</span>
          </div>
          <div class="row">
            <div class="radar-sweep-pill" id="wifiRadarIndicator">
              <span class="radar-icon"></span>
              <span id="wifiRadarText">Эфир готов</span>
            </div>
            <label class="switch-lbl" title="Показать все Wi-Fi точки доступа рядом">
              <input type="checkbox" id="showAllWifi" onchange="renderWifiList()">
              <span>Показать все сети</span>
            </label>
            <button type="button" class="btn cyan sm" id="scanWifiBtn" onclick="scanWifiNetworks()">↻ Сканировать</button>
          </div>
        </div>

        <div class="creds-grid">
          <label class="field">
            <span>Пароль Wi-Fi дрона</span>
            <input type="text" id="wifiPass" value="geoscan123" autocomplete="off">
          </label>
          <label class="field">
            <span>IP борта (PioneerOS)</span>
            <input type="text" id="droneHost" value="10.42.0.1" class="mono">
          </label>
          <label class="field">
            <span>SSH пароль борта</span>
            <input type="text" id="sshPass" value="geoscan123" autocomplete="off">
          </label>
        </div>

        <div class="wifi-list" id="wifiList">
          <div style="padding:18px;text-align:center;color:var(--text-dim);">
            Выполняется первичное сканирование радиоэфира 2.4 / 5 ГГц...
          </div>
        </div>
      </div>

      <!-- RIGHT BENTO STACK -->
      <div class="stack-col">

        <!-- CARD 1: ПРЯМОЙ СТАРТ & ДИАГНОСТИКА БОРТА -->
        <div class="bento-card">
          <div class="card-hdr">
            <div class="card-title">
              <span class="accent-bar"></span>
              <span>Прямой старт и диагностика борта</span>
            </div>
            <button type="button" class="btn ghost sm" onclick="refreshCurrentWifi()">↻ Обновить</button>
          </div>

          <div class="net-diag-grid">
            <div class="diag-tile">
              <div class="k">Активная сеть Wi-Fi</div>
              <div class="v" id="diagSsid">Проверка...</div>
            </div>
            <div class="diag-tile">
              <div class="k">Локальный IP станции</div>
              <div class="v" id="diagIp">—</div>
            </div>
            <div class="diag-tile">
              <div class="k">Связь с 10.42.0.1 (Ping)</div>
              <div class="v" id="diagPing">—</div>
            </div>
            <div class="diag-tile">
              <div class="k">Бортовой агент (:8866)</div>
              <div class="v" id="diagAgent">—</div>
            </div>
          </div>

          <div style="display:flex;flex-direction:column;gap:9px;">
            <button type="button" class="btn emerald lg" id="directConnectBtn" onclick="connectDroneDirect(true)">
              ⚡ Подключить борт 10.42.0.1 и открыть полёт
            </button>
            <button type="button" class="btn ghost" id="groundServoTestBtn" onclick="runGimbalSweep()">
              🔄 Тест сервопривода камеры на земле (+10° → −45° → −80°)
            </button>
          </div>
          <p style="font-size:11.5px;color:var(--text-dim);margin-top:9px;">
            Автоматически загружает <code>drone_agent.py</code> по SSH, запускает двухкамерный поток (<b>MAIN OV13B10</b> + <b>OPT OV9281</b>), активирует удержание сервопривода и детектор <b>YOLO26</b>.
          </p>
        </div>

        <!-- CARD 2: ОБЛАЧНЫЙ МОСТ TAILSCALE & 3D-СИМУЛЯТОР -->
        <div class="bento-card">
          <div class="card-hdr">
            <div class="card-title">
              <span class="accent-bar"></span>
              <span>Облачный мост Tailscale и 3D-Симулятор</span>
            </div>
            <span class="badge cyan mono" id="relayFpsBadge">Push: 0.0 FPS</span>
          </div>

          <label class="field" style="margin-bottom:10px;">
            <span>Удалённый облачный сервер (Tailscale Funnel / Relay URL)</span>
            <input type="text" id="relayUrlInput" value="http://miwifi-rd04-srv.tail9832cb.ts.net:8080" class="mono">
          </label>

          <div class="row" style="margin-bottom:10px;">
            <button type="button" class="btn cyan" id="relayToggleBtn" style="flex:1;" onclick="toggleCloudRelay()">
              ☁ Транслировать дрон в облако
            </button>
          </div>

          <div style="border-top:1px solid var(--border);padding-top:10px;margin-top:6px;">
            <div class="row">
              <button type="button" class="btn violet" id="simToggleBtn" style="flex:1;" onclick="toggleSimulator()">
                🎮 Интерактивный 3D-симулятор дрона (без железа)
              </button>
              <button type="button" class="btn ghost sm" onclick="switchTab('flight')" title="Перейти на полётную панель">
                Полёт →
              </button>
            </div>
            <div style="font-size:11px;color:var(--text-dim);margin-top:6px;">
              Позволяет протестировать обе камеры, живой YOLO26, наклон подвеса и облёт 9 зон клетки онлайн даже при выключенном физическом БПЛА.
            </div>
          </div>
        </div>

        <!-- CARD 3: ТЕРМИНАЛ ПОДКЛЮЧЕНИЯ -->
        <div class="bento-card">
          <div class="card-hdr" style="margin-bottom:8px;">
            <div class="card-title">
              <span class="accent-bar"></span>
              <span>Журнал канала связи</span>
            </div>
            <button type="button" class="btn ghost sm" onclick="document.getElementById('connectLog').textContent='[Готов] Журнал очищен.'">Очистить</button>
          </div>
          <div class="terminal-box" id="connectLog">[Система] Станция «Цундере» готова к подключению Геоскан Пионер Мини 2...</div>
        </div>

      </div>
    </div>
  </section>

  <!-- ===================================================================== -->
  <!-- TAB 2: ПОЛЁТ · 2 КАМЕРЫ · LIVE YOLO26 (DUAL-CAMERA FLIGHT DECK)       -->
  <!-- ===================================================================== -->
  <section id="page-flight" class="page-view">
    <div class="flight-deck">

      <!-- ================= LEFT COLUMN (~60%): DUAL-CAMERA HUD & YOLO26 ================= -->
      <div class="bento-card">
        <div class="viewport-toolbar">
          <div class="mode-seg" role="group" aria-label="Режим отображения камер">
            <button type="button" class="seg-btn active" id="modeBtn-split" onclick="setCamLayout('split')">⧉ 2 Камеры (Split 50/50)</button>
            <button type="button" class="seg-btn" id="modeBtn-pip" onclick="setCamLayout('pip')">▣ PiP (MAIN + OPT в углу)</button>
            <button type="button" class="seg-btn" id="modeBtn-main" onclick="setCamLayout('main')">◉ Только MAIN (Подвес)</button>
            <button type="button" class="seg-btn" id="modeBtn-opt" onclick="setCamLayout('opt')">⊕ Только OPT (Надир −90°)</button>
          </div>

          <div class="row">
            <button type="button" class="btn ghost sm active" id="hudToggleBtn" onclick="toggleHudOverlay()" title="Показать/скрыть авиационный HUD">HUD</button>
            <button type="button" class="btn ghost sm" onclick="toggleViewportFullscreen()" title="Полноэкранный режим">⛶</button>
            <button type="button" class="btn ghost sm" onclick="reconnectStreams()" title="Переподключить видеопотоки MAIN и OPT">↻ Потоки</button>
            <button type="button" class="btn cyan sm" id="toolbarQuickReconnectBtn" onclick="quickReconnectDrone()" title="Автоматически подключить Mac к Wi-Fi дрона и перезапустить агент">⚡ Реконнект БПЛА</button>
            <button type="button" class="btn emerald sm" onclick="pinTrashToMap()">📸 Зафиксировать мусор</button>
          </div>
        </div>

        <!-- DUAL VIDEO CONTAINER -->
        <div class="dual-viewport layout-split" id="dualViewport">

          <!-- CAMERA 1: MAIN (OV13B10 GIMBAL) -->
          <div class="cam-pane pip-primary" id="paneMain">
            <img id="streamMain" class="stream-img" alt="Камера MAIN OV13B10">
            <div class="cam-standby" id="standbyMain">
              <div style="font-family:var(--font-display);font-size:13px;color:#e2e8f0;">КАМЕРА 1 · MAIN (OV13B10 · 13 Мп · СЕРВОПОДВЕС)</div>
              <div style="font-size:11.5px;">Ожидание видеопотока <code>/stream/main</code> — подключите борт или включите 3D-симулятор</div>
            </div>
            <div class="hud-layer">
              <span class="hud-corner tl"></span><span class="hud-corner tr"></span>
              <span class="hud-corner bl"></span><span class="hud-corner br"></span>
              <div class="hud-top-bar">
                <span class="hud-tag" id="hudMainInfo">CAM 01 · MAIN КУРС И СЕТКА · — FPS</span>
                <span class="hud-tag" id="hudGimbalTag">КУРС +10° (ПРЯМО)</span>
              </div>
              <!-- Artificial Horizon Pitch / Roll SVG -->
              <svg class="hud-center-svg" viewBox="0 0 320 200" preserveAspectRatio="xMidYMid meet">
                <g id="horizonGroup" transform="translate(160, 100)">
                  <line x1="-58" y1="0" x2="-20" y2="0" stroke="rgba(34,211,238,0.55)" stroke-width="1.3"/>
                  <line x1="20" y1="0" x2="58" y2="0" stroke="rgba(34,211,238,0.55)" stroke-width="1.3"/>
                  <line x1="-26" y1="-18" x2="26" y2="-18" stroke="rgba(34,211,238,0.28)" stroke-width="1" stroke-dasharray="4 3"/>
                  <line x1="-26" y1="18" x2="26" y2="18" stroke="rgba(34,211,238,0.28)" stroke-width="1" stroke-dasharray="4 3"/>
                </g>
                <!-- Fixed aircraft nose reference -->
                <path d="M148 100 L156 100 L160 104 L164 100 L172 100" fill="none" stroke="#22d3ee" stroke-width="1.6"/>
                <text x="16" y="190" fill="rgba(203,213,225,0.75)" font-family="JetBrains Mono, monospace" font-size="9.5" id="hudAttitudeText">КРЕН 0.0° · ТАНГАЖ 0.0° · КУРС 0.0°</text>
              </svg>
            </div>
            <button type="button" class="pip-swap-btn" onclick="swapPipPrimary(event)">⇄ Развернуть MAIN</button>
          </div>

          <!-- CAMERA 2: OPT (OV9281 FIXED NADIR -90°) -->
          <div class="cam-pane pip-inset" id="paneOpt">
            <img id="streamOpt" class="stream-img" alt="Камера OPT OV9281 Надир">
            <div class="cam-standby" id="standbyOpt">
              <div style="font-family:var(--font-display);font-size:13px;color:#a7f3d0;">КАМЕРА 2 · OPT (OV9281 · GLOBAL SHUTTER)</div>
              <div style="font-size:11.5px;">Нижняя фиксированная камера <b>−90° НАДИР</b> (<code>/stream/opt</code>)</div>
            </div>
            <div class="hud-layer">
              <span class="hud-corner tl"></span><span class="hud-corner tr"></span>
              <span class="hud-corner bl"></span><span class="hud-corner br"></span>
              <div class="hud-top-bar">
                <span class="hud-tag opt-tag" id="hudOptInfo">CAM 02 · OPT OV9281</span>
                <span class="hud-tag opt-tag">−90° СКАНЕР МУСОРА</span>
              </div>
              <!-- Nadir Crosshair Reticle -->
              <svg class="hud-center-svg" viewBox="0 0 320 200" preserveAspectRatio="xMidYMid meet">
                <circle cx="160" cy="100" r="28" fill="none" stroke="rgba(16,185,129,0.42)" stroke-width="1.2" stroke-dasharray="5 3"/>
                <circle cx="160" cy="100" r="3" fill="rgba(16,185,129,0.8)"/>
                <line x1="122" y1="100" x2="148" y2="100" stroke="rgba(16,185,129,0.55)" stroke-width="1.2"/>
                <line x1="172" y1="100" x2="198" y2="100" stroke="rgba(16,185,129,0.55)" stroke-width="1.2"/>
                <line x1="160" y1="64" x2="160" y2="88" stroke="rgba(16,185,129,0.55)" stroke-width="1.2"/>
                <line x1="160" y1="112" x2="160" y2="136" stroke="rgba(16,185,129,0.55)" stroke-width="1.2"/>
                <text x="16" y="190" fill="rgba(167,243,208,0.8)" font-family="JetBrains Mono, monospace" font-size="9.5" id="hudNadirScaleText">НАДИР −90° · ОПТ. ПОТОК СТАБИЛЕН</text>
              </svg>
            </div>
            <button type="button" class="pip-swap-btn" onclick="swapPipPrimary(event)">⇄ Развернуть OPT</button>
          </div>

        </div>

        <!-- LIVE YOLO26 AI CONTROL BAR -->
        <div class="yolo-bar">
          <label class="switch-lbl">
            <input type="checkbox" id="yoloEnabled" checked onchange="pushVisionConfig()">
            <span style="font-family:var(--font-display);letter-spacing:0.3px;">YOLO26 LIVE</span>
          </label>

          <label class="field">
            <span>Источник ИИ</span>
            <select id="yoloTarget" onchange="pushVisionConfig()">
              <option value="both">Обе камеры (MAIN + OPT)</option>
              <option value="main">MAIN (Подвес OV13B10)</option>
              <option value="opt">OPT (Надир −90°)</option>
            </select>
          </label>

          <label class="field">
            <span>Модель</span>
            <select id="yoloWeights" onchange="pushVisionConfig()">
              <option value="yolo26x.pt">yolo26x.pt</option>
              <option value="yolo26n.pt">yolo26n.pt</option>
            </select>
          </label>

          <label class="field">
            <span>Ускоритель</span>
            <select id="yoloDevice" onchange="pushVisionConfig()">
              <option value="mps">mps (Apple GPU)</option>
              <option value="cuda:0">cuda:0 (NVIDIA)</option>
              <option value="intel:npu">intel:npu</option>
              <option value="openvino:cpu">openvino:cpu</option>
              <option value="cpu">cpu</option>
              <option value="auto">auto</option>
            </select>
          </label>

          <label class="field" style="min-width:128px;">
            <span>Порог Conf: <b class="mono" id="yoloConfLabel" style="color:var(--cyan);">0.30</b></span>
            <input type="range" id="yoloConf" min="0.15" max="0.85" step="0.05" value="0.30"
                   oninput="document.getElementById('yoloConfLabel').textContent=Number(this.value).toFixed(2)"
                   onchange="pushVisionConfig()">
          </label>

          <div class="row" style="gap:12px;">
            <label class="switch-lbl" title="Фильтровать только классы бытового мусора">
              <input type="checkbox" id="trashOnly" onchange="pushVisionConfig()">
              <span>Только мусор</span>
            </label>
            <label class="switch-lbl" title="Автоматически наносить новые находки на радар клетки с дедупликацией">
              <input type="checkbox" id="autoPin" checked onchange="pushVisionConfig()">
              <span>Авто-пин на карту</span>
            </label>
          </div>
        </div>

        <!-- LIVE DETECTIONS TICKER -->
        <div style="margin-top:11px;">
          <div class="row-between">
            <span style="font-size:11.5px;font-weight:700;color:var(--text-dim);">Детекции в реальном времени:</span>
            <span class="mono" style="font-size:11px;color:var(--text-muted);" id="visionPerfSummary">FPS: — | Инференс: — мс</span>
          </div>
          <div class="det-ticker" id="liveDetTicker">
            <span style="font-size:12px;color:var(--text-muted);">В текущем кадре объекты мусора не обнаружены</span>
          </div>
        </div>

        <!-- CAPTURED TRASH CROPS CAROUSEL & EXPORT -->
        <div style="margin-top:12px;padding-top:10px;border-top:1px solid var(--border);">
          <div class="row-between">
            <span style="font-size:11.5px;font-weight:700;color:var(--text-dim);">
              Зафиксированные объекты на карте клетки (<span class="mono" id="pinnedCountLabel">0</span>):
            </span>
            <div class="row">
              <button type="button" class="btn ghost sm" onclick="exportLiveGeoJSON()">⬇ GeoJSON</button>
              <button type="button" class="btn ghost sm" onclick="exportLiveCSV()">⬇ CSV</button>
              <button type="button" class="btn ghost sm" onclick="clearLivePinned()">Очистить</button>
            </div>
          </div>
          <div class="crops-carousel" id="cropsCarousel">
            <span style="font-size:12px;color:var(--text-muted);">Нажмите «📸 Зафиксировать мусор на карте» или включите «Авто-пин на карту» для сбора кропов с координатами.</span>
          </div>
        </div>
      </div>

      <!-- ================= RIGHT COLUMN (~40%): FLIGHT, GIMBAL, RADAR & NUDGE ================= -->
      <div class="stack-col">

        <!-- 1. BIG FLIGHT ACTION CARD + 3-STAGE SOFT LANDING BAR -->
        <div class="bento-card">
          <div class="tele-tiles-4">
            <div class="tele-tile">
              <div class="t-lbl">АКБ Борта</div>
              <div class="t-val" id="tileBatt">— В · —°C</div>
            </div>
            <div class="tele-tile">
              <div class="t-lbl">Статус полёта</div>
              <div class="t-val" id="tileState">ON_LAND</div>
            </div>
            <div class="tele-tile">
              <div class="t-lbl">Лазер ToF / Высота</div>
              <div class="t-val" id="tileAlt">— м</div>
            </div>
            <div class="tele-tile">
              <div class="t-lbl">До сетки по курсу</div>
              <div class="t-val" id="tilePos">— м · (0.00, 0.00)</div>
            </div>
          </div>

          <div id="offlineReconnectBar" style="display:none;margin-bottom:10px;padding:9px 11px;border-radius:10px;background:rgba(245,158,11,0.14);border:1px solid rgba(245,158,11,0.48);align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;">
            <span style="font-size:11.5px;color:#fde68a;font-weight:600;">⚠ Нет связи с бортом (смена АКБ / Wi-Fi)</span>
            <button type="button" class="btn amber sm" id="btnQuickReconnectBanner" onclick="quickReconnectDrone()">⚡ Переподключить дрон в 1 клик</button>
          </div>

          <!-- Preflight Readiness Checklist Strip -->
          <div class="preflight-bar pf-warn" id="preflightBar" aria-live="polite">
            <div class="pf-chips-grid">
              <div class="pf-chip" id="pfLink" title="Канал связи с бортовым агентом БПЛА">🔗 Борт: Ожидание</div>
              <div class="pf-chip" id="pfBatt" title="Напряжение 2S LiPo аккумулятора">🔋 АКБ: —</div>
              <div class="pf-chip" id="pfNav" title="Статус оптического потока локальной навигации">🧭 Поток OPT: —</div>
              <div class="pf-chip" id="pfCams" title="Статус видеопотоков MAIN и OPT">📷 Камеры: —</div>
            </div>
            <div class="pf-blocker-note warn" id="pfBlockerNote">
              ⚠ Нет связи с бортом 10.42.0.1 — подключите Wi-Fi PMINI2-* или включите 3D Сим
            </div>
          </div>

          <div class="mission-cta-row">
            <button type="button" class="btn emerald lg" id="btnStartMission" onclick="startZoneMission()">
              ▶ СТАРТ ОБЛЁТА ЗОН
            </button>
            <button type="button" class="btn crimson lg" id="btnStopMission" onclick="triggerSoftLanding()">
              ⏹ МЯГКАЯ ПОСАДКА
            </button>
          </div>

          <div class="mission-stage-line" id="missionStageLine">
            Миссия: ожидание старта · Посадка всегда трёхступенчатая мягкая
          </div>

          <!-- 3-Stage Soft Landing Indicator -->
          <div class="soft-land-bar" id="softLandBar">
            <div class="sl-step" id="slStep1">1. Торможение XY</div>
            <div class="sl-step" id="slStep2">2. Снижение 0.25 м/с → 0.55 м</div>
            <div class="sl-step" id="slStep3">3. Плавное касание ON_LAND</div>
          </div>
        </div>

        <!-- 2. VISUAL SERVO GIMBAL CONTROLLER (-80°..+30°) -->
        <div class="bento-card">
          <div class="card-hdr" style="margin-bottom:9px;">
            <div class="card-title">
              <span class="accent-bar"></span>
              <span>Сервоподвес MAIN (+10° Прямо по курсу)</span>
            </div>
            <div class="row">
              <span class="badge emerald mono" id="servoHeartbeatBadge">СЕРВО: ГОТОВ</span>
              <span class="badge cyan mono" id="gimbalDegBadge">+10°</span>
            </div>
          </div>

          <div class="gimbal-viz-wrap">
            <!-- Interactive SVG Side-Profile Drone Camera Cone -->
            <div class="gimbal-svg-box" id="gimbalSvgBox" title="Перетащите вверх/вниз для плавного наклона камеры">
              <svg id="gimbalSvg" width="155" height="110" viewBox="0 0 160 112">
                <!-- Floor reference -->
                <line x1="10" y1="100" x2="150" y2="100" stroke="rgba(120,150,255,0.25)" stroke-width="1" stroke-dasharray="3 3"/>
                <text x="12" y="96" fill="rgba(148,163,204,0.6)" font-size="8" font-family="JetBrains Mono, monospace">ПОЛ КЛЕТКИ</text>
                <!-- Fixed OPT -90° Nadir laser beam -->
                <line x1="56" y1="44" x2="56" y2="100" stroke="rgba(16,185,129,0.55)" stroke-width="1.5" stroke-dasharray="3 2"/>
                <text x="20" y="74" fill="#6ee7b7" font-size="7.5" font-family="JetBrains Mono, monospace">OPT −90°</text>
                <!-- Drone side silhouette facing RIGHT (NOSE) -->
                <rect x="38" y="34" width="44" height="11" rx="4" fill="#1e293b" stroke="#38bdf8" stroke-width="1.3"/>
                <line x1="32" y1="31" x2="50" y2="31" stroke="#94a3b8" stroke-width="2" stroke-linecap="round"/>
                <line x1="70" y1="31" x2="88" y2="31" stroke="#94a3b8" stroke-width="2" stroke-linecap="round"/>
                <text x="43" y="25" fill="#7ef3ff" font-size="8" font-weight="700" font-family="Montserrat, sans-serif">НОС ▶</text>
                <!-- Articulated MAIN Camera FOV Cone pivoted at (82, 40) -->
                <g id="svgGimbalCone" transform="translate(82, 40) rotate(-10)">
                  <polygon points="0,0 68,-22 68,22" fill="rgba(34,211,238,0.20)" stroke="rgba(34,211,238,0.75)" stroke-width="1.2"/>
                  <line x1="0" y1="0" x2="68" y2="0" stroke="#22d3ee" stroke-width="1.6"/>
                  <circle cx="0" cy="0" r="3.5" fill="#22d3ee"/>
                </g>
              </svg>
            </div>

            <div>
              <div class="gimbal-presets">
                <button type="button" class="btn cyan sm" onclick="setGimbalAngle(10)">+10° Прямо (Курс/Сетка)</button>
                <button type="button" class="btn ghost sm" onclick="setGimbalAngle(0)">0° Чуть вниз (−10°)</button>
                <button type="button" class="btn ghost sm" onclick="setGimbalAngle(-45)">−45° Диагональ</button>
                <button type="button" class="btn ghost sm" onclick="setGimbalAngle(-80)">−80° Надир</button>
                <button type="button" class="btn ghost sm" onclick="setGimbalAngle(30)">+30° Вверх</button>
              </div>
              <input type="range" id="gimbalSlider" min="-80" max="30" step="1" value="10" style="width:100%;margin-bottom:7px;"
                     oninput="previewGimbalAngle(Number(this.value))"
                     onchange="setGimbalAngle(Number(this.value))">
              <div class="row-between">
                <span style="font-size:10.5px;color:var(--text-muted);">Плавный угол подвеса</span>
                <button type="button" class="btn ghost sm" onclick="runGimbalSweep()">🔄 Тест привода</button>
              </div>
            </div>
          </div>
        </div>

        <!-- 3. INTERACTIVE 2D CAGE RADAR (3.0 x 3.0 m) — NOSE-ALIGNED -->
        <div class="bento-card">
          <div class="card-hdr" style="margin-bottom:8px;">
            <div class="card-title">
              <span class="accent-bar"></span>
              <span>Радар клетки 3.0 × 3.0 м (По носу БПЛА)</span>
            </div>
            <span class="badge mono" id="zonesCountBadge">Зон: 1</span>
          </div>

          <div class="nose-banner">▲ ВПЕРЁД (НАПРАВЬТЕ НОС / ПЕРЕДНЮЮ КАМЕРУ ДРОНА В ЭТУ СТОРОНУ)</div>

          <!-- Arbitrary Launch Point Selector -->
          <div style="margin:8px 0;padding:9px 10px;border-radius:10px;background:rgba(16,185,129,0.08);border:1px solid rgba(16,185,129,0.34);">
            <div class="row-between" style="margin-bottom:6px;">
              <span style="font-size:11.5px;font-weight:700;color:#a7f3d0;">📍 Где стоит дрон на старте (не обязательно в центре!):</span>
              <span class="badge emerald mono" id="startPosBadge">H: (0.00, 0.00) м</span>
            </div>
            <div class="row" style="gap:6px;">
              <select id="startPosSelect" style="flex:1;min-width:160px;font-size:12px;" onchange="onStartPresetChange(this.value)">
                <option value="C">Центр клетки (0.00, 0.00)</option>
                <option value="B">Назад — у входа (−0.55, 0.00)</option>
                <option value="BL">Назад-Лево — угол (−0.55, −0.55)</option>
                <option value="BR">Назад-Право — угол (−0.55, +0.55)</option>
                <option value="L">Лево (0.00, −0.55)</option>
                <option value="R">Право (0.00, +0.55)</option>
                <option value="F">Вперёд (+0.55, 0.00)</option>
                <option value="FL">Вперёд-Лево (+0.55, −0.55)</option>
                <option value="FR">Вперёд-Право (+0.55, +0.55)</option>
                <option value="CUSTOM">Своя точка на радаре</option>
              </select>
              <button type="button" class="btn ghost sm" id="pickStartBtn" onclick="togglePickStartMode()" title="Кликните в любое место радара (или Shift+Клик), чтобы указать где стоит дрон">
                🎯 Клик на радаре
              </button>
            </div>
          </div>

          <div class="radar-canvas-wrap">
            <canvas id="cageRadarCanvas" width="360" height="360"></canvas>
          </div>

          <!-- Turn-In-Place Nose-First Toggle -->
          <div class="row-between" style="margin-bottom:8px;padding:7px 10px;border-radius:9px;background:rgba(34,211,238,0.08);border:1px solid rgba(34,211,238,0.28);">
            <label class="switch-lbl" title="Дрон никогда не летит боком или задом: долетает передом до точки у сетки, разворачивается на месте камерой MAIN (+10°) к следующей цели и летит передом, пока OPT (-90°) снизу сканирует мусор">
              <input type="checkbox" id="noseFirstToggle" checked>
              <span style="font-size:11.5px;">🧭 Всегда лететь ПЕРЕДОМ (разворот на месте у сетки)</span>
            </label>
          </div>

          <!-- Presets -->
          <div class="row" style="margin-bottom:8px;justify-content:center;">
            <button type="button" class="btn cyan sm" id="patrolNetPresetBtn" onclick="applyZonePreset('patrol')">🛡 Патруль от сетки к сетке</button>
            <button type="button" class="btn ghost sm" onclick="applyZonePreset('snake9')">Змейка 9 зон</button>
            <button type="button" class="btn ghost sm" onclick="applyZonePreset('cross5')">Крест 5 зон</button>
            <button type="button" class="btn ghost sm" onclick="applyZonePreset('center')">1 зона (тест)</button>
          </div>

          <!-- 9 Clickable Nose-Aligned Zones -->
          <div class="zone-matrix-3x3" id="zoneMatrix"></div>

          <div class="row-between" style="padding-top:4px;">
            <label class="field" style="flex:1;">
              <span>Высота полёта (0.9..2.0 м)</span>
              <input type="number" id="missionAltInput" value="1.3" min="0.9" max="2.0" step="0.1" class="mono">
            </label>
            <label class="field" style="flex:1;">
              <span>Пауза зависания (сек)</span>
              <input type="number" id="missionHoverInput" value="2.5" min="0.8" max="6.0" step="0.5" class="mono">
            </label>
          </div>
        </div>

        <!-- 4. MANUAL MICRO-CONTROL (0.25m NOSE-ALIGNED + OPTIONAL WASD) -->
        <div class="bento-card">
          <div class="card-hdr" style="margin-bottom:6px;">
            <div class="card-title">
              <span class="accent-bar"></span>
              <span>Ручное микро-управление (Шаг 0.25 м)</span>
            </div>
            <label class="switch-lbl" title="Включить управление клавишами WASD + R/F/Q/E (безопасно блокируется при вводе текста)">
              <input type="checkbox" id="wasdToggle">
              <span>WASD</span>
            </label>
          </div>

          <div class="row" style="margin-bottom:6px;">
            <button type="button" class="btn cyan sm" id="takeoffHoverBtn" style="flex:1;" onclick="manualTakeoff()" title="Ручной взлёт и зависание на высоте 1.20 м">🛫 Взлёт и зависание</button>
            <button type="button" class="btn amber sm" id="brakeInPlaceBtn" style="flex:1;" onclick="triggerBrakeInPlace()" title="Экстренное торможение по курсу и удержание текущей точки">🛑 Стоп на месте</button>
            <button type="button" class="btn crimson sm" style="flex:1;" onclick="triggerSoftLanding()">🛬 Посадка</button>
          </div>

          <div class="nudge-grid">
            <button type="button" class="btn ghost sm" onclick="sendNudge(0, 0, 0, -15)">↺ −15°</button>
            <button type="button" class="btn ghost sm" onclick="sendNudge(0.25, 0, 0, 0)">▲ Вперёд 0.25м</button>
            <button type="button" class="btn ghost sm" onclick="sendNudge(0, 0, 0, 15)">↻ +15°</button>
            <button type="button" class="btn ghost sm" onclick="sendNudge(0, 0, 0.20, 0)">↑ +0.2м</button>

            <button type="button" class="btn ghost sm" onclick="sendNudge(0, -0.25, 0, 0)">◀ Влево 0.25м</button>
            <button type="button" class="btn ghost sm" onclick="sendNudge(-0.25, 0, 0, 0)">▼ Назад 0.25м</button>
            <button type="button" class="btn ghost sm" onclick="sendNudge(0, 0.25, 0, 0)">▶ Вправо 0.25м</button>
            <button type="button" class="btn ghost sm" onclick="sendNudge(0, 0, -0.20, 0)">↓ −0.2м</button>
          </div>
        </div>

        <!-- 5. LIVE ONBOARD LOG CONSOLE -->
        <div class="bento-card">
          <div class="card-hdr" style="margin-bottom:6px;">
            <div class="card-title">
              <span class="accent-bar"></span>
              <span>Бортовая телеметрия и журнал полёта</span>
            </div>
            <span class="mono" style="font-size:10.5px;color:var(--text-muted);" id="agentVerBadge">PioneerOS</span>
          </div>
          <div class="terminal-box" id="droneLogs">Ожидание телеметрии от бортового агента Геоскан Пионер Мини 2...</div>
        </div>

      </div>
    </div>
  </section>

  <!-- ===================================================================== -->
  <!-- TAB 3: КАРТА МУСОРА · АРХИВ (ORTHOMOSAIC STITCHING & ANALYTICS)       -->
  <!-- ===================================================================== -->
  <section id="page-archive" class="page-view">
    <div class="kpi-row-4">
      <div class="kpi-card">
        <div class="k-lbl">Обнаружено объектов мусора</div>
        <div class="k-val" id="archKpiCount">0</div>
        <div class="k-sub" id="archKpiClasses">Spatial NMS дедупликация</div>
      </div>
      <div class="kpi-card">
        <div class="k-lbl">Точность / Loop Closure</div>
        <div class="k-val" id="archKpiLoop">— см</div>
        <div class="k-sub" id="archKpiFrames">Кадров в маршруте: —</div>
      </div>
      <div class="kpi-card">
        <div class="k-lbl">Разрешение карты (GSD)</div>
        <div class="k-val" id="archKpiGsd">— мм/пикс</div>
        <div class="k-sub" id="archKpiAlt">Высота: — м · Подвес: —°</div>
      </div>
      <div class="kpi-card">
        <div class="k-lbl">Время инференса YOLO26x</div>
        <div class="k-val" id="archKpiMs">— мс</div>
        <div class="k-sub" id="archKpiModel">Модель: —</div>
      </div>
    </div>

    <div class="archive-layout">
      <!-- LEFT: ORTHOMOSAIC VIEWER -->
      <div class="bento-card">
        <div class="card-hdr">
          <div class="card-title">
            <span class="accent-bar"></span>
            <span>Ортофотоплан и карта локализации мусора</span>
          </div>
          <div class="row">
            <select id="archiveRunSelect" onchange="loadArchiveRun()"></select>
            <select id="archiveLayerSelect" onchange="renderArchiveView()">
              <option value="annotated">annotated_map.jpg</option>
              <option value="room_map">room_map.jpg</option>
              <option value="mosaic">mosaic.jpg</option>
              <option value="frame1">frame_001.jpg</option>
              <option value="opt1">opt_001.jpg</option>
            </select>
            <button type="button" class="btn ghost sm" onclick="refreshArchiveRuns()" title="Обновить список вылетов">↻</button>
          </div>
        </div>

        <div class="row" style="margin-bottom:10px;">
          <button type="button" class="btn cyan sm" id="btnRunStitch" onclick="triggerStitchRun()">🧩 Сшить карту (stitch.py)</button>
          <button type="button" class="btn violet sm" id="btnRunDetect" onclick="triggerDetectRun()">🧠 Запустить YOLO26x по карте</button>
          <div style="flex:1;"></div>
          <button type="button" class="btn ghost sm" onclick="downloadArchiveGeoJSON()">⬇ GeoJSON</button>
          <button type="button" class="btn ghost sm" onclick="downloadArchiveCSV()">⬇ CSV</button>
        </div>

        <div class="map-stage-box" id="archiveMapStage">
          <span style="color:var(--text-dim);">Выберите вылет из списка архива</span>
        </div>
      </div>

      <!-- RIGHT: DETECTED ITEMS REGISTRY -->
      <div class="bento-card">
        <div class="card-hdr">
          <div class="card-title">
            <span class="accent-bar"></span>
            <span>Ведомость картографированных объектов</span>
          </div>
          <span class="badge cyan mono" id="archRunTag">DEMO_PREVIEW</span>
        </div>

        <div class="data-table-wrap">
          <table class="aero-table">
            <thead>
              <tr>
                <th>#</th>
                <th>Кроп</th>
                <th>Класс объекта</th>
                <th>Коорд. (X, Y) м</th>
                <th>Conf</th>
                <th>Набл.</th>
              </tr>
            </thead>
            <tbody id="archiveItemsBody"></tbody>
          </table>
        </div>
      </div>
    </div>
  </section>

  <!-- ===================================================================== -->
  <!-- TAB 4: КАЛИБРОВКА · ДАТАСЕТ ИИ (CALIBRATION & DATASET STUDIO)         -->
  <!-- ===================================================================== -->
  <section id="page-calib" class="page-view">
    <div class="calib-layout">

      <!-- LEFT: INTERACTIVE DUAL-CAMERA GSD & FOOTPRINT CALCULATOR -->
      <div class="bento-card">
        <div class="card-hdr">
          <div class="card-title">
            <span class="accent-bar"></span>
            <span>Интерактивный калькулятор GSD и пятна покрытия (Camera-Agnostic)</span>
          </div>
          <button type="button" class="btn ghost sm" onclick="syncServerGsd()">↻ Сверка с сервером</button>
        </div>

        <div class="row" style="gap:14px;margin-bottom:10px;">
          <label class="field" style="flex:1;">
            <span>Высота полёта H: <b class="mono" id="calibAltVal" style="color:var(--cyan);">1.50 м</b></span>
            <input type="range" id="calibAltSlider" min="0.8" max="2.5" step="0.05" value="1.50" oninput="updateGsdCalculator()">
          </label>
          <label class="field" style="flex:1;">
            <span>Наклон подвеса MAIN: <b class="mono" id="calibTiltVal" style="color:var(--cyan);">−80°</b></span>
            <input type="range" id="calibTiltSlider" min="-90" max="-15" step="1" value="-80" oninput="updateGsdCalculator()">
          </label>
        </div>

        <div class="cam-compare-grid">
          <div class="cam-spec-card" style="border-color:rgba(34,211,238,0.38);">
            <div class="row-between" style="margin-bottom:6px;">
              <b style="color:var(--cyan);font-family:var(--font-display);font-size:12.5px;">CAM 1 · MAIN OV13B10</b>
              <span class="badge cyan mono">1920×1080 · FOV 70°</span>
            </div>
            <div class="mono" style="font-size:12px;line-height:1.75;">
              GSD в центре: <b id="gsdMainVal" style="color:#fff;">— мм/пикс</b><br>
              Пятно на полу: <b id="footMainVal" style="color:#fff;">— × — м</b><br>
              Режим: <span style="color:var(--text-dim);">Управляемый сервоподвес</span>
            </div>
          </div>

          <div class="cam-spec-card" style="border-color:rgba(16,185,129,0.38);">
            <div class="row-between" style="margin-bottom:6px;">
              <b style="color:var(--emerald);font-family:var(--font-display);font-size:12.5px;">CAM 2 · OPT OV9281</b>
              <span class="badge emerald mono">640×480 GS · FOV 82°</span>
            </div>
            <div class="mono" style="font-size:12px;line-height:1.75;">
              GSD (Надир −90°): <b id="gsdOptVal" style="color:#fff;">— мм/пикс</b><br>
              Пятно на полу: <b id="footOptVal" style="color:#fff;">— × — м</b><br>
              Режим: <span style="color:var(--text-dim);">Global Shutter без смаза</span>
            </div>
          </div>
        </div>

        <!-- Visual SVG Footprint Overlay inside 3.0 x 3.0 m Cage -->
        <div style="margin-top:12px;background:rgba(6,10,24,0.82);border:1px solid var(--border);border-radius:11px;padding:10px;display:flex;align-items:center;justify-content:center;">
          <svg id="footprintSvg" width="320" height="205" viewBox="0 0 320 205">
            <rect x="65" y="12" width="190" height="180" rx="6" fill="rgba(15,23,42,0.7)" stroke="rgba(148,163,204,0.35)" stroke-dasharray="5 3"/>
            <text x="72" y="26" fill="rgba(148,163,204,0.75)" font-size="9" font-family="JetBrains Mono, monospace">КЛЕТКА 3.0 × 3.0 м</text>
            <!-- Dynamic MAIN footprint -->
            <rect id="svgFootMain" x="95" y="45" width="130" height="85" rx="4" fill="rgba(34,211,238,0.14)" stroke="#22d3ee" stroke-width="1.5"/>
            <!-- Dynamic OPT footprint -->
            <rect id="svgFootOpt" x="112" y="60" width="96" height="72" rx="4" fill="rgba(16,185,129,0.16)" stroke="#10b981" stroke-width="1.5" stroke-dasharray="4 2"/>
            <circle cx="160" cy="102" r="4" fill="#fff"/>
            <text x="72" y="185" fill="#7ef3ff" font-size="8.5" font-family="JetBrains Mono, monospace">■ MAIN OV13B10</text>
            <text x="172" y="185" fill="#6ee7b7" font-size="8.5" font-family="JetBrains Mono, monospace">□ OPT OV9281 (−90°)</text>
          </svg>
        </div>
      </div>

      <!-- RIGHT: SHARP FRAME DATASET EXTRACTOR STUDIO -->
      <div class="bento-card">
        <div class="card-hdr">
          <div class="card-title">
            <span class="accent-bar"></span>
            <span>Студия нарезки датасета (Фильтр Лапласиана + Межкадровый дедуп)</span>
          </div>
          <span class="badge violet">Dataset Studio</span>
        </div>

        <p style="font-size:12px;color:var(--text-dim);margin-bottom:12px;">
          Автоматически отбирает только резкие и визуально уникальные кадры из бортовых видеозаписей 2K@30fps для дообучения <b>YOLO26x</b> (отсев смаза движения и зависаний на одном месте).
        </p>

        <div style="display:flex;flex-direction:column;gap:10px;">
          <label class="field">
            <span>Путь к исходному видеофайлу или папке полёта</span>
            <input type="text" id="studioVideoPath" value="pioneer_kit/received/flight.mp4" class="mono">
          </label>
          <label class="field">
            <span>Директория сохранения чистых кадров</span>
            <input type="text" id="studioOutDir" value="datasets/raw_frames" class="mono">
          </label>

          <div class="creds-grid" style="margin-bottom:4px;">
            <label class="field">
              <span>Резкость (Laplacian)</span>
              <input type="number" id="studioSharpness" value="120" min="20" max="600" step="10" class="mono">
            </label>
            <label class="field">
              <span>Мин. отличие кадра</span>
              <input type="number" id="studioDiff" value="12" min="2" max="60" step="1" class="mono">
            </label>
            <label class="field">
              <span>Шаг выборки (Stride)</span>
              <input type="number" id="studioStride" value="10" min="1" max="60" step="1" class="mono">
            </label>
          </div>

          <button type="button" class="btn violet lg" id="btnExtractDataset" onclick="runDatasetExtractor()">
            🎞 Извлечь резкие кадры для датасета YOLO26
          </button>

          <div class="terminal-box" id="studioLog" style="height:105px;">[Dataset Studio] Готов к фильтрации видеопотока по дисперсии Лапласиана...</div>
        </div>
      </div>
    </div>

    <!-- JURY ARCHITECTURE HIGHLIGHTS -->
    <div class="arch-grid">
      <div class="arch-card">
        <h3>1. Dual-Camera Sensor Fusion</h3>
        <p>Синхронная работа управляемой камеры <b>OV13B10 (13 Мп)</b> на сервоподвесе и нижней глобал-шаттер камеры <b>OV9281 (−90° Надир)</b> исключает слепые зоны и смаз при манёврах в клетке.</p>
      </div>
      <div class="arch-card">
        <h3>2. Camera-Agnostic Проекция</h3>
        <p>Лучевая гомография переводит пиксельные боксы <code>(u, v)</code> через матрицу камеры <code>K</code>, лазерную высоту ToF и угол подвеса в метрические координаты пола <code>(fwd, right)</code> без привязки к одному сенсору.</p>
      </div>
      <div class="arch-card">
        <h3>3. Spatial NMS Дедупликация</h3>
        <p>Один и тот же объект мусора, замеченный с нескольких зон облёта или двумя камерами одновременно, агрегируется в единую геометку в радиусе <code>r ≤ 0.22 м</code> со взвешенным центром масс.</p>
      </div>
      <div class="arch-card">
        <h3>4. 3-Ступенчатая Мягкая Посадка</h3>
        <p>Гарантия отсутствия дизарма в воздухе: гашение инерции XY, контролируемый спуск <code>0.25 м/с</code> до подушки <code>0.55 м</code> по оптическому потоку и мягкое касание <code>ON_LAND</code> внутри геофенсинга <code>±0.85 м</code>.</p>
      </div>
    </div>
  </section>

</main>

<!-- NON-BLOCKING TOAST CONTAINER -->
<div class="toast-stack" id="toastStack" aria-live="polite"></div>

<script>
/* =========================================================================
   ПИОНЕР МИНИ 2 · MISSION CONTROL — КОМАНДА «ЦУНДЕРЕ» (tech-tsundere)
   Pure Vanilla ES2024 Mission Control Client
   ========================================================================= */

// 9 Nose-aligned zones inside 3.0 x 3.0 m cage (fwd, right in {-0.50, 0.00, +0.50})
const NOSE_ZONES = [
  { id: 'FL', name: 'Вперёд-Лево',  short: 'Вперёд-Лево',  fwd:  0.50, right: -0.50, x: -0.50, y:  0.50 },
  { id: 'F',  name: 'Вперёд',       short: 'Вперёд',       fwd:  0.50, right:  0.00, x:  0.00, y:  0.50 },
  { id: 'FR', name: 'Вперёд-Право', short: 'Вперёд-Право', fwd:  0.50, right:  0.50, x:  0.50, y:  0.50 },
  { id: 'L',  name: 'Лево',         short: 'Лево',         fwd:  0.00, right: -0.50, x: -0.50, y:  0.00 },
  { id: 'C',  name: 'Центр',        short: 'Центр',        fwd:  0.00, right:  0.00, x:  0.00, y:  0.00 },
  { id: 'R',  name: 'Право',        short: 'Право',        fwd:  0.00, right:  0.50, x:  0.50, y:  0.00 },
  { id: 'BL', name: 'Назад-Лево',   short: 'Назад-Лево',   fwd: -0.50, right: -0.50, x: -0.50, y: -0.50 },
  { id: 'B',  name: 'Назад',        short: 'Назад',        fwd: -0.50, right:  0.00, x:  0.00, y: -0.50 },
  { id: 'BR', name: 'Назад-Право',  short: 'Назад-Право',  fwd: -0.50, right:  0.50, x:  0.50, y: -0.50 },
];

const START_PRESETS = {
  C:  { fwd:  0.00, right:  0.00, label: 'Центр (0, 0)' },
  B:  { fwd: -0.55, right:  0.00, label: 'Назад — у входа' },
  BL: { fwd: -0.55, right: -0.55, label: 'Назад-Лево' },
  BR: { fwd: -0.55, right:  0.55, label: 'Назад-Право' },
  L:  { fwd:  0.00, right: -0.55, label: 'Лево' },
  R:  { fwd:  0.00, right:  0.55, label: 'Право' },
  F:  { fwd:  0.55, right:  0.00, label: 'Вперёд' },
  FL: { fwd:  0.55, right: -0.55, label: 'Вперёд-Лево' },
  FR: { fwd:  0.55, right:  0.55, label: 'Вперёд-Право' },
};

const state = {
  activeTab: 'connect',
  camLayout: 'split',
  pipPrimary: 'main', // 'main' | 'opt'
  hudVisible: true,
  streamsAttached: false,
  mainFallbackTried: false,
  selectedZones: ['C'],
  startPos: { fwd: 0.00, right: 0.00, preset: 'C' },
  startPosDirtyLocally: false,
  pickingStartPos: false,
  hoverWorldPt: null,
  activeZoneName: '',
  hoveredZoneId: null,
  wifiNetworks: [],
  publicUrl: '',
  relayEnabled: false,
  simEnabled: false,
  modelsPopulated: false,
  devicesPopulated: false,
  livePinnedItems: [],
  lastPinnedSig: '',
  archiveRun: null,
  // Live drone pose for smooth 30fps radar rendering
  droneTarget: { fwd: 0, right: 0, z: 0, yaw: 0, relHeading: 0, netAheadM: 1.5, roll: 0, pitch: 0, connected: false, inSky: false },
  droneRender: { fwd: 0, right: 0, yaw: 0, relHeading: 0 },
  trail: [],
  gimbalAngle: 10,
  lastBackendMainConnected: false,
  lastBackendOptConnected: false,
  lastLaunchError: '',
  lastLaunchErrorTs: 0,
  streamHealth: {
    main: { bound: false, errored: false, loaded: false, prevBackendConnected: false, pendingReconnect: false, lastReloadTs: 0, healTimer: null },
    opt:  { bound: false, errored: false, loaded: false, prevBackendConnected: false, pendingReconnect: false, lastReloadTs: 0, healTimer: null },
  },
};

/* -------------------- Non-blocking Animated Toasts -------------------- */
function showToast(title, msg = '', kind = 'info', timeoutMs = 3800) {
  const stack = document.getElementById('toastStack');
  if (!stack) return;
  const el = document.createElement('div');
  el.className = `toast ${kind}`;
  const t = document.createElement('div');
  t.className = 'toast-title';
  t.textContent = title;
  el.appendChild(t);
  if (msg) {
    const m = document.createElement('div');
    m.className = 'toast-msg';
    m.textContent = msg;
    el.appendChild(m);
  }
  stack.appendChild(el);
  setTimeout(() => {
    el.style.opacity = '0';
    el.style.transform = 'translateX(20px)';
    el.style.transition = 'all 0.22s ease';
    setTimeout(() => el.remove(), 240);
  }, timeoutMs);
}

function appendConnLog(line) {
  const box = document.getElementById('connectLog');
  if (!box) return;
  const ts = new Date().toLocaleTimeString('ru-RU', { hour12: false });
  box.textContent += `\n[${ts}] ${line}`;
  box.scrollTop = box.scrollHeight;
}

async function apiJson(url, method = 'GET', bodyObj = null) {
  const opts = { method, headers: {} };
  if (bodyObj !== null) {
    opts.headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(bodyObj);
  }
  const resp = await fetch(url, opts);
  const text = await resp.text();
  let data = {};
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = { ok: resp.ok, raw: text };
  }
  if (!resp.ok && data.ok === undefined) {
    data.ok = false;
  }
  data._status = resp.status;
  return data;
}

/* -------------------- Tab Switching -------------------- */
function switchTab(tabName) {
  state.activeTab = tabName;
  document.querySelectorAll('.page-view').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
  const page = document.getElementById(`page-${tabName}`);
  const btn = document.getElementById(`tabBtn-${tabName}`);
  if (page) page.classList.add('active');
  if (btn) btn.classList.add('active');

  if (tabName === 'flight') {
    if (!state.streamsAttached) {
      softRefreshStreams(state.lastBackendMainConnected || state.lastBackendOptConnected || state.simEnabled);
    } else {
      ensureStreamAlive(document.getElementById('streamMain'), '/stream/main', state.lastBackendMainConnected, 'main');
      ensureStreamAlive(document.getElementById('streamOpt'), '/stream/opt', state.lastBackendOptConnected, 'opt');
    }
  }
  if (tabName === 'archive') {
    refreshArchiveRuns();
  }
  if (tabName === 'calib') {
    updateGsdCalculator();
  }
}

/* -------------------- Public URL Pill -------------------- */
function updatePublicUrls(urls) {
  let url = '';
  if (Array.isArray(urls) && urls.length > 0) {
    url = String(urls[0] || '');
  } else if (typeof urls === 'string' && urls.trim()) {
    url = urls.trim();
  }
  const pill = document.getElementById('publicUrlPill');
  const txt = document.getElementById('publicUrlText');
  if (url) {
    state.publicUrl = url;
    txt.textContent = url.replace(/^https?:\/\//, '');
    pill.classList.add('visible');
  } else if (!state.publicUrl) {
    pill.classList.remove('visible');
  }
}

async function copyPublicUrl() {
  if (!state.publicUrl) return;
  try {
    await navigator.clipboard.writeText(state.publicUrl);
    showToast('Ссылка скопирована', state.publicUrl, 'ok', 2500);
  } catch {
    showToast('Публичный адрес', state.publicUrl, 'info', 4000);
  }
}

/* =========================================================================
   TAB 1: WI-FI RADAR, DIRECT BOOTSTRAP, TAILSCALE RELAY & 3D SIMULATOR
   ========================================================================= */
function rssiToLevel(rssi) {
  const v = Number(rssi ?? -90);
  if (v >= -58) return 4;
  if (v >= -68) return 3;
  if (v >= -78) return 2;
  return 1;
}

async function refreshCurrentWifi() {
  try {
    const d = await apiJson('/api/wifi/current');
    document.getElementById('diagSsid').textContent = d.ssid || 'Не подключено';
    document.getElementById('diagIp').textContent = d.ip_en0 || d.local_ip || '—';

    const pingEl = document.getElementById('diagPing');
    pingEl.textContent = d.drone_reachable ? 'ДОСТУПЕН ✓' : 'Нет отклика';
    pingEl.style.color = d.drone_reachable ? '#34d399' : '#f87171';

    const agEl = document.getElementById('diagAgent');
    agEl.textContent = d.agent_alive ? 'АКТИВЕН ✓' : 'Ожидание старта';
    agEl.style.color = d.agent_alive ? '#34d399' : '#fbbf24';

    if (d.public_urls || d.public_url) {
      updatePublicUrls(d.public_urls || d.public_url);
    }
  } catch {
    // quiet network poll retry
  }
}

async function scanWifiNetworks(force = true) {
  const btn = document.getElementById('scanWifiBtn');
  const ind = document.getElementById('wifiRadarIndicator');
  const txt = document.getElementById('wifiRadarText');
  btn.disabled = true;
  ind.classList.add('scanning');
  txt.textContent = 'Сканирование...';
  try {
    const d = await apiJson(force ? '/api/wifi/scan?force=1' : '/api/wifi/scan');
    state.wifiNetworks = Array.isArray(d.networks) ? d.networks : [];
    renderWifiList();
    const dronesFound = state.wifiNetworks.filter(n => n.is_drone).length;
    const srcTag = d.source === 'mac_relay' ? 'Mac · ' : '';
    txt.textContent = dronesFound > 0 ? `${srcTag}Найдено БПЛА: ${dronesFound}` : `${srcTag}Сетей: ${state.wifiNetworks.length}`;
  } catch (err) {
    txt.textContent = 'Ошибка скана';
    appendConnLog(`Ошибка Wi-Fi радара: ${err}`);
  } finally {
    btn.disabled = false;
    ind.classList.remove('scanning');
  }
}

function renderWifiList() {
  const showAll = document.getElementById('showAllWifi').checked;
  const box = document.getElementById('wifiList');
  const list = showAll ? state.wifiNetworks : state.wifiNetworks.filter(n => n.is_drone);

  if (!list.length) {
    box.innerHTML = `
      <div style="padding:18px;text-align:center;color:var(--text-dim);border:1px dashed var(--border);border-radius:11px;">
        Сети дронов <b>PMINI2-* / Pioneer</b> не обнаружены в эфире.<br>
        <span style="font-size:11.5px;color:var(--text-muted);">Включите питание борта, нажмите «↻ Сканировать», отметьте «Показать все сети» или запустите 3D-симулятор справа.</span>
      </div>`;
    return;
  }

  box.innerHTML = '';
  for (const net of list) {
    const lvl = rssiToLevel(net.rssi);
    const card = document.createElement('div');
    card.className = `wifi-card${net.is_drone ? ' is-drone' : ''}`;

    const left = document.createElement('div');
    left.className = 'wifi-meta';

    const bars = document.createElement('div');
    bars.className = `signal-bars lvl-${lvl}`;
    bars.title = `Уровень сигнала: ${net.rssi} dBm`;
    bars.innerHTML = '<span></span><span></span><span></span><span></span>';

    const info = document.createElement('div');
    const title = document.createElement('div');
    title.style.cssText = 'font-weight:700;font-size:13.5px;display:flex;align-items:center;gap:7px;';
    title.textContent = net.ssid;
    if (net.is_drone) {
      const b = document.createElement('span');
      b.className = 'badge emerald';
      b.style.cssText = 'font-size:10px;padding:1px 7px;';
      b.textContent = 'БПЛА ГЕОСКАН';
      title.appendChild(b);
    }

    const sub = document.createElement('div');
    sub.className = 'mono';
    sub.style.cssText = 'font-size:11px;color:var(--text-dim);margin-top:2px;';
    sub.textContent = `RSSI: ${net.rssi} dBm · Канал Wi-Fi`;

    info.appendChild(title);
    info.appendChild(sub);
    left.appendChild(bars);
    left.appendChild(info);

    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = `btn ${net.is_drone ? 'emerald' : 'ghost'} sm`;
    btn.textContent = 'Подключиться';
    btn.onclick = () => connectWifiThenBootstrap(net.ssid);

    card.appendChild(left);
    card.appendChild(btn);
    box.appendChild(card);
  }
}

async function connectWifiThenBootstrap(ssid) {
  const password = document.getElementById('wifiPass').value;
  appendConnLog(`Подключение Wi-Fi адаптера к сети «${ssid}»...`);
  showToast('Подключение к Wi-Fi', `Сеть: ${ssid}`, 'info');
  try {
    const res = await apiJson('/api/wifi/connect', 'POST', { ssid, password });
    if (!res.ok) {
      appendConnLog(`Ошибка Wi-Fi: ${res.error || 'не удалось подключиться'}`);
      showToast('Ошибка Wi-Fi', res.error || 'Проверьте пароль сети', 'err');
      return;
    }
    appendConnLog(`Wi-Fi «${ssid}» подключён. Запуск бортового агента...`);
    await refreshCurrentWifi();
    await connectDroneDirect(true);
  } catch (err) {
    appendConnLog(`Сбой запроса Wi-Fi: ${err}`);
    showToast('Ошибка сети', String(err), 'err');
  }
}

async function quickReconnectDrone() {
  const b1 = document.getElementById('toolbarQuickReconnectBtn');
  const b2 = document.getElementById('btnQuickReconnectBanner');
  [b1, b2].forEach(b => { if (b) b.disabled = true; });
  if (b2) b2.textContent = '⏳ Поиск БПЛА в Wi-Fi и запуск камер...';
  showToast('⚡ Авто-переподключение БПЛА', 'Подключаю Mac к Wi-Fi дрона и запускаю агент + 2 камеры...', 'info', 5000);
  appendConnLog('Запуск авто-переподключения БПЛА после смены АКБ...');
  try {
    const wifiPass = document.getElementById('wifiPass')?.value || 'geoscan123';
    const sshPass = document.getElementById('sshPass')?.value || 'geoscan123';
    const res = await apiJson('/api/drone/quick_reconnect', 'POST', { wifi_pass: wifiPass, ssh_pass: sshPass });
    if (!res.ok) {
      appendConnLog(`Ошибка авто-реконнекта: ${res.error || 'борт не найден'}`);
      showToast('Не удалось подключиться', res.error || 'Проверьте, что аккумулятор вставлен и дрон мигает', 'err', 5500);
      return;
    }
    const ssidInfo = res.ssid ? ` (${res.ssid})` : '';
    appendConnLog(`Борт переподключён${ssidInfo}! Камеры и агент активны.`);
    showToast('БПЛА снова на связи ✓', `Подключено${ssidInfo} · Потоки MAIN и OPT обновлены`, 'ok', 4200);
    // Синхронизируем выбранную точку старта на свежезапущенный борт
    await pushStartPointToDrone(true);
    softRefreshStreams(true);
    await pollLiveState();
  } catch (err) {
    showToast('Сбой переподключения', String(err), 'err');
  } finally {
    [b1, b2].forEach(b => { if (b) b.disabled = false; });
    if (b2) b2.textContent = '⚡ Переподключить дрон в 1 клик';
  }
}

function updateStartPosUi() {
  const sf = Number(state.startPos.fwd || 0);
  const sr = Number(state.startPos.right || 0);
  const badge = document.getElementById('startPosBadge');
  if (badge) {
    badge.textContent = `H: (${sf >= 0 ? '+' : ''}${sf.toFixed(2)}, ${sr >= 0 ? '+' : ''}${sr.toFixed(2)}) м`;
  }
  const sel = document.getElementById('startPosSelect');
  if (sel && sel.value !== state.startPos.preset) {
    sel.value = state.startPos.preset;
  }
  const pickBtn = document.getElementById('pickStartBtn');
  if (pickBtn) {
    pickBtn.classList.toggle('active', state.pickingStartPos);
    pickBtn.textContent = state.pickingStartPos ? '🎯 Кликните на радар...' : '🎯 Клик на радаре';
  }
}

async function pushStartPointToDrone(silent = false) {
  const fwd = Number(state.startPos.fwd.toFixed(3));
  const right = Number(state.startPos.right.toFixed(3));
  if (!state.droneTarget.inSky) {
    state.droneTarget.fwd = fwd;
    state.droneTarget.right = right;
  }
  try {
    const res = await apiJson('/api/drone/flight/start_point', 'POST', {
      fwd,
      right,
      start_pos: { fwd, right },
    });
    if (!silent && res.ok) {
      showToast(
        'Точка старта установлена 📍',
        `Старт и посадка: fwd=${fwd >= 0 ? '+' : ''}${fwd.toFixed(2)} м, right=${right >= 0 ? '+' : ''}${right.toFixed(2)} м`,
        'ok',
        2600
      );
    }
  } catch {
    // will also be sent inside /api/drone/mission/start payload
  }
}

function setArbitraryStartPos(fwd, right, presetKey = 'CUSTOM', notify = true) {
  const cf = Math.max(-0.85, Math.min(0.85, Number(fwd) || 0));
  const cr = Math.max(-0.85, Math.min(0.85, Number(right) || 0));
  state.startPos = { fwd: cf, right: cr, preset: presetKey };
  state.startPosDirtyLocally = true;
  state.pickingStartPos = false;
  updateStartPosUi();
  pushStartPointToDrone(!notify);
}

function onStartPresetChange(val) {
  if (val === 'CUSTOM') {
    togglePickStartMode(true);
    return;
  }
  const p = START_PRESETS[val];
  if (p) {
    setArbitraryStartPos(p.fwd, p.right, val, true);
  }
}

function togglePickStartMode(forceOn = null) {
  state.pickingStartPos = forceOn !== null ? Boolean(forceOn) : !state.pickingStartPos;
  updateStartPosUi();
  if (state.pickingStartPos) {
    showToast('Укажите точку старта 🎯', 'Кликните на радаре 3×3 м в то место клетки, куда вы поставили дрон', 'info', 3400);
  }
}

async function connectDroneDirect(autoOpenFlight = true) {
  const host = document.getElementById('droneHost').value.trim() || '10.42.0.1';
  const sshPass = document.getElementById('sshPass').value;
  const btn = document.getElementById('directConnectBtn');
  btn.disabled = true;
  const origLabel = btn.textContent;
  btn.textContent = '⏳ Инициализация борта и двух камер...';
  appendConnLog(`SSH-инициализация борта ${host} (загрузка агента, медиа-сервера и камер)...`);

  try {
    const res = await apiJson('/api/drone/connect', 'POST', { host, ssh_pass: sshPass });
    if (!res.ok) {
      appendConnLog(`Ошибка инициализации борта: ${res.error || 'нет ответа'}`);
      showToast('Борт недоступен', res.error || `Проверьте связь с ${host}`, 'err');
      return;
    }
    appendConnLog(`Борт ${host} подключён! Агент и видеопотоки активны.`);
    showToast('Борт подключён', `Связь с ${host} установлена, открываю полётную панель`, 'ok');
    softRefreshStreams(true);
    if (autoOpenFlight) {
      switchTab('flight');
    }
  } catch (err) {
    appendConnLog(`Исключение подключения: ${err}`);
    showToast('Ошибка связи', String(err), 'err');
  } finally {
    btn.disabled = false;
    btn.textContent = origLabel;
  }
}

async function toggleCloudRelay() {
  const serverUrl = document.getElementById('relayUrlInput').value.trim();
  const targetState = !state.relayEnabled;
  appendConnLog(`${targetState ? 'Включение' : 'Остановка'} облачной трансляции -> ${serverUrl}`);
  try {
    const res = await apiJson('/api/relay/client', 'POST', {
      enabled: targetState,
      server_url: serverUrl,
    });
    if (res._status === 404) {
      showToast('Облачный модуль', 'Эндпоинт /api/relay/client не активен на данном узле', 'warn');
      return;
    }
    state.relayEnabled = Boolean(res.enabled ?? targetState);
    syncRelayUi();
    showToast(
      state.relayEnabled ? 'Облачный мост активен' : 'Облачный мост остановлен',
      state.relayEnabled ? `Трансляция в ${serverUrl}` : 'Передача телеметрии и камер завершена',
      state.relayEnabled ? 'ok' : 'info'
    );
  } catch (err) {
    showToast('Ошибка облачного релея', String(err), 'err');
  }
}

function syncRelayUi(pushFps = null) {
  const btn = document.getElementById('relayToggleBtn');
  if (btn) {
    btn.textContent = state.relayEnabled ? '⏹ Остановить трансляцию в облако' : '☁ Транслировать дрон в облако';
    btn.className = state.relayEnabled ? 'btn amber' : 'btn cyan';
  }
  if (pushFps !== null) {
    document.getElementById('relayFpsBadge').textContent = `Push: ${Number(pushFps).toFixed(1)} FPS`;
  }
}

async function toggleSimulator() {
  const targetState = !state.simEnabled;
  appendConnLog(`${targetState ? 'Запуск' : 'Остановка'} интерактивного 3D-симулятора БПЛА...`);
  try {
    const res = await apiJson('/api/sim/toggle', 'POST', { enabled: targetState });
    if (res._status === 404) {
      showToast('Симулятор', 'Эндпоинт /api/sim/toggle недоступен', 'warn');
      return;
    }
    state.simEnabled = Boolean(res.enabled ?? res.sim_enabled ?? targetState);
    syncSimUi();
    softRefreshStreams(state.simEnabled);
    if (state.simEnabled) {
      showToast('3D-Симулятор запущен', 'Две виртуальные камеры, подвес и YOLO26 готовы к полёту!', 'ok');
      switchTab('flight');
    } else {
      showToast('3D-Симулятор выключен', 'Переключено на ожидание физического борта', 'info');
    }
  } catch (err) {
    showToast('Ошибка симулятора', String(err), 'err');
  }
}

function syncSimUi() {
  const btn = document.getElementById('simToggleBtn');
  if (!btn) return;
  btn.textContent = state.simEnabled
    ? '⏹ Выключить 3D-симулятор дрона'
    : '🎮 Интерактивный 3D-симулятор дрона (без железа)';
  btn.className = state.simEnabled ? 'btn emerald' : 'btn violet';
}

/* =========================================================================
   TAB 2: DUAL-CAMERA VIEWPORT, PIP DRAG/SWAP, HUD & LIVE YOLO26
   ========================================================================= */
function setCamLayout(mode) {
  state.camLayout = mode;
  const vp = document.getElementById('dualViewport');
  vp.classList.remove('layout-split', 'layout-pip', 'layout-main', 'layout-opt');
  vp.classList.add(`layout-${mode}`);

  ['split', 'pip', 'main', 'opt'].forEach(m => {
    const b = document.getElementById(`modeBtn-${m}`);
    if (b) b.classList.toggle('active', m === mode);
  });

  // Reset inline drag coordinates when leaving PiP
  const pMain = document.getElementById('paneMain');
  const pOpt = document.getElementById('paneOpt');
  if (mode !== 'pip') {
    [pMain, pOpt].forEach(p => {
      p.style.left = '';
      p.style.top = '';
      p.style.right = '';
      p.style.bottom = '';
    });
  } else {
    applyPipClasses();
  }
}

function applyPipClasses() {
  const pMain = document.getElementById('paneMain');
  const pOpt = document.getElementById('paneOpt');
  const mainIsPrimary = state.pipPrimary === 'main';
  pMain.classList.toggle('pip-primary', mainIsPrimary);
  pMain.classList.toggle('pip-inset', !mainIsPrimary);
  pOpt.classList.toggle('pip-primary', !mainIsPrimary);
  pOpt.classList.toggle('pip-inset', mainIsPrimary);
  [pMain, pOpt].forEach(p => {
    if (p.classList.contains('pip-primary')) {
      p.style.left = '';
      p.style.top = '';
      p.style.right = '';
      p.style.bottom = '';
    }
  });
}

function swapPipPrimary(ev) {
  if (ev) ev.stopPropagation();
  state.pipPrimary = state.pipPrimary === 'main' ? 'opt' : 'main';
  applyPipClasses();
}

// Draggable PiP inset inside #dualViewport
(function initPipDrag() {
  let dragging = false;
  let moved = false;
  let startX = 0, startY = 0, origLeft = 0, origTop = 0;
  let targetEl = null;

  const vp = document.getElementById('dualViewport');
  vp.addEventListener('pointerdown', e => {
    if (state.camLayout !== 'pip') return;
    if (e.target.closest('.pip-swap-btn')) return;
    const inset = e.target.closest('.cam-pane.pip-inset');
    if (!inset) return;
    dragging = true;
    moved = false;
    targetEl = inset;
    const vpRect = vp.getBoundingClientRect();
    const inRect = inset.getBoundingClientRect();
    startX = e.clientX;
    startY = e.clientY;
    origLeft = inRect.left - vpRect.left;
    origTop = inRect.top - vpRect.top;
    inset.setPointerCapture(e.pointerId);
  });

  vp.addEventListener('pointermove', e => {
    if (!dragging || !targetEl) return;
    const dx = e.clientX - startX;
    const dy = e.clientY - startY;
    if (Math.abs(dx) > 4 || Math.abs(dy) > 4) moved = true;
    if (!moved) return;
    const vpRect = vp.getBoundingClientRect();
    const maxL = Math.max(8, vpRect.width - targetEl.offsetWidth - 8);
    const maxT = Math.max(8, vpRect.height - targetEl.offsetHeight - 8);
    const nextL = Math.min(maxL, Math.max(8, origLeft + dx));
    const nextT = Math.min(maxT, Math.max(8, origTop + dy));
    targetEl.style.right = 'auto';
    targetEl.style.bottom = 'auto';
    targetEl.style.left = `${nextL}px`;
    targetEl.style.top = `${nextT}px`;
  });

  vp.addEventListener('pointerup', e => {
    if (!dragging) return;
    dragging = false;
    if (targetEl) {
      try { targetEl.releasePointerCapture(e.pointerId); } catch {}
    }
    // Click without drag swaps primary & inset!
    if (!moved) {
      swapPipPrimary();
    }
    targetEl = null;
  });
})();

function toggleHudOverlay() {
  state.hudVisible = !state.hudVisible;
  document.getElementById('dualViewport').classList.toggle('hud-off', !state.hudVisible);
  document.getElementById('hudToggleBtn').classList.toggle('active', state.hudVisible);
}

function toggleViewportFullscreen() {
  const vp = document.getElementById('dualViewport');
  if (!document.fullscreenElement) {
    vp.requestFullscreen?.();
  } else {
    document.exitFullscreen?.();
  }
}

const STREAM_HEAL_COOLDOWN_MS = 3500;

function bindStreamHandlers(imgEl, baseUrl, key) {
  if (!imgEl) return null;
  if (!state.streamHealth[key]) {
    state.streamHealth[key] = {
      bound: false,
      errored: false,
      loaded: false,
      prevBackendConnected: false,
      pendingReconnect: false,
      lastReloadTs: 0,
      healTimer: null,
    };
  }
  const h = state.streamHealth[key];
  if (h.bound) return h;
  h.bound = true;
  const standbyId = key === 'opt' ? 'standbyOpt' : 'standbyMain';

  imgEl.onload = () => {
    h.loaded = true;
    h.errored = false;
    document.getElementById(standbyId)?.classList.add('hidden');
  };

  imgEl.onerror = () => {
    h.errored = true;
    h.loaded = false;
    document.getElementById(standbyId)?.classList.remove('hidden');
    if (!h.healTimer) {
      const elapsed = Date.now() - h.lastReloadTs;
      const waitMs = Math.max(250, STREAM_HEAL_COOLDOWN_MS - elapsed);
      h.healTimer = setTimeout(() => {
        h.healTimer = null;
        const backendUp = key === 'opt'
          ? (state.lastBackendOptConnected || state.simEnabled)
          : (state.lastBackendMainConnected || state.simEnabled);
        if (h.errored && (backendUp || state.activeTab === 'flight')) {
          ensureStreamAlive(imgEl, baseUrl, backendUp, key);
        }
      }, waitMs);
    }
  };

  return h;
}

function ensureStreamAlive(imgEl, baseUrl, isBackendConnected, key) {
  if (!imgEl) return;
  const h = bindStreamHandlers(imgEl, baseUrl, key);
  if (!h) return;

  const connected = Boolean(isBackendConnected);
  const justConnected = connected && !h.prevBackendConnected;
  if (!connected) {
    h.prevBackendConnected = false;
  } else if (justConnected) {
    h.prevBackendConnected = true;
    h.pendingReconnect = true;
  }

  const standbyEl = document.getElementById(key === 'opt' ? 'standbyOpt' : 'standbyMain');
  if (imgEl.naturalWidth > 0 && !h.errored) {
    standbyEl?.classList.add('hidden');
  } else if (!connected && (h.errored || imgEl.naturalWidth === 0)) {
    standbyEl?.classList.remove('hidden');
  }

  const hasSrc = Boolean(imgEl.getAttribute('src'));
  const needsReload =
    h.pendingReconnect ||
    (connected && (!hasSrc || imgEl.naturalWidth === 0 || h.errored)) ||
    (h.errored && state.activeTab === 'flight');

  if (!needsReload) return;

  const now = Date.now();
  if (now - h.lastReloadTs < STREAM_HEAL_COOLDOWN_MS) {
    return;
  }

  h.lastReloadTs = now;
  h.pendingReconnect = false;
  h.errored = false;
  state.streamsAttached = true;
  imgEl.src = `${baseUrl}?t=${now}`;
}

function softRefreshStreams(expectConnected = true, forceManual = false) {
  const now = Date.now();
  const imgMain = document.getElementById('streamMain');
  const imgOpt = document.getElementById('streamOpt');
  state.streamsAttached = true;

  for (const [imgEl, baseUrl, key] of [
    [imgMain, '/stream/main', 'main'],
    [imgOpt, '/stream/opt', 'opt'],
  ]) {
    if (!imgEl) continue;
    const h = bindStreamHandlers(imgEl, baseUrl, key);
    if (!forceManual && h && (now - h.lastReloadTs < 600)) {
      continue;
    }
    if (h) {
      if (h.healTimer) {
        clearTimeout(h.healTimer);
        h.healTimer = null;
      }
      h.lastReloadTs = now;
      h.errored = false;
      h.pendingReconnect = false;
      h.prevBackendConnected = Boolean(expectConnected);
    }
    imgEl.src = `${baseUrl}?t=${now}`;
  }
}

function reconnectStreams(silent = false) {
  const expectUp = Boolean(state.lastBackendMainConnected || state.lastBackendOptConnected || state.simEnabled);
  softRefreshStreams(expectUp, true);
  if (!silent) {
    showToast('Видеопотоки обновлены', 'Переподключение /stream/main и /stream/opt', 'info', 2200);
  }
}

async function pushVisionConfig() {
  const target = document.getElementById('yoloTarget').value;
  const payload = {
    enabled: document.getElementById('yoloEnabled').checked,
    camera_target: target,
    target: target,
    weights: document.getElementById('yoloWeights').value,
    device: document.getElementById('yoloDevice').value,
    conf: Number(document.getElementById('yoloConf').value),
    trash_only: document.getElementById('trashOnly').checked,
    auto_pin: document.getElementById('autoPin').checked,
  };
  try {
    await apiJson('/api/vision/config', 'POST', payload);
  } catch (err) {
    showToast('Ошибка настройки YOLO26', String(err), 'err');
  }
}

async function pinTrashToMap() {
  try {
    const res = await apiJson('/api/vision/pin', 'POST', {});
    if (!res.ok) {
      showToast('Снимок не зафиксирован', res.error || 'Нет активного видеокадра', 'warn');
      return;
    }
    const items = res.items || [];
    state.livePinnedItems = items;
    renderPinnedCrops(items);
    showToast('Объекты нанесены на карту', `Добавлено находок: ${res.added ?? items.length}`, 'ok');
  } catch (err) {
    showToast('Ошибка фиксации', String(err), 'err');
  }
}

async function clearLivePinned() {
  try {
    await apiJson('/api/vision/clear', 'POST', {});
    state.livePinnedItems = [];
    state.lastPinnedSig = '';
    renderPinnedCrops([]);
    showToast('Карта сессии очищена', 'Все оперативные метки мусора сброшены', 'info', 2200);
  } catch (err) {
    showToast('Ошибка очистки', String(err), 'err');
  }
}

function getItemCoords(it) {
  const fwd = typeof it.fwd_m === 'number' ? it.fwd_m : Number(it.y_m ?? 0);
  const right = typeof it.right_m === 'number' ? it.right_m : Number(it.x_m ?? 0);
  const x = typeof it.x_m === 'number' ? it.x_m : right;
  const y = typeof it.y_m === 'number' ? it.y_m : fwd;
  return { fwd, right, x, y };
}

function renderPinnedCrops(items) {
  document.getElementById('pinnedCountLabel').textContent = String(items.length);
  const wrap = document.getElementById('cropsCarousel');
  if (!items.length) {
    wrap.innerHTML = '<span style="font-size:12px;color:var(--text-muted);">Нажмите «📸 Зафиксировать мусор на карте» или включите «Авто-пин на карту» для сбора кропов с координатами.</span>';
    return;
  }
  wrap.innerHTML = '';
  for (const it of items) {
    const cls = it.class || it.class_name || 'trash';
    const conf = Number((it.conf ?? it.confidence ?? 0) * 100).toFixed(0);
    const cam = (it.camera || it.source || 'MAIN').toUpperCase();
    const c = getItemCoords(it);
    const card = document.createElement('div');
    card.className = 'crop-item';

    if (it.crop_url || it.crop_icon) {
      const img = document.createElement('img');
      img.src = it.crop_url || it.crop_icon;
      img.alt = cls;
      card.appendChild(img);
    }

    const title = document.createElement('div');
    title.style.cssText = 'font-weight:700;color:#fff;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;';
    title.textContent = `#${it.id} ${cls} (${conf}%)`;

    const coords = document.createElement('div');
    coords.className = 'mono';
    coords.style.cssText = 'color:var(--cyan);font-size:10px;margin-top:2px;';
    coords.textContent = `(${c.fwd.toFixed(2)}, ${c.right.toFixed(2)}) м`;

    const meta = document.createElement('div');
    meta.className = 'mono';
    meta.style.cssText = 'color:var(--text-muted);font-size:9.5px;margin-top:1px;';
    meta.textContent = `[${cam}] ${it.time || ''}`;

    card.appendChild(title);
    card.appendChild(coords);
    card.appendChild(meta);
    wrap.appendChild(card);
  }
}

function downloadBlob(filename, mime, content) {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function buildGeoJSONFromItems(items, runName = 'live_session') {
  return JSON.stringify({
    type: 'FeatureCollection',
    name: `tsundere_waste_map_${runName}`,
    features: items.map(it => {
      const c = getItemCoords(it);
      return {
        type: 'Feature',
        geometry: { type: 'Point', coordinates: [Number(c.x.toFixed(3)), Number(c.y.toFixed(3))] },
        properties: {
          id: it.id,
          class_name: it.class || it.class_name || 'waste',
          confidence: Number((it.conf ?? it.confidence ?? 0).toFixed(3)),
          fwd_m: Number(c.fwd.toFixed(3)),
          right_m: Number(c.right.toFixed(3)),
          camera: it.camera || it.source || 'MAIN',
          observations: it.observations || 1,
          time: it.time || '',
        },
      };
    }),
  }, null, 2);
}

function buildCSVFromItems(items) {
  const header = 'id,class_name,confidence,x_m,y_m,fwd_m,right_m,camera,observations,time';
  const rows = items.map(it => {
    const c = getItemCoords(it);
    const cls = String(it.class || it.class_name || 'waste').replace(/,/g, ' ');
    const conf = Number(it.conf ?? it.confidence ?? 0).toFixed(3);
    const cam = it.camera || it.source || 'MAIN';
    return `${it.id},${cls},${conf},${c.x.toFixed(3)},${c.y.toFixed(3)},${c.fwd.toFixed(3)},${c.right.toFixed(3)},${cam},${it.observations || 1},${it.time || ''}`;
  });
  return [header, ...rows].join('\n');
}

function exportLiveGeoJSON() {
  if (!state.livePinnedItems.length) {
    showToast('Нет данных для экспорта', 'Сначала зафиксируйте объекты мусора на карте', 'warn');
    return;
  }
  downloadBlob(`tsundere_live_map_${Date.now()}.geojson`, 'application/geo+json;charset=utf-8', buildGeoJSONFromItems(state.livePinnedItems));
  showToast('GeoJSON сохранён', `Экспортировано объектов: ${state.livePinnedItems.length}`, 'ok');
}

function exportLiveCSV() {
  if (!state.livePinnedItems.length) {
    showToast('Нет данных для экспорта', 'Сначала зафиксируйте объекты мусора на карте', 'warn');
    return;
  }
  downloadBlob(`tsundere_live_map_${Date.now()}.csv`, 'text/csv;charset=utf-8', buildCSVFromItems(state.livePinnedItems));
  showToast('CSV сохранён', `Экспортировано строк: ${state.livePinnedItems.length}`, 'ok');
}

/* =========================================================================
   SERVO GIMBAL VISUAL CONTROLLER (-80°..+30°) & SWEEP TEST
   ========================================================================= */
function previewGimbalAngle(deg) {
  const clamped = Math.max(-80, Math.min(30, Math.round(Number(deg))));
  state.gimbalAngle = clamped;
  const txt = `${clamped > 0 ? '+' : ''}${clamped}°`;
  document.getElementById('gimbalDegBadge').textContent = txt;
  document.getElementById('hudGimbalTag').textContent = clamped >= -15 ? `КУРС ${txt} (ПРЯМО)` : `ПОДВЕС ${txt}`;
  document.getElementById('gimbalSlider').value = String(clamped);
  // In SVG coordinates (+X right, +Y down), negative gimbal pitch (-80° down) rotates clockwise (+80°)
  const svgCone = document.getElementById('svgGimbalCone');
  if (svgCone) {
    svgCone.setAttribute('transform', `translate(82, 40) rotate(${-clamped})`);
  }
}

async function setGimbalAngle(deg) {
  previewGimbalAngle(deg);
  try {
    const res = await apiJson('/api/drone/gimbal', 'POST', { angle: state.gimbalAngle });
    if (!res.ok) {
      showToast('Сервопривод', res.error || 'Не удалось установить угол подвеса', 'warn');
    }
  } catch (err) {
    showToast('Ошибка связи с подвесом', String(err), 'err');
  }
}

// Interactive vertical drag directly on the SVG gimbal diagram
(function initGimbalSvgDrag() {
  const box = document.getElementById('gimbalSvgBox');
  let active = false;
  const angleFromEvent = e => {
    const rect = box.getBoundingClientRect();
    const relY = (e.clientY - rect.top) / Math.max(1, rect.height); // 0 top (+30°) .. 1 bottom (-80°)
    return Math.round(30 - Math.min(1, Math.max(0, relY)) * 110);
  };
  box.addEventListener('pointerdown', e => {
    active = true;
    box.setPointerCapture(e.pointerId);
    previewGimbalAngle(angleFromEvent(e));
  });
  box.addEventListener('pointermove', e => {
    if (!active) return;
    previewGimbalAngle(angleFromEvent(e));
  });
  box.addEventListener('pointerup', e => {
    if (!active) return;
    active = false;
    try { box.releasePointerCapture(e.pointerId); } catch {}
    setGimbalAngle(angleFromEvent(e));
  });
})();

async function runGimbalSweep() {
  showToast('Тест сервопривода', 'Прогон углов подвеса: +10° → −45° → −80°', 'info', 3200);
  appendConnLog('Запуск теста сервопривода камеры (+10° -> -45° -> -80°)...');
  try {
    const res = await apiJson('/api/drone/gimbal/sweep', 'POST', {});
    if (res._status === 404) {
      // Graceful sequential fallback if endpoint not present
      for (const a of [10, -45, -80]) {
        await setGimbalAngle(a);
        await new Promise(r => setTimeout(r, 650));
      }
      showToast('Тест сервопривода завершён', 'Камера возвращена в рабочий угол −80°', 'ok');
      return;
    }
    if (!res.ok) {
      showToast('Ошибка теста привода', res.error || 'Борт не ответил', 'err');
      return;
    }
    // Animate preview cone synchronously
    previewGimbalAngle(10);
    setTimeout(() => previewGimbalAngle(-45), 550);
    setTimeout(() => previewGimbalAngle(-80), 1150);
    showToast('Сервопривод исправен ✓', 'Цикл +10° → −45° → −80° выполнен успешно', 'ok');
  } catch (err) {
    showToast('Ошибка теста подвеса', String(err), 'err');
  }
}

/* =========================================================================
   NOSE-ALIGNED 3x3 CAGE RADAR (3.0 x 3.0 m) & ZONE MISSION CONTROLS
   ========================================================================= */
function renderZoneMatrix() {
  const mat = document.getElementById('zoneMatrix');
  mat.innerHTML = '';
  document.getElementById('zonesCountBadge').textContent = `Зон: ${state.selectedZones.length}`;

  for (const z of NOSE_ZONES) {
    const orderIdx = state.selectedZones.indexOf(z.id);
    const btn = document.createElement('button');
    btn.type = 'button';
    const isCurrent = state.activeZoneName && (state.activeZoneName === z.name || state.activeZoneName === z.id);
    btn.className = `z-pill${orderIdx >= 0 ? ' selected' : ''}${isCurrent ? ' active-now' : ''}`;
    const fwdStr = (z.fwd >= 0 ? '+' : '') + z.fwd.toFixed(2);
    const rgtStr = (z.right >= 0 ? '+' : '') + z.right.toFixed(2);
    btn.innerHTML = `${z.short}${orderIdx >= 0 ? ` <span style="color:var(--cyan);">#${orderIdx + 1}</span>` : ''}<small>F:${fwdStr} R:${rgtStr}</small>`;
    btn.onclick = () => toggleZoneSelection(z.id);
    mat.appendChild(btn);
  }
}

function toggleZoneSelection(zoneId) {
  const idx = state.selectedZones.indexOf(zoneId);
  if (idx >= 0) {
    state.selectedZones.splice(idx, 1);
  } else {
    state.selectedZones.push(zoneId);
  }
  renderZoneMatrix();
}

function applyZonePreset(preset) {
  if (preset === 'center') {
    state.selectedZones = ['C'];
  } else if (preset === 'patrol') {
    // Прямо к передней сетке -> разворот на месте вдоль всех 4 сеток -> проход через центр -> возврат на старт
    state.selectedZones = ['F', 'FR', 'BR', 'BL', 'FL', 'C'];
  } else if (preset === 'cross5') {
    state.selectedZones = ['C', 'F', 'R', 'B', 'L'];
  } else if (preset === 'square5') {
    state.selectedZones = ['C', 'FL', 'FR', 'BR', 'BL'];
  } else if (preset === 'snake9') {
    state.selectedZones = ['FL', 'F', 'FR', 'R', 'C', 'L', 'BL', 'B', 'BR'];
  }
  renderZoneMatrix();
}

// High-DPI Interactive 2D Cage Radar Canvas (3.0 x 3.0 m, ±1.50 m)
(function initCageRadarCanvas() {
  const canvas = document.getElementById('cageRadarCanvas');
  if (!canvas) return;
  const ctx = canvas.getContext('2d');
  const HALF_CAGE_M = 1.50;

  function worldToPx(fwd, right, size) {
    const pad = 22;
    const usable = size - pad * 2;
    // right: -1.50 (left) .. +1.50 (right); fwd: +1.50 (top) .. -1.50 (bottom)
    const px = pad + ((right + HALF_CAGE_M) / (HALF_CAGE_M * 2)) * usable;
    const py = pad + ((HALF_CAGE_M - fwd) / (HALF_CAGE_M * 2)) * usable;
    return [px, py];
  }

  function pxToWorld(px, py, size) {
    const pad = 22;
    const usable = size - pad * 2;
    const right = ((px - pad) / usable) * (HALF_CAGE_M * 2) - HALF_CAGE_M;
    const fwd = HALF_CAGE_M - ((py - pad) / usable) * (HALF_CAGE_M * 2);
    return { fwd, right };
  }

  function findNearestZone(fwd, right) {
    let best = null;
    let bestD = 0.27;
    for (const z of NOSE_ZONES) {
      const d = Math.hypot(fwd - z.fwd, right - z.right);
      if (d < bestD) {
        bestD = d;
        best = z;
      }
    }
    return best;
  }

  canvas.addEventListener('pointermove', e => {
    const rect = canvas.getBoundingClientRect();
    const w = pxToWorld(e.clientX - rect.left, e.clientY - rect.top, rect.width);
    state.hoverWorldPt = {
      fwd: Math.max(-0.85, Math.min(0.85, w.fwd)),
      right: Math.max(-0.85, Math.min(0.85, w.right)),
    };
    const z = findNearestZone(w.fwd, w.right);
    state.hoveredZoneId = z ? z.id : null;
    canvas.style.cursor = (state.pickingStartPos || e.shiftKey) ? 'crosshair' : 'pointer';
  });

  canvas.addEventListener('pointerleave', () => {
    state.hoveredZoneId = null;
    state.hoverWorldPt = null;
  });

  canvas.addEventListener('click', e => {
    const rect = canvas.getBoundingClientRect();
    const w = pxToWorld(e.clientX - rect.left, e.clientY - rect.top, rect.width);
    if (state.pickingStartPos || e.shiftKey) {
      setArbitraryStartPos(w.fwd, w.right, 'CUSTOM', true);
      return;
    }
    const z = findNearestZone(w.fwd, w.right);
    if (z) toggleZoneSelection(z.id);
  });

  function drawFrame() {
    const dpr = window.devicePixelRatio || 1;
    const cssSize = canvas.clientWidth || 340;
    if (canvas.width !== Math.round(cssSize * dpr) || canvas.height !== Math.round(cssSize * dpr)) {
      canvas.width = Math.round(cssSize * dpr);
      canvas.height = Math.round(cssSize * dpr);
    }
    ctx.save();
    ctx.scale(dpr, dpr);
    const S = cssSize;
    ctx.clearRect(0, 0, S, S);

    // Background radial glow
    const bgGrad = ctx.createRadialGradient(S / 2, S / 2, 12, S / 2, S / 2, S * 0.65);
    bgGrad.addColorStop(0, '#0b1533');
    bgGrad.addColorStop(1, '#040714');
    ctx.fillStyle = bgGrad;
    ctx.fillRect(0, 0, S, S);

    // Outer 3.0 x 3.0 m Net Boundary (±1.50 m)
    const [xMin, yTop] = worldToPx(1.50, -1.50, S);
    const [xMax, yBot] = worldToPx(-1.50, 1.50, S);
    ctx.strokeStyle = 'rgba(148, 163, 204, 0.38)';
    ctx.lineWidth = 1.5;
    ctx.strokeRect(xMin, yTop, xMax - xMin, yBot - yTop);

    // Subtle 0.50m metric grid lines
    ctx.strokeStyle = 'rgba(120, 150, 255, 0.09)';
    ctx.lineWidth = 1;
    for (let m = -1.0; m <= 1.01; m += 0.5) {
      const [gx] = worldToPx(0, m, S);
      const [, gy] = worldToPx(m, 0, S);
      ctx.beginPath(); ctx.moveTo(gx, yTop); ctx.lineTo(gx, yBot); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(xMin, gy); ctx.lineTo(xMax, gy); ctx.stroke();
    }

    // Red Geofence Wall (±0.85 m)
    const [gfL, gfT] = worldToPx(0.85, -0.85, S);
    const [gfR, gfB] = worldToPx(-0.85, 0.85, S);
    ctx.save();
    ctx.strokeStyle = 'rgba(239, 68, 68, 0.68)';
    ctx.lineWidth = 1.5;
    ctx.setLineDash([6, 4]);
    ctx.strokeRect(gfL, gfT, gfR - gfL, gfB - gfT);
    ctx.restore();

    // Axis labels
    ctx.font = '600 9.5px "JetBrains Mono", monospace';
    ctx.fillStyle = 'rgba(252, 165, 165, 0.82)';
    ctx.fillText('ГЕОФЕНСИНГ ±0.85м', gfL + 5, gfT + 12);
    ctx.fillStyle = 'rgba(148, 163, 204, 0.6)';
    ctx.fillText('СЕТКА ±1.50м', xMin + 5, yBot - 6);

    // Draw 9 clickable Nose-Aligned Zones
    const cellHalfPx = ((gfR - gfL) / 1.70) * 0.21;
    for (const z of NOSE_ZONES) {
      const [zx, zy] = worldToPx(z.fwd, z.right, S);
      const idx = state.selectedZones.indexOf(z.id);
      const isCur = state.activeZoneName && (state.activeZoneName === z.name || state.activeZoneName === z.id);
      const isHov = state.hoveredZoneId === z.id;

      ctx.beginPath();
      ctx.roundRect(zx - cellHalfPx, zy - cellHalfPx, cellHalfPx * 2, cellHalfPx * 2, 7);
      if (isCur) {
        ctx.fillStyle = 'rgba(16, 185, 129, 0.34)';
        ctx.strokeStyle = '#34d399';
        ctx.lineWidth = 1.8;
      } else if (idx >= 0) {
        ctx.fillStyle = 'rgba(59, 130, 246, 0.26)';
        ctx.strokeStyle = '#22d3ee';
        ctx.lineWidth = 1.5;
      } else {
        ctx.fillStyle = isHov ? 'rgba(34, 211, 238, 0.14)' : 'rgba(15, 23, 52, 0.58)';
        ctx.strokeStyle = isHov ? 'rgba(34, 211, 238, 0.55)' : 'rgba(120, 150, 255, 0.2)';
        ctx.lineWidth = 1;
      }
      ctx.fill();
      ctx.stroke();

      ctx.fillStyle = idx >= 0 || isCur ? '#ffffff' : 'rgba(148, 163, 204, 0.78)';
      ctx.font = '700 9.5px "Montserrat", sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText(z.id, zx, zy + (idx >= 0 ? -2 : 3));
      if (idx >= 0) {
        ctx.fillStyle = '#7ef3ff';
        ctx.font = '700 9px "JetBrains Mono", monospace';
        ctx.fillText(`#${idx + 1}`, zx, zy + 10);
      }
    }
    ctx.textAlign = 'left';

    // Planned Route Polyline: H СТАРТ -> Selected Zones -> H СТАРТ
    if (state.selectedZones.length > 0) {
      const [hx0, hy0] = worldToPx(state.startPos.fwd, state.startPos.right, S);
      ctx.save();
      ctx.strokeStyle = 'rgba(34, 211, 238, 0.58)';
      ctx.lineWidth = 1.8;
      ctx.setLineDash([4, 3]);
      ctx.beginPath();
      ctx.moveTo(hx0, hy0);
      state.selectedZones.forEach(id => {
        const z = NOSE_ZONES.find(item => item.id === id);
        if (!z) return;
        const [px, py] = worldToPx(z.fwd, z.right, S);
        ctx.lineTo(px, py);
      });
      ctx.lineTo(hx0, hy0);
      ctx.stroke();
      ctx.restore();
    }

    // Launch Pad Marker (H СТАРТ — Arbitrary Start & Soft-Landing Point)
    {
      const [hx, hy] = worldToPx(state.startPos.fwd, state.startPos.right, S);
      ctx.save();
      ctx.translate(hx, hy);
      ctx.beginPath();
      ctx.arc(0, 0, 12, 0, Math.PI * 2);
      ctx.fillStyle = 'rgba(16, 185, 129, 0.24)';
      ctx.fill();
      ctx.lineWidth = 1.8;
      ctx.strokeStyle = '#10b981';
      ctx.stroke();
      // Small forward nose tick on H pad
      ctx.beginPath();
      ctx.moveTo(0, -16);
      ctx.lineTo(4, -10);
      ctx.lineTo(-4, -10);
      ctx.closePath();
      ctx.fillStyle = '#34d399';
      ctx.fill();
      ctx.font = '800 9px "JetBrains Mono", monospace';
      ctx.fillStyle = '#ecfdf5';
      ctx.textAlign = 'center';
      ctx.fillText('H', 0, 3);
      ctx.font = '700 8px "Montserrat", sans-serif';
      ctx.fillStyle = '#6ee7b7';
      ctx.fillText('СТАРТ', 0, 21);
      ctx.restore();
    }

    // Crosshair Preview when picking arbitrary Start Point
    if (state.pickingStartPos && state.hoverWorldPt) {
      const [px, py] = worldToPx(state.hoverWorldPt.fwd, state.hoverWorldPt.right, S);
      ctx.save();
      ctx.strokeStyle = '#34d399';
      ctx.lineWidth = 1.4;
      ctx.setLineDash([3, 3]);
      ctx.beginPath();
      ctx.arc(px, py, 13, 0, Math.PI * 2);
      ctx.stroke();
      ctx.font = '700 9px "JetBrains Mono", monospace';
      ctx.fillStyle = '#a7f3d0';
      ctx.fillText(`(${state.hoverWorldPt.fwd.toFixed(2)}, ${state.hoverWorldPt.right.toFixed(2)})`, px + 14, py - 6);
      ctx.restore();
    }

    // Breadcrumb Flight Trail
    if (state.trail.length > 1) {
      ctx.save();
      ctx.strokeStyle = 'rgba(16, 185, 129, 0.55)';
      ctx.lineWidth = 2;
      ctx.beginPath();
      state.trail.forEach((pt, idx) => {
        const [tx, ty] = worldToPx(pt.fwd, pt.right, S);
        if (idx === 0) ctx.moveTo(tx, ty);
        else ctx.lineTo(tx, ty);
      });
      ctx.stroke();
      ctx.restore();
    }

    // Pinned Trash Markers on Radar
    for (const it of state.livePinnedItems) {
      const c = getItemCoords(it);
      const [mx, my] = worldToPx(
        Math.max(-1.45, Math.min(1.45, c.fwd)),
        Math.max(-1.45, Math.min(1.45, c.right)),
        S
      );
      ctx.save();
      ctx.translate(mx, my);
      ctx.fillStyle = '#f59e0b';
      ctx.strokeStyle = '#fff';
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.moveTo(0, -6); ctx.lineTo(6, 0); ctx.lineTo(0, 6); ctx.lineTo(-6, 0); ctx.closePath();
      ctx.fill();
      ctx.stroke();
      ctx.font = '700 8.5px "JetBrains Mono", monospace';
      ctx.fillStyle = '#fde68a';
      ctx.fillText(`#${it.id}`, 8, 3);
      ctx.restore();
    }

    // Smoothly interpolate Live Drone Position & Nose Heading (CCW degrees: +90 = left, -90 = right)
    state.droneRender.fwd += (state.droneTarget.fwd - state.droneRender.fwd) * 0.18;
    state.droneRender.right += (state.droneTarget.right - state.droneRender.right) * 0.18;
    const hDiff = ((state.droneTarget.relHeading - state.droneRender.relHeading + 180) % 360 + 360) % 360 - 180;
    state.droneRender.relHeading += hDiff * 0.22;

    const curF = Math.max(-1.45, Math.min(1.45, state.droneRender.fwd));
    const curR = Math.max(-1.45, Math.min(1.45, state.droneRender.right));
    const [dx, dy] = worldToPx(curF, curR, S);

    // Draw live laser line along current MAIN camera sightline to cage net wall
    const hRad = (state.droneRender.relHeading * Math.PI) / 180;
    const netD = Math.max(0.15, Math.min(3.2, Number(state.droneTarget.netAheadM || 1.5)));
    const wallF = Math.max(-1.5, Math.min(1.5, curF + Math.cos(hRad) * netD));
    const wallR = Math.max(-1.5, Math.min(1.5, curR - Math.sin(hRad) * netD));
    const [wx, wy] = worldToPx(wallF, wallR, S);
    ctx.save();
    ctx.strokeStyle = netD <= 0.72 ? 'rgba(239, 68, 68, 0.72)' : (netD <= 0.96 ? 'rgba(245, 158, 11, 0.65)' : 'rgba(34, 211, 238, 0.36)');
    ctx.lineWidth = 1.3;
    ctx.setLineDash([3, 3]);
    ctx.beginPath();
    ctx.moveTo(dx, dy);
    ctx.lineTo(wx, wy);
    ctx.stroke();
    ctx.fillStyle = netD <= 0.72 ? '#fca5a5' : '#7ef3ff';
    ctx.font = '700 8.5px "JetBrains Mono", monospace';
    ctx.fillText(`${netD.toFixed(2)}м`, (dx + wx) * 0.5 + 4, (dy + wy) * 0.5 - 3);
    ctx.restore();

    ctx.save();
    ctx.translate(dx, dy);
    // Canvas rotation: 0° = UP, +90° CCW (left) = -PI/2, -90° CW (right) = +PI/2
    ctx.rotate(-hRad);
    // Forward Camera MAIN (+10°) FOV Cone rotating with drone's nose!
    const coneGrad = ctx.createLinearGradient(0, 0, 0, -40);
    coneGrad.addColorStop(0, 'rgba(34, 211, 238, 0.44)');
    coneGrad.addColorStop(1, 'rgba(34, 211, 238, 0.0)');
    ctx.fillStyle = coneGrad;
    ctx.beginPath();
    ctx.moveTo(0, 0);
    ctx.lineTo(-19, -40);
    ctx.lineTo(19, -40);
    ctx.closePath();
    ctx.fill();

    // Quadcopter arms & rotors
    ctx.strokeStyle = state.droneTarget.inSky ? '#34d399' : '#22d3ee';
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(-8, -8); ctx.lineTo(8, 8);
    ctx.moveTo(8, -8); ctx.lineTo(-8, 8);
    ctx.stroke();
    for (const [rx, ry] of [[-8, -8], [8, -8], [-8, 8], [8, 8]]) {
      ctx.beginPath();
      ctx.arc(rx, ry, 3.6, 0, Math.PI * 2);
      ctx.fillStyle = 'rgba(15, 23, 42, 0.9)';
      ctx.fill();
      ctx.stroke();
    }
    // Nose pointer arrow
    ctx.fillStyle = '#ffffff';
    ctx.beginPath();
    ctx.moveTo(0, -10);
    ctx.lineTo(4.5, -2);
    ctx.lineTo(-4.5, -2);
    ctx.closePath();
    ctx.fill();
    ctx.restore();

    ctx.restore();
    requestAnimationFrame(drawFrame);
  }

  requestAnimationFrame(drawFrame);
})();

/* -------------------- Mission Start / Soft Landing / Brake / Micro-Nudge -------------------- */
function setMissionStageError(errText) {
  const clean = String(errText || 'Проверьте готовность борта').trim();
  state.lastLaunchError = clean;
  state.lastLaunchErrorTs = Date.now();
  const stageEl = document.getElementById('missionStageLine');
  if (stageEl) {
    stageEl.textContent = /^[⚠⛔]/.test(clean) ? clean : `⛔ Отказ запуска: ${clean}`;
    stageEl.classList.add('has-error');
  }
}

function clearMissionStageError() {
  state.lastLaunchError = '';
  state.lastLaunchErrorTs = 0;
  const stageEl = document.getElementById('missionStageLine');
  if (stageEl) {
    stageEl.classList.remove('has-error');
  }
}

function extractApiError(res, fallbackMsg) {
  if (res && typeof res.error === 'string' && res.error.trim()) {
    return res.error.trim();
  }
  if (res && Array.isArray(res.blockers) && res.blockers.length) {
    return res.blockers.map(b => (typeof b === 'string' ? b : (b?.message || b?.reason || ''))).filter(Boolean).join(' · ');
  }
  return fallbackMsg;
}

async function startZoneMission() {
  if (!state.selectedZones.length) {
    showToast('Выберите зоны облёта', 'Отметьте хотя бы одну зону на радаре 3×3 м', 'warn');
    return;
  }
  const zones = state.selectedZones.map(id => NOSE_ZONES.find(z => z.id === id)).filter(Boolean);
  const altitude_m = Number(document.getElementById('missionAltInput').value) || 1.3;
  const hover_s = Number(document.getElementById('missionHoverInput').value) || 2.5;
  const nose_first = Boolean(document.getElementById('noseFirstToggle')?.checked ?? true);
  // В режиме «Всегда лететь ПЕРЕДОМ» если пользователь случайно оставил подвес -80° вниз, поднимаем в +10° по курсу!
  if (nose_first && state.gimbalAngle < -25) {
    previewGimbalAngle(10);
  }
  const gimbal_deg = state.gimbalAngle;
  const start_pos = {
    fwd: Number(state.startPos.fwd.toFixed(3)),
    right: Number(state.startPos.right.toFixed(3)),
  };

  showToast(
    'Запуск полётной миссии ▶',
    `Старт (${start_pos.fwd >= 0 ? '+' : ''}${start_pos.fwd.toFixed(2)}, ${start_pos.right >= 0 ? '+' : ''}${start_pos.right.toFixed(2)}) · ${nose_first ? 'Передом (MAIN +10° курс, OPT −90° мусор)' : 'Фикс. курс'}`,
    'info'
  );
  try {
    const res = await apiJson('/api/drone/mission/start', 'POST', {
      zones,
      altitude_m,
      hover_s,
      gimbal_deg,
      start_pos,
      nose_first,
    });
    if (!res.ok) {
      const errMsg = extractApiError(res, 'Проверьте готовность борта');
      setMissionStageError(errMsg);
      showToast('Старт отклонён', errMsg, 'err', 5200);
      return;
    }
    clearMissionStageError();
    state.trail = [];
    const stageEl = document.getElementById('missionStageLine');
    if (stageEl) {
      stageEl.textContent = `Миссия запущена ▶ Автономный облёт ${zones.length} зон...`;
    }
    showToast('Миссия выполняется ▶', `Автономный облёт ${zones.length} зон запущен`, 'ok');
  } catch (err) {
    setMissionStageError(String(err));
    showToast('Ошибка запуска миссии', String(err), 'err');
  }
}

async function triggerSoftLanding() {
  showToast('⏹ МЯГКАЯ ПОСАДКА', 'Торможение XY → плавное снижение 0.25 м/с → ON_LAND', 'warn', 3200);
  updateSoftLandingSteps('soft_landing', 1);
  try {
    const res = await apiJson('/api/drone/mission/stop', 'POST', {});
    if (res.message || res.ok) {
      appendConnLog(`Команда мягкой посадки подтверждена: ${res.message || 'OK'}`);
    }
  } catch (err) {
    showToast('Ошибка отправки посадки', String(err), 'err');
  }
}

async function manualTakeoff() {
  const start_pos = {
    fwd: Number(state.startPos.fwd.toFixed(3)),
    right: Number(state.startPos.right.toFixed(3)),
  };
  showToast('Ручной взлёт', 'Команда взлёта на высоту 1.20 м...', 'info');
  try {
    const res = await apiJson('/api/drone/flight/takeoff', 'POST', { altitude_m: 1.2, start_pos });
    if (!res.ok) {
      const errMsg = extractApiError(res, 'Проверьте связь и заряд АКБ');
      setMissionStageError(errMsg);
      showToast('Взлёт отклонён', errMsg, 'err', 5200);
    } else {
      clearMissionStageError();
      const stageEl = document.getElementById('missionStageLine');
      if (stageEl) {
        stageEl.textContent = 'Ручной режим: взлёт и зависание на высоте 1.20 м';
      }
      showToast('Взлёт выполнен 🛫', 'Дрон стабилизирован на 1.2 м', 'ok');
    }
  } catch (err) {
    setMissionStageError(String(err));
    showToast('Ошибка взлёта', String(err), 'err');
  }
}

async function triggerBrakeInPlace() {
  const btn = document.getElementById('brakeInPlaceBtn');
  if (btn) btn.disabled = true;
  try {
    const res = await apiJson('/api/drone/flight/obstacle_brake', 'POST', {});
    if (res.ok === false) {
      const errMsg = extractApiError(res, 'Борт не в полёте или недоступен');
      showToast('Стоп на месте отклонён', errMsg, 'warn', 3400);
      return;
    }
    showToast('🛑 Стоп на месте', 'Удержание текущей точки (тормоз по курсу)', 'warn', 3200);
    appendConnLog('Команда экстренного удержания точки (obstacle_brake): тормоз по курсу.');
  } catch (err) {
    showToast('Ошибка торможения', String(err), 'err');
  } finally {
    if (btn) btn.disabled = false;
  }
}

async function sendNudge(fwd, right, dz, dyaw) {
  try {
    const res = await apiJson('/api/drone/flight/nudge', 'POST', {
      fwd_m: fwd,
      right_m: right,
      dz_m: dz,
      dyaw_deg: dyaw,
      dfwd: fwd,
      dright: right,
      dz: dz,
      dyaw: dyaw,
    });
    if (!res.ok) {
      showToast('Смещение отклонено', res.error || 'Дрон должен находиться в воздухе (IN_SKY)', 'warn', 2400);
    }
  } catch (err) {
    showToast('Ошибка микро-управления', String(err), 'err');
  }
}

function updateSoftLandingSteps(missionStage, explicitStep = 0, heightM = null) {
  const bar = document.getElementById('softLandBar');
  const s1 = document.getElementById('slStep1');
  const s2 = document.getElementById('slStep2');
  const s3 = document.getElementById('slStep3');
  [s1, s2, s3].forEach(el => el.classList.remove('lit', 'done'));

  const isSoft = String(missionStage || '').toLowerCase().includes('soft_land') || String(missionStage || '').toLowerCase() === 'landing';
  bar.classList.toggle('active-landing', isSoft);
  if (!isSoft) return;

  let step = explicitStep;
  if (!step) {
    if (heightM !== null && heightM <= 0.15) step = 3;
    else if (heightM !== null && heightM <= 0.68) step = 3;
    else step = 2;
  }
  if (step === 1) {
    s1.classList.add('lit');
  } else if (step === 2) {
    s1.classList.add('done');
    s2.classList.add('lit');
  } else {
    s1.classList.add('done');
    s2.classList.add('done');
    s3.classList.add('lit');
  }
}

/* -------------------- Preflight Readiness Checklist Strip -------------------- */
function updatePreflightChecklist(d, st, vis, isSim, isRelay) {
  const barEl = document.getElementById('preflightBar');
  const linkEl = document.getElementById('pfLink');
  const battEl = document.getElementById('pfBatt');
  const navEl = document.getElementById('pfNav');
  const camsEl = document.getElementById('pfCams');
  const noteEl = document.getElementById('pfBlockerNote');
  if (!barEl || !linkEl || !battEl || !navEl || !camsEl || !noteEl) return;

  const pf = (d && typeof d.preflight === 'object' && d.preflight !== null) ? d.preflight : null;
  const pfChecks = (pf && typeof pf.checks === 'object' && pf.checks !== null) ? pf.checks : null;
  const linkCheck = typeof pfChecks?.link === 'boolean' ? pfChecks.link : null;
  const battCheck = typeof pfChecks?.battery === 'boolean'
    ? pfChecks.battery
    : (typeof pf?.battery_ok === 'boolean' ? pf.battery_ok : null);
  const navCheck = typeof pfChecks?.nav_opt === 'boolean'
    ? pfChecks.nav_opt
    : (typeof pf?.nav_ok === 'boolean' ? pf.nav_ok : null);
  const camsCheck = typeof pfChecks?.cameras === 'boolean' ? pfChecks.cameras : null;

  const hasTelemetry = Boolean(st && st.fly_state && st.connected !== false);
  const droneOnline = Boolean(linkCheck !== false && (isSim || (isRelay && hasTelemetry) || hasTelemetry || linkCheck === true));

  // 1. Link Chip (#pfLink)
  if (isSim) {
    linkEl.textContent = '🔗 Борт: 3D Сим';
    linkEl.className = linkCheck === false ? 'pf-chip err' : 'pf-chip sim';
  } else if (linkCheck === false) {
    linkEl.textContent = hasTelemetry ? '🔗 Борт: Нет связи' : '🔗 Борт: Ожидание';
    linkEl.className = hasTelemetry ? 'pf-chip err' : 'pf-chip warn';
  } else if (isRelay && (hasTelemetry || linkCheck === true)) {
    linkEl.textContent = '🔗 Борт: Облако';
    linkEl.className = 'pf-chip cyan';
  } else if (hasTelemetry || linkCheck === true) {
    linkEl.textContent = '🔗 Борт: Онлайн';
    linkEl.className = 'pf-chip ok';
  } else {
    linkEl.textContent = '🔗 Борт: Ожидание';
    linkEl.className = 'pf-chip warn';
  }

  // 2. Battery Chip (#pfBatt)
  const bv = (st && typeof st.battery_v === 'number' && st.battery_v > 0) ? st.battery_v : null;
  if (bv !== null) {
    battEl.textContent = `🔋 АКБ: ${bv.toFixed(2)} В`;
    if (battCheck === false || bv < 7.15) {
      battEl.className = 'pf-chip err';
    } else if (bv < 7.45) {
      battEl.className = 'pf-chip warn';
    } else {
      battEl.className = 'pf-chip ok';
    }
  } else if (isSim) {
    battEl.textContent = '🔋 АКБ: 8.15 В';
    battEl.className = 'pf-chip ok';
  } else if (battCheck === true) {
    battEl.textContent = '🔋 АКБ: OK';
    battEl.className = 'pf-chip ok';
  } else if (battCheck === false && hasTelemetry) {
    battEl.textContent = '🔋 АКБ: Нет данных';
    battEl.className = 'pf-chip err';
  } else {
    battEl.textContent = '🔋 АКБ: —';
    battEl.className = 'pf-chip';
  }

  // 3. Optical Flow / Local Navigation Chip (#pfNav)
  const navSys = String(st?.nav_system || 'OPT').trim().toUpperCase();
  const rawNav = String(st?.nav_status || '').trim().toUpperCase();
  const badNavSet = new Set(['NO_DATA', 'ERROR', 'FAIL', 'LOST', 'NONE', 'BAD']);
  const okNavSet = new Set(['OK', 'READY', 'STABLE', 'ACTIVE', 'GOOD', 'TRACKING']);

  if (hasTelemetry) {
    if (!rawNav || rawNav === '—' || rawNav === '-') {
      navEl.textContent = `🧭 Поток ${navSys}: —`;
      navEl.className = (isSim || navCheck === true) ? 'pf-chip ok' : (navCheck === false ? 'pf-chip err' : 'pf-chip warn');
    } else {
      navEl.textContent = `🧭 ${navSys}: ${rawNav}`;
      if (navCheck === false || (!isSim && badNavSet.has(rawNav))) {
        navEl.className = 'pf-chip err';
      } else if (isSim || navCheck === true || okNavSet.has(rawNav)) {
        navEl.className = 'pf-chip ok';
      } else {
        navEl.className = 'pf-chip warn';
      }
    }
  } else if (isSim || navCheck === true) {
    navEl.textContent = '🧭 OPT: OK';
    navEl.className = 'pf-chip ok';
  } else {
    navEl.textContent = '🧭 Поток OPT: —';
    navEl.className = 'pf-chip';
  }

  // 4. Dual Cameras Chip (#pfCams)
  const hasMainConnFlag = Boolean(vis && typeof vis.main_connected === 'boolean');
  const mainVisConn = hasMainConnFlag
    ? vis.main_connected
    : Boolean(vis?.stream_connected || Number(vis?.main_fps ?? 0) > 0);
  const hasOptConnFlag = Boolean(vis && typeof vis.opt_connected === 'boolean');
  const optVisConn = hasOptConnFlag
    ? vis.opt_connected
    : Boolean(vis?.opt_stream_connected || Number(vis?.opt_fps ?? 0) > 0);

  const mainOk = Boolean(
    st?.main_shm_ready !== false && (
      isSim
        ? st?.camera_ok !== false
        : (hasMainConnFlag
            ? (vis.main_connected || (st?.camera_ok === true && !vis.stream_connected))
            : (mainVisConn || st?.camera_ok === true))
    )
  );
  const optOk = Boolean(
    st?.opt_shm_ready !== false && (
      isSim
        ? st?.opt_camera_ok !== false
        : (hasOptConnFlag
            ? (vis.opt_connected || (st?.opt_camera_ok === true && !vis.stream_connected))
            : (optVisConn || st?.opt_camera_ok === true))
    )
  );
  if (camsCheck === true || (camsCheck !== false && mainOk && optOk)) {
    camsEl.textContent = '📷 MAIN + OPT OK';
    camsEl.className = 'pf-chip ok';
  } else if (mainOk && !optOk) {
    camsEl.textContent = '📷 MAIN OK · OPT —';
    camsEl.className = 'pf-chip warn';
  } else if (!mainOk && optOk) {
    camsEl.textContent = '📷 MAIN — · OPT OK';
    camsEl.className = 'pf-chip warn';
  } else if (hasTelemetry || camsCheck === false) {
    camsEl.textContent = '📷 Камеры: Ожидание';
    camsEl.className = 'pf-chip warn';
  } else {
    camsEl.textContent = '📷 Камеры: —';
    camsEl.className = 'pf-chip';
  }

  // 5. Blocker / Readiness Note (#pfBlockerNote)
  const serverBlockers = [];
  if (pf) {
    if (Array.isArray(pf.blockers)) {
      for (const b of pf.blockers) {
        const s = typeof b === 'string' ? b : (b?.message || b?.reason || b?.text || '');
        if (s && String(s).trim()) serverBlockers.push(String(s).trim());
      }
    } else if (typeof pf.blockers === 'string' && pf.blockers.trim()) {
      serverBlockers.push(pf.blockers.trim());
    } else if (typeof pf.error === 'string' && pf.error.trim()) {
      serverBlockers.push(pf.error.trim());
    }
  }

  const serverWarnings = [];
  if (pf && Array.isArray(pf.warnings)) {
    for (const w of pf.warnings) {
      const s = typeof w === 'string' ? w : (w?.message || w?.reason || w?.text || '');
      if (s && String(s).trim()) serverWarnings.push(String(s).trim());
    }
  }

  const clientBlockers = [];
  const clientWarnings = [];
  const hostLabel = d?.host || document.getElementById('droneHost')?.value?.trim() || '10.42.0.1';

  if (!droneOnline) {
    clientBlockers.push(`Нет связи с бортом ${hostLabel} — подключите Wi-Fi PMINI2-*`);
  } else if (!isSim) {
    if (badNavSet.has(rawNav)) {
      clientBlockers.push(`Взлёт заблокирован: ${navSys} ${rawNav} — осветите пол под нижней камерой`);
    }
    if (bv !== null && bv < 7.15) {
      clientBlockers.push(`Взлёт заблокирован: критический заряд АКБ (${bv.toFixed(2)} В) — замените батарею`);
    } else if (bv !== null && bv < 7.42) {
      clientWarnings.push(`Низкий заряд АКБ (${bv.toFixed(2)} В) — рекомендуется свежий аккумулятор`);
    }
    if (!mainOk && !optOk) {
      clientWarnings.push('Ожидание запуска видеопотоков MAIN и OPT...');
    } else if (!optOk) {
      clientWarnings.push('Ожидание потока нижней камеры OPT (-90° сканер мусора)...');
    }
  }

  const explicitServerReady = Boolean(
    pf &&
    (pf.ready_to_fly === true || pf.ready === true || pf.ok === true) &&
    !serverBlockers.length
  );
  const explicitServerNotReady = Boolean(pf && pf.ready_to_fly === false);
  if (explicitServerNotReady && !serverBlockers.length && !clientBlockers.length) {
    if (linkCheck === false) clientBlockers.push(`Нет связи с бортом ${hostLabel}`);
    if (battCheck === false) clientBlockers.push('Не пройдена проверка напряжения АКБ');
    if (navCheck === false) clientBlockers.push(`Оптическая навигация ${navSys} не готова`);
    if (camsCheck === false) clientBlockers.push('Камеры MAIN / OPT ещё не передают кадры');
  }
  const blockers = serverBlockers.length ? serverBlockers : (explicitServerReady ? [] : clientBlockers);
  const warnings = serverWarnings.length ? serverWarnings : clientWarnings;
  const withWarnIcon = txt => (/^[⚠⛔✓]/.test(txt) ? txt : `⚠ ${txt}`);

  if (blockers.length > 0 || explicitServerNotReady) {
    noteEl.textContent = withWarnIcon(blockers.length ? blockers.join(' · ') : 'Борт ещё не готов к взлёту');
    noteEl.className = !droneOnline ? 'pf-blocker-note warn' : 'pf-blocker-note err';
    barEl.className = !droneOnline ? 'preflight-bar pf-warn' : 'preflight-bar pf-err';
  } else if (warnings.length > 0 && !explicitServerReady) {
    noteEl.textContent = withWarnIcon(warnings[0]);
    noteEl.className = 'pf-blocker-note warn';
    barEl.className = 'preflight-bar pf-warn';
  } else {
    noteEl.textContent = '✓ Борт готов к автономному взлёту (MAIN +10° курс · OPT -90° сканер)';
    noteEl.className = 'pf-blocker-note ok';
    barEl.className = 'preflight-bar pf-ready';
  }
}

/* =========================================================================
   LIVE STATE POLLING (1 Hz / Smooth Telemetry & Artificial Horizon)
   ========================================================================= */
async function pollLiveState() {
  try {
    const d = await apiJson('/api/live/state');
    const st = d.drone || null;
    const vis = d.vision || null;

    if (d.public_urls || d.public_url) {
      updatePublicUrls(d.public_urls || d.public_url);
    }

    // Sync Relay & Simulator states if provided by backend
    const relayObj = d.relay || d.relay_client;
    if (relayObj && typeof relayObj === 'object') {
      if (typeof relayObj.enabled === 'boolean') state.relayEnabled = relayObj.enabled;
      syncRelayUi(relayObj.push_fps ?? relayObj.fps ?? 0);
    }
    if (typeof d.sim_enabled === 'boolean' || (d.sim && typeof d.sim.enabled === 'boolean')) {
      state.simEnabled = Boolean(d.sim_enabled ?? d.sim.enabled);
      syncSimUi();
    }

    // Connection Mode Header Badge
    const modeBadge = document.getElementById('hdrModeBadge');
    const modeText = document.getElementById('hdrModeText');
    const rawMode = String(d.mode || '').toLowerCase();
    const isSim = state.simEnabled || rawMode === 'simulator' || rawMode === 'sim' || Boolean(st?.is_sim);
    const isRelay = rawMode === 'relay' || Boolean(d.relay_active || relayObj?.receiving || st?.source === 'relay');

    if (isSim) {
      modeText.textContent = 'СИМУЛЯТОР';
      modeBadge.className = 'badge violet';
    } else if (isRelay) {
      modeText.textContent = 'ОБЛАЧНЫЙ РЕЛЕЙ TAILSCALE';
      modeBadge.className = 'badge cyan';
    } else if (st && st.fly_state) {
      modeText.textContent = `ПРЯМАЯ СВЯЗЬ ${d.host || '10.42.0.1'}`;
      modeBadge.className = 'badge emerald';
    } else {
      modeText.textContent = 'ОЖИДАНИЕ';
      modeBadge.className = 'badge';
    }

    const offBar = document.getElementById('offlineReconnectBar');
    if (offBar) {
      const droneOnline = isSim || Boolean(st && st.fly_state);
      offBar.style.display = droneOnline ? 'none' : 'flex';
    }

    // Update Preflight Readiness Bar & Auto-Heal Both MJPEG Streams
    updatePreflightChecklist(d, st, vis, isSim, isRelay);

    const hasMainConn = Boolean(vis && typeof vis.main_connected === 'boolean');
    const mainBackendConnected = Boolean(
      isSim ||
      (hasMainConn ? vis.main_connected : vis?.stream_connected) ||
      (isRelay && vis?.main_connected !== false && Number(vis?.main_fps ?? (hasMainConn ? 0 : vis?.vision_fps) ?? 0) > 0)
    );
    const optBackendConnected = Boolean(
      isSim ||
      vis?.opt_connected ||
      vis?.opt_stream_connected ||
      (isRelay && Number(vis?.opt_fps ?? 0) > 0)
    );
    state.lastBackendMainConnected = mainBackendConnected;
    state.lastBackendOptConnected = optBackendConnected;

    ensureStreamAlive(document.getElementById('streamMain'), '/stream/main', mainBackendConnected, 'main');
    ensureStreamAlive(document.getElementById('streamOpt'), '/stream/opt', optBackendConnected, 'opt');

    if (!(st && st.fly_state) && !isSim) {
      state.droneTarget.connected = false;
      state.droneTarget.inSky = false;
    }

    // Drone Telemetry Update
    if (st && st.fly_state) {
      if (!state.startPosDirtyLocally && Array.isArray(st.start_nose) && st.start_nose.length >= 2) {
        state.startPos.fwd = Number(st.start_nose[0]) || 0;
        state.startPos.right = Number(st.start_nose[1]) || 0;
        updateStartPosUi();
      }
      const bv = typeof st.battery_v === 'number' ? st.battery_v : null;
      const bt = st.battery_temp_c ?? null;
      const battStr = bv !== null ? `${bv.toFixed(2)} В${bt !== null ? ` · ${Math.round(bt)}°C` : ''}` : '— В';
      document.getElementById('hdrBattText').textContent = battStr;
      document.getElementById('tileBatt').textContent = battStr;

      // 2S LiPo battery percentage (7.2V..8.4V)
      const pct = bv !== null ? Math.max(5, Math.min(100, ((bv - 7.15) / (8.40 - 7.15)) * 100)) : 0;
      const fill = document.getElementById('hdrBattFill');
      fill.style.width = `${pct.toFixed(0)}%`;
      fill.style.background = bv !== null && bv < 7.5 ? 'var(--crimson)' : (bv !== null && bv < 7.8 ? 'var(--amber)' : 'var(--emerald)');

      const flyLabel = st.mission_stage === 'soft_landing' ? 'SOFT_LANDING' : st.fly_state;
      const flyBadge = document.getElementById('hdrFlyBadge');
      flyBadge.textContent = flyLabel;
      flyBadge.className = flyLabel === 'SOFT_LANDING'
        ? 'badge amber'
        : (st.fly_state === 'IN_SKY' ? 'badge emerald' : 'badge');
      document.getElementById('tileState').textContent = flyLabel;

      const navStr = `${st.nav_system || 'OPT'}: ${st.nav_status || '—'}`;
      document.getElementById('hdrNavText').textContent = navStr;

      // Altitude / ToF Laser
      const nosePos = Array.isArray(st.nose_position) ? st.nose_position : null;
      const relPos = Array.isArray(st.rel_position) ? st.rel_position : (Array.isArray(st.position) ? st.position : null);
      const tofM = typeof st.dist_m === 'number' ? st.dist_m : (nosePos ? nosePos[2] : (relPos ? relPos[2] : null));
      const tofStr = tofM !== null ? `${Number(tofM).toFixed(2)} м` : '— м';
      document.getElementById('hdrTofText').textContent = tofStr;
      document.getElementById('tileAlt').textContent = tofStr;
      document.getElementById('hudNadirScaleText').textContent =
        `НАДИР −90° · ToF ${tofStr} · ${navStr}`;

      // Nose-aligned radar coordinates + distance to cage net ahead
      const fwdM = nosePos ? Number(nosePos[0]) : (relPos ? Number(relPos[0]) : 0);
      const rightM = nosePos ? Number(nosePos[1]) : (relPos ? Number(relPos[1]) : 0);
      const relHeading = typeof st.rel_heading_deg === 'number'
        ? st.rel_heading_deg
        : (Number(st.yaw_deg ?? 0) - Number(st.cage_yaw0_deg ?? st.yaw0_deg ?? 0));
      const netAhead = typeof st.net_ahead_m === 'number' ? st.net_ahead_m : null;
      const netStr = netAhead !== null ? `${netAhead.toFixed(2)} м` : '— м';
      document.getElementById('tilePos').textContent =
        `${netStr} · (${fwdM >= 0 ? '+' : ''}${fwdM.toFixed(2)}, ${rightM >= 0 ? '+' : ''}${rightM.toFixed(2)})`;

      state.droneTarget.fwd = fwdM;
      state.droneTarget.right = rightM;
      state.droneTarget.relHeading = relHeading;
      if (netAhead !== null) state.droneTarget.netAheadM = netAhead;
      state.droneTarget.z = tofM ?? 0;
      state.droneTarget.connected = true;
      state.droneTarget.inSky = st.fly_state === 'IN_SKY';

      if (st.fly_state === 'IN_SKY') {
        const lastPt = state.trail[state.trail.length - 1];
        if (!lastPt || Math.hypot(fwdM - lastPt.fwd, rightM - lastPt.right) > 0.035) {
          state.trail.push({ fwd: fwdM, right: rightM });
          if (state.trail.length > 140) state.trail.shift();
        }
      }

      // Artificial Horizon Pitch / Roll / Yaw
      let roll = 0, pitch = 0, yaw = Number(st.yaw_deg ?? 0);
      if (Array.isArray(st.orientation) && st.orientation.length >= 3) {
        roll = Number(st.orientation[0]) || 0;
        pitch = Number(st.orientation[1]) || 0;
        yaw = Number(st.orientation[2]) || yaw;
      } else if (st.orientation && typeof st.orientation === 'object') {
        roll = Number(st.orientation.roll_deg ?? st.orientation.roll ?? 0);
        pitch = Number(st.orientation.pitch_deg ?? st.orientation.pitch ?? 0);
        yaw = Number(st.orientation.yaw_deg ?? st.orientation.yaw ?? yaw);
      }
      const hGroup = document.getElementById('horizonGroup');
      if (hGroup) {
        const pitchPx = Math.max(-36, Math.min(36, pitch * 1.4));
        hGroup.setAttribute('transform', `translate(160, ${100 + pitchPx}) rotate(${-roll})`);
      }
      document.getElementById('hudAttitudeText').textContent =
        `КРЕН ${roll.toFixed(1)}° · ТАНГАЖ ${pitch.toFixed(1)}° · КУРС ${yaw.toFixed(0)}°`;

      // Servo status & heartbeat
      if (typeof st.gimbal_deg === 'number' && document.activeElement !== document.getElementById('gimbalSlider')) {
        previewGimbalAngle(st.gimbal_deg);
      }
      const hb = st.servo_heartbeat ?? st.servo_pulses ?? st.gimbal_hold_count;
      const servoOk = st.servo_ok !== false;
      const sb = document.getElementById('servoHeartbeatBadge');
      sb.textContent = servoOk
        ? `СЕРВО АКТИВЕН${hb !== undefined ? ` · ♥ ${hb}` : ' ✓'}`
        : 'СЕРВО: ОШИБКА';
      sb.className = servoOk ? 'badge emerald mono' : 'badge crimson mono';

      // Mission Stage & 3-Stage Soft Landing Indicator
      const activeFlightNow =
        st.fly_state === 'IN_SKY' ||
        (st.mission_stage && !['idle', 'done', 'error', 'aborted'].includes(String(st.mission_stage).toLowerCase()));
      if (activeFlightNow) {
        clearMissionStageError();
      }

      const stageEl = document.getElementById('missionStageLine');
      const keepLaunchErr =
        state.lastLaunchError &&
        !activeFlightNow &&
        (Date.now() - state.lastLaunchErrorTs < 25000);

      if (!keepLaunchErr && stageEl) {
        const stageTxt = `Этап: ${st.mission_stage || 'idle'} · Зона: ${st.current_zone || '—'} (${st.zones_done ?? 0}/${st.zones_total ?? 0})` +
          (st.last_error ? ` · ⚠ ${st.last_error}` : '');
        stageEl.textContent = stageTxt;
        stageEl.classList.toggle('has-error', Boolean(st.last_error));
      }
      updateSoftLandingSteps(st.mission_stage, st.soft_land_step || 0, tofM);

      if ((st.current_zone || '') !== state.activeZoneName) {
        state.activeZoneName = st.current_zone || '';
        renderZoneMatrix();
      }

      if (st.agent_version) {
        document.getElementById('agentVerBadge').textContent = st.agent_version;
      }

      if (Array.isArray(st.logs) && st.logs.length) {
        const lb = document.getElementById('droneLogs');
        const joined = st.logs.join('\n');
        if (lb.textContent !== joined) {
          lb.textContent = joined;
          lb.scrollTop = lb.scrollHeight;
        }
      }
    }

    // Vision & Dual-Camera YOLO26 Update
    if (vis) {
      if (!state.modelsPopulated && Array.isArray(vis.available_models) && vis.available_models.length) {
        const sel = document.getElementById('yoloWeights');
        sel.innerHTML = vis.available_models
          .map(m => `<option value="${m}" ${m === vis.yolo_weights ? 'selected' : ''}>${m}</option>`)
          .join('');
        state.modelsPopulated = true;
      }
      if (!state.devicesPopulated && Array.isArray(vis.available_devices) && vis.available_devices.length) {
        const dSel = document.getElementById('yoloDevice');
        dSel.innerHTML = vis.available_devices
          .map(dv => `<option value="${dv}" ${dv === vis.yolo_device ? 'selected' : ''}>${dv}</option>`)
          .join('');
        state.devicesPopulated = true;
      } else if (!state.devicesPopulated && vis.yolo_device) {
        const dSel = document.getElementById('yoloDevice');
        if ([...dSel.options].some(o => o.value === vis.yolo_device)) {
          dSel.value = vis.yolo_device;
        }
      }

      if (typeof vis.auto_pin === 'boolean' && document.activeElement !== document.getElementById('autoPin')) {
        document.getElementById('autoPin').checked = vis.auto_pin;
      }
      const camTarget = vis.camera_target || vis.target;
      if (camTarget && document.activeElement !== document.getElementById('yoloTarget')) {
        const tSel = document.getElementById('yoloTarget');
        if ([...tSel.options].some(o => o.value === camTarget)) tSel.value = camTarget;
      }

      const mainFps = Number(vis.main_fps ?? vis.vision_fps ?? 0);
      const optFps = Number(vis.opt_fps ?? 0);
      const yoloMs = Number(vis.yolo_ms ?? 0);
      const shortModel = String(vis.yolo_weights || 'YOLO26').replace('.pt', '').replace('_openvino_model', '');

      document.getElementById('hdrYoloText').textContent = vis.yolo_enabled
        ? `${shortModel} · ${yoloMs.toFixed(0)} мс`
        : 'YOLO ВЫКЛ';
      const fg = vis.forward_guard || null;
      const netHud = fg && typeof fg.net_ahead_m === 'number' ? ` · СЕТКА ${fg.net_ahead_m.toFixed(2)}м` : '';
      document.getElementById('hudMainInfo').textContent =
        `CAM 01 · MAIN КУРС · ${mainFps.toFixed(1)} FPS${netHud}`;
      document.getElementById('hudOptInfo').textContent =
        `CAM 02 · OPT МУСОР${optFps > 0 ? ` · ${optFps.toFixed(1)} FPS` : ''}`;
      document.getElementById('visionPerfSummary').textContent =
        `MAIN: ${mainFps.toFixed(1)} FPS${optFps > 0 ? ` · OPT: ${optFps.toFixed(1)} FPS` : ''} · YOLO: ${yoloMs.toFixed(0)} мс`;

      // Standby visibility is managed cleanly by ensureStreamAlive() + onload/onerror
      const imgMainEl = document.getElementById('streamMain');
      const imgOptEl = document.getElementById('streamOpt');
      const mainStreamConnected = (vis && typeof vis.main_connected === 'boolean')
        ? vis.main_connected
        : Boolean(vis.stream_connected);
      if (mainStreamConnected && imgMainEl && imgMainEl.naturalWidth > 0 && !state.streamHealth.main.errored) {
        document.getElementById('standbyMain').classList.add('hidden');
      }
      if ((vis.opt_connected || vis.opt_stream_connected) && imgOptEl && imgOptEl.naturalWidth > 0 && !state.streamHealth.opt.errored) {
        document.getElementById('standbyOpt').classList.add('hidden');
      }

      // Live Detections Chips
      const ticker = document.getElementById('liveDetTicker');
      const dets = Array.isArray(vis.detections) ? vis.detections : [];
      if (dets.length > 0) {
        ticker.innerHTML = '';
        for (const det of dets) {
          const cam = String(det.camera || det.source || 'MAIN').toUpperCase();
          const chip = document.createElement('span');
          chip.className = `det-chip${cam === 'OPT' ? ' cam-opt' : ''}`;
          chip.textContent = `${det.class} ${(Number(det.conf) * 100).toFixed(0)}% [${cam}]`;
          ticker.appendChild(chip);
        }
      } else {
        ticker.innerHTML = '<span style="font-size:12px;color:var(--text-muted);">В текущем кадре объекты мусора не обнаружены</span>';
      }

      // Live Pinned Map Items
      if (Array.isArray(vis.live_map_items)) {
        const sig = `${vis.live_map_items.length}:${vis.live_map_items[vis.live_map_items.length - 1]?.id ?? 0}`;
        if (sig !== state.lastPinnedSig) {
          state.lastPinnedSig = sig;
          state.livePinnedItems = vis.live_map_items;
          renderPinnedCrops(vis.live_map_items);
        }
      }
    }
  } catch {
    // quiet retry on next cycle
  }
}

/* =========================================================================
   TAB 3: ARCHIVE, ORTHOMOSAIC STITCHING & WASTE ANALYTICS
   ========================================================================= */
async function refreshArchiveRuns() {
  try {
    const d = await apiJson('/api/runs');
    const sel = document.getElementById('archiveRunSelect');
    const prev = sel.value;
    sel.innerHTML = '';
    for (const r of (d.runs || [])) {
      const opt = document.createElement('option');
      opt.value = r.run;
      opt.textContent = `${r.run}${r.has_detections ? ' · ✓ ИИ' : (r.has_mosaic ? ' · Карта' : '')}`;
      sel.appendChild(opt);
    }
    const demoOpt = document.createElement('option');
    demoOpt.value = 'DEMO_PREVIEW';
    demoOpt.textContent = 'DEMO_PREVIEW (Эталонный вылет)';
    sel.appendChild(demoOpt);

    if (prev && [...sel.options].some(o => o.value === prev)) {
      sel.value = prev;
    }
    await loadArchiveRun();
  } catch (err) {
    showToast('Ошибка загрузки архива', String(err), 'err');
  }
}

async function loadArchiveRun() {
  const runName = document.getElementById('archiveRunSelect').value || 'DEMO_PREVIEW';
  try {
    const data = await apiJson(`/api/runs/${encodeURIComponent(runName)}`);
    state.archiveRun = data;
    renderArchiveView();
  } catch (err) {
    showToast('Ошибка чтения вылета', String(err), 'err');
  }
}

function renderDemoSvgMap(run) {
  const items = run.items || [];
  const markers = items.map(it => {
    const px = 260 + (Number(it.x_m || 0) / 1.5) * 190;
    const py = 215 - (Number(it.y_m || 0) / 1.5) * 175;
    return `
      <g transform="translate(${px.toFixed(1)}, ${py.toFixed(1)})">
        <circle r="14" fill="rgba(245,158,11,0.22)" stroke="#f59e0b" stroke-width="1.5"/>
        <circle r="4" fill="#fde68a"/>
        <text x="18" y="4" fill="#fff" font-family="JetBrains Mono, monospace" font-size="11" font-weight="700">#${it.id} ${it.class_name} (${Math.round(it.confidence * 100)}%)</text>
      </g>`;
  }).join('');

  return `
    <svg width="100%" height="100%" viewBox="0 0 520 430" preserveAspectRatio="xMidYMid meet">
      <rect x="45" y="25" width="430" height="380" rx="10" fill="#091128" stroke="rgba(120,150,255,0.35)" stroke-width="1.5"/>
      <rect x="115" y="85" width="290" height="260" rx="6" fill="rgba(34,211,238,0.04)" stroke="rgba(239,68,68,0.55)" stroke-dasharray="6 4"/>
      <line x1="260" y1="25" x2="260" y2="405" stroke="rgba(120,150,255,0.14)"/>
      <line x1="45" y1="215" x2="475" y2="215" stroke="rgba(120,150,255,0.14)"/>
      <text x="58" y="46" fill="#7ef3ff" font-family="Tektur, sans-serif" font-size="12" font-weight="700">ДЕМО-КАРТА КЛЕТКИ 3.0 × 3.0 м · SPATIAL NMS</text>
      <text x="124" y="103" fill="rgba(252,165,165,0.8)" font-family="JetBrains Mono, monospace" font-size="10">ГЕОФЕНСИНГ ±0.85 м</text>
      ${markers}
    </svg>`;
}

function renderArchiveView() {
  const run = state.archiveRun;
  if (!run) return;
  document.getElementById('archRunTag').textContent = run.run || '—';

  const items = Array.isArray(run.items) ? run.items : [];
  document.getElementById('archKpiCount').textContent = String(items.length);
  const uniqClasses = [...new Set(items.map(i => i.class_name || i.class))];
  document.getElementById('archKpiClasses').textContent = uniqClasses.length
    ? `Классы: ${uniqClasses.slice(0, 4).join(', ')}`
    : 'Объектов не найдено';

  const tele = run.telemetry_summary || {};
  document.getElementById('archKpiLoop').textContent = tele.loop_closure_cm != null ? `${tele.loop_closure_cm} см` : '— см';
  document.getElementById('archKpiFrames').textContent = `Кадров в маршруте: ${tele.frames ?? '—'}`;

  const cam = run.camera || {};
  document.getElementById('archKpiGsd').textContent = cam.gsd_mm_per_px != null ? `${Number(cam.gsd_mm_per_px).toFixed(2)} мм/пк` : '— мм/пк';
  document.getElementById('archKpiAlt').textContent = `Высота: ${run.altitude_m ?? '—'} м · Подвес: ${cam.gimbal_deg ?? -80}°`;

  document.getElementById('archKpiMs').textContent = run.inference_ms_total != null ? `${Math.round(run.inference_ms_total)} мс` : '— мс';
  document.getElementById('archKpiModel').textContent = `${run.model || '—'} (${run.device || '—'})`;

  const layer = document.getElementById('archiveLayerSelect').value;
  const imgs = run.images || {};
  const urlMap = {
    annotated: imgs.annotated_map || imgs.annotated,
    room_map: imgs.room_map,
    mosaic: imgs.mosaic,
    frame1: imgs.frame_001 || imgs.frame1,
    opt1: imgs.opt_001 || imgs.opt1,
  };
  const stage = document.getElementById('archiveMapStage');
  const chosenUrl = urlMap[layer];
  if (chosenUrl) {
    stage.innerHTML = `<img src="${chosenUrl}?t=${Date.now()}" alt="${layer}">`;
  } else if (run.is_demo) {
    stage.innerHTML = renderDemoSvgMap(run);
  } else {
    stage.innerHTML = `<div style="text-align:center;color:var(--text-dim);padding:20px;">
      Слой <code class="mono">${layer}</code> ещё не сгенерирован для вылета <b>${run.run}</b>.<br>
      <span style="font-size:11.5px;color:var(--text-muted);">Нажмите «🧩 Сшить карту (stitch.py)» или «🧠 Запустить YOLO26x по карте» выше.</span>
    </div>`;
  }

  const tbody = document.getElementById('archiveItemsBody');
  if (!items.length) {
    tbody.innerHTML = '<tr><td colspan="6" style="text-align:center;color:var(--text-muted);padding:18px;">Нет записей детекции для выбранного вылета</td></tr>';
    return;
  }
  tbody.innerHTML = items.map(it => {
    const cls = it.class_name || it.class || 'waste';
    const confPct = Math.round(Number(it.confidence ?? it.conf ?? 0) * 100);
    const cropSrc = it.crop_icon || it.crop_url || '';
    const thumbHtml = cropSrc
      ? `<img src="${cropSrc}" class="thumb-mini" alt="${cls}">`
      : `<div class="thumb-mini" style="display:grid;place-items:center;font-size:10px;color:var(--cyan);">ИИ</div>`;
    return `
      <tr>
        <td class="mono">#${it.id}</td>
        <td>${thumbHtml}</td>
        <td><b>${cls}</b></td>
        <td class="mono">(${Number(it.x_m || 0).toFixed(2)}, ${Number(it.y_m || 0).toFixed(2)})</td>
        <td class="mono" style="color:var(--emerald);font-weight:700;">${confPct}%</td>
        <td class="mono">${it.observations ?? 1}</td>
      </tr>`;
  }).join('');
}

async function triggerStitchRun() {
  const runName = document.getElementById('archiveRunSelect').value;
  if (!runName || runName === 'DEMO_PREVIEW') {
    showToast('Выберите реальный вылет', 'Демо-вылет уже содержит эталонную карту', 'warn');
    return;
  }
  const btn = document.getElementById('btnRunStitch');
  btn.disabled = true;
  showToast('Сшивка ортофотоплана...', `Запуск stitch.py для ${runName}`, 'info');
  try {
    const res = await apiJson('/api/stitch', 'POST', { run: runName });
    if (res._status === 404) {
      showToast('Сшивка карты', 'Эндпоинт /api/stitch не зарегистрирован на сервере', 'warn');
      return;
    }
    if (res.ok === false || (res.returncode !== undefined && res.returncode !== 0)) {
      showToast('Ошибка сшивки', res.error || res.stderr || 'Не удалось выровнять кадры', 'err');
      return;
    }
    showToast('Ортофотоплан готов ✓', `mosaic.jpg успешно собран для ${runName}`, 'ok');
    document.getElementById('archiveLayerSelect').value = 'mosaic';
    await loadArchiveRun();
  } catch (err) {
    showToast('Ошибка запроса сшивки', String(err), 'err');
  } finally {
    btn.disabled = false;
  }
}

async function triggerDetectRun() {
  const runName = document.getElementById('archiveRunSelect').value;
  if (!runName || runName === 'DEMO_PREVIEW') {
    showToast('Выберите реальный вылет', 'Выберите записанный полёт из папки received/', 'warn');
    return;
  }
  const btn = document.getElementById('btnRunDetect');
  btn.disabled = true;
  const weights = document.getElementById('yoloWeights').value || 'yolo26x.pt';
  const device = document.getElementById('yoloDevice').value || 'auto';
  showToast('Инференс YOLO26x...', `Анализ карты ${runName} (${weights})`, 'info');
  try {
    const res = await apiJson('/api/detect', 'POST', {
      run: runName,
      weights,
      device,
      mode: 'auto',
    });
    if (res.error || (res.returncode !== undefined && res.returncode !== 0)) {
      showToast('Ошибка детекции', res.error || res.stderr || 'Код возврата != 0', 'err');
      return;
    }
    showToast('Карта мусора построена ✓', `Аннотированный план для ${runName} обновлён`, 'ok');
    document.getElementById('archiveLayerSelect').value = 'annotated';
    await loadArchiveRun();
  } catch (err) {
    showToast('Ошибка запуска YOLO26x', String(err), 'err');
  } finally {
    btn.disabled = false;
  }
}

function downloadArchiveGeoJSON() {
  const run = state.archiveRun;
  if (!run || !(run.items || []).length) {
    showToast('Нет объектов', 'В выбранном вылете нет картографированных находок', 'warn');
    return;
  }
  const content = run.geojson ? JSON.stringify(run.geojson, null, 2) : buildGeoJSONFromItems(run.items, run.run);
  downloadBlob(`waste_map_${run.run}.geojson`, 'application/geo+json;charset=utf-8', content);
  showToast('GeoJSON скачан', `Файл waste_map_${run.run}.geojson`, 'ok');
}

function downloadArchiveCSV() {
  const run = state.archiveRun;
  if (!run || !(run.items || []).length) {
    showToast('Нет объектов', 'В выбранном вылете нет картографированных находок', 'warn');
    return;
  }
  downloadBlob(`waste_map_${run.run}.csv`, 'text/csv;charset=utf-8', buildCSVFromItems(run.items));
  showToast('CSV скачан', `Файл waste_map_${run.run}.csv`, 'ok');
}

/* =========================================================================
   TAB 4: DUAL-CAMERA GSD CALCULATOR & DATASET EXTRACTOR STUDIO
   ========================================================================= */
function computeOpticsMetrics(widthPx, heightPx, fovHDeg, altM, tiltDeg) {
  const fovHRad = (fovHDeg * Math.PI) / 180;
  const fx = widthPx / (2 * Math.tan(fovHRad / 2));
  const fovVRad = 2 * Math.atan(heightPx / (2 * fx));
  const pitchRad = (Math.min(90, Math.max(15, Math.abs(tiltDeg))) * Math.PI) / 180;
  const gsdMm = (altM / (fx * Math.sin(pitchRad))) * 1000;
  const slant = altM / Math.sin(pitchRad);
  const footW = 2 * slant * Math.tan(fovHRad / 2);
  const halfV = fovVRad / 2;
  const near = (pitchRad + halfV) < (Math.PI / 2)
    ? altM / Math.tan(Math.min((89.5 * Math.PI) / 180, pitchRad + halfV))
    : -altM * Math.tan(pitchRad + halfV - Math.PI / 2);
  const far = altM / Math.tan(Math.max((8 * Math.PI) / 180, pitchRad - halfV));
  const footH = Math.min(6.0, Math.abs(far - near));
  return { gsdMm, footW, footH };
}

function updateGsdCalculator() {
  const alt = Number(document.getElementById('calibAltSlider').value);
  const tilt = Number(document.getElementById('calibTiltSlider').value);
  document.getElementById('calibAltVal').textContent = `${alt.toFixed(2)} м`;
  document.getElementById('calibTiltVal').textContent = `${tilt}°`;

  const mainM = computeOpticsMetrics(1920, 1080, 70.0, alt, tilt);
  const optM = computeOpticsMetrics(640, 480, 82.0, alt, -90.0);

  document.getElementById('gsdMainVal').textContent = `${mainM.gsdMm.toFixed(2)} мм/пикс`;
  document.getElementById('footMainVal').textContent = `${mainM.footW.toFixed(2)} × ${mainM.footH.toFixed(2)} м`;

  document.getElementById('gsdOptVal').textContent = `${optM.gsdMm.toFixed(2)} мм/пикс`;
  document.getElementById('footOptVal').textContent = `${optM.footW.toFixed(2)} × ${optM.footH.toFixed(2)} м`;

  // Scale footprints inside 3.0 x 3.0 m SVG box (190 x 180 px represents 3.0 x 3.0 m)
  const pxPerM_X = 190 / 3.0;
  const pxPerM_Y = 180 / 3.0;
  const setRect = (id, wM, hM) => {
    const el = document.getElementById(id);
    if (!el) return;
    const wPx = Math.min(186, Math.max(24, wM * pxPerM_X));
    const hPx = Math.min(176, Math.max(24, hM * pxPerM_Y));
    el.setAttribute('x', (160 - wPx / 2).toFixed(1));
    el.setAttribute('y', (102 - hPx / 2).toFixed(1));
    el.setAttribute('width', wPx.toFixed(1));
    el.setAttribute('height', hPx.toFixed(1));
  };
  setRect('svgFootMain', mainM.footW, mainM.footH);
  setRect('svgFootOpt', optM.footW, optM.footH);
}

async function syncServerGsd() {
  const altitude_m = Number(document.getElementById('calibAltSlider').value);
  const gimbal_deg = Number(document.getElementById('calibTiltSlider').value);
  updateGsdCalculator();
  try {
    const res = await apiJson('/api/calibration/gsd', 'POST', { altitude_m, gimbal_deg });
    if (res._status === 404) {
      showToast('Расчёт выполнен локально', 'Формула CameraProfile (OV13B10 + OV9281) синхронизирована', 'ok', 2400);
      return;
    }
    if (res.gsd_mm_per_px) {
      document.getElementById('gsdMainVal').textContent = `${Number(res.gsd_mm_per_px).toFixed(2)} мм/пикс`;
    }
    showToast('Сверка GSD с сервером ✓', `Высота ${altitude_m.toFixed(2)} м, угол ${gimbal_deg}°`, 'ok', 2400);
  } catch {
    showToast('Локальный расчёт GSD активен', 'Автономная физическая модель оптики', 'info', 2200);
  }
}

async function runDatasetExtractor() {
  const video = document.getElementById('studioVideoPath').value.trim();
  const out = document.getElementById('studioOutDir').value.trim();
  const min_sharpness = Number(document.getElementById('studioSharpness').value) || 120;
  const min_diff = Number(document.getElementById('studioDiff').value) || 12;
  const stride = Number(document.getElementById('studioStride').value) || 10;

  const logEl = document.getElementById('studioLog');
  const btn = document.getElementById('btnExtractDataset');
  btn.disabled = true;
  logEl.textContent += `\n[Запуск] Нарезка ${video} -> ${out} (Laplacian >= ${min_sharpness}, diff >= ${min_diff}, stride=${stride})...`;
  logEl.scrollTop = logEl.scrollHeight;

  try {
    const res = await apiJson('/api/studio/extract', 'POST', {
      video,
      video_path: video,
      out,
      out_dir: out,
      min_sharpness,
      min_diff,
      stride,
    });
    if (res._status === 404) {
      logEl.textContent += '\n[Инфо] CLI команда: python ground_station/vision/dataset_builder.py --video ' + video + ' --out ' + out;
      showToast('Команда подготовлена', 'Скопируйте строку запуска в журнале студии', 'warn');
      return;
    }
    if (!res.ok && res.error) {
      logEl.textContent += `\n[Ошибка] ${res.error}`;
      showToast('Ошибка извлечения кадров', res.error, 'err');
      return;
    }
    const count = res.saved ?? res.frames ?? 'готово';
    logEl.textContent += `\n[Успех] Извлечено резких уникальных кадров: ${count} -> ${out}`;
    logEl.scrollTop = logEl.scrollHeight;
    showToast('Датасет сформирован ✓', `Сохранено кадров: ${count}`, 'ok');
  } catch (err) {
    logEl.textContent += `\n[Сбой] ${err}`;
    showToast('Ошибка Dataset Studio', String(err), 'err');
  } finally {
    btn.disabled = false;
  }
}

/* =========================================================================
   GLOBAL KEYBOARD SHORTCUTS (Esc ALWAYS LANDS; OPTIONAL WASD GUARDED)
   ========================================================================= */
document.addEventListener('keydown', e => {
  if (e.key === 'Escape') {
    e.preventDefault();
    triggerSoftLanding();
    return;
  }

  // Never trigger flight movement while typing in any input/select/textarea
  const tag = (document.activeElement?.tagName || '').toUpperCase();
  if (tag === 'INPUT' || tag === 'SELECT' || tag === 'TEXTAREA' || document.activeElement?.isContentEditable) {
    return;
  }
  if (state.activeTab !== 'flight' || !document.getElementById('wasdToggle').checked) {
    return;
  }

  const k = e.key.toLowerCase();
  if (k === 'w' || e.key === 'ArrowUp') { e.preventDefault(); sendNudge(0.25, 0, 0, 0); }
  else if (k === 's' || e.key === 'ArrowDown') { e.preventDefault(); sendNudge(-0.25, 0, 0, 0); }
  else if (k === 'a' || e.key === 'ArrowLeft') { e.preventDefault(); sendNudge(0, -0.25, 0, 0); }
  else if (k === 'd' || e.key === 'ArrowRight') { e.preventDefault(); sendNudge(0, 0.25, 0, 0); }
  else if (k === 'r') { e.preventDefault(); sendNudge(0, 0, 0.20, 0); }
  else if (k === 'f') { e.preventDefault(); sendNudge(0, 0, -0.20, 0); }
  else if (k === 'q') { e.preventDefault(); sendNudge(0, 0, 0, -15); }
  else if (k === 'e') { e.preventDefault(); sendNudge(0, 0, 0, 15); }
});

/* -------------------- Boot Sequence -------------------- */
bindStreamHandlers(document.getElementById('streamMain'), '/stream/main', 'main');
bindStreamHandlers(document.getElementById('streamOpt'), '/stream/opt', 'opt');
renderZoneMatrix();
updateStartPosUi();
previewGimbalAngle(10);
updateGsdCalculator();
refreshCurrentWifi();
scanWifiNetworks(false);
pollLiveState();

setInterval(pollLiveState, 900);
setInterval(refreshCurrentWifi, 4500);
</script>
</body>
</html>
"""
