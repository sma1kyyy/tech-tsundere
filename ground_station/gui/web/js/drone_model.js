import THREE from './three_loader.js';

/* ============================================================================
   GEOSCAN PIONEER MINI 2 — STUDIO HARD-SURFACE DIGITAL TWIN (r160)
   - Authentic sculpted pearlescent-white teardrop removable shell (#F4F3EE)
     with 1-click switchable skins: 'white' | 'orange' (#EA631F) | 'carbon' (#20252D)
   - Dark carbon-polymer lower chassis, open Warren-truss arms with through-cut
     triangular lightening windows, side USB Type-C + microSD, rear 2S Li-Ion pack
   - Unified closed cloverleaf two-tier perimeter prop-guard bumper cage with
     concave waists, vertical ribs, radial motor spokes & graphite corner dampers
   - Translucent glossy amber-orange crescent 2-blade propellers (#F07A24,
     28°->7° pitch twist) + chrome-titanium brushless motors + GLSL amber-silver blur
   - Nose 1-axis servo gimbal OV13B10 (-80°..+30°, +10° horizon) & belly
     OV9281 (-90° global shutter) + twin ruby-IR VI5300 ToF module at Y = 0.0215
   - 120 FPS zero-allocation update loop, 8-box O(1) raycast colliders &
     tactile physical hover micro-animations (magnetic lid peek, BLDC cogging,
     power button press + RGB wave, optical micro-focus)
   ============================================================================ */

export const HOTSPOT_DEFS = [
  { id: 'power_link', defaultSide: 'left' },
  { id: 'cam_main', defaultSide: 'right' },
  { id: 'cam_opt', defaultSide: 'right' },
  { id: 'motors_front', defaultSide: 'left' },
  { id: 'motors_rear', defaultSide: 'left' },
  { id: 'rk3576_core', defaultSide: 'right' },
];

const clamp = (v, lo, hi) => (v < lo ? lo : v > hi ? hi : v);
const lerp = (a, b, t) => a + (b - a) * t;
const smoothstep = (e0, e1, x) => {
  const t = clamp((x - e0) / Math.max(1e-6, e1 - e0), 0, 1);
  return t * t * (3 - 2 * t);
};

/* ---------------- Skin Palettes ---------------- */

const SHELL_SKINS = {
  white: {
    shellHex: 0xf4f3ee,
    shellRoughness: 0.26,
    shellMetalness: 0.03,
    shellClearcoat: 0.68,
    shellClearcoatRoughness: 0.16,
    shellEnv: 1.24,
    shellUsesCarbon: false,
    shellIsLight: true,

    guardHex: 0xe6e6e1,
    guardRoughness: 0.42,
    guardMetalness: 0.08,
    guardClearcoat: 0.20,
    guardEnv: 1.15,
    guardUsesCarbon: false,
    guardIsLight: true,

    damperHex: 0x222730,
    edgeHex: 0x64748b,
    edgeOpacity: 0.11,

    decalPrimary: '#181c22',
    decalSecondary: '#475569',
    decalAccent: '#ea631f',
    decalBoxBg: 'rgba(24, 28, 34, 0.055)',
    decalBoxStroke: 'rgba(24, 28, 34, 0.22)',
  },
  orange: {
    shellHex: 0xea631f,
    shellRoughness: 0.25,
    shellMetalness: 0.05,
    shellClearcoat: 0.70,
    shellClearcoatRoughness: 0.15,
    shellEnv: 1.28,
    shellUsesCarbon: false,
    shellIsLight: true,

    guardHex: 0x282e38,
    guardRoughness: 0.46,
    guardMetalness: 0.16,
    guardClearcoat: 0.18,
    guardEnv: 1.10,
    guardUsesCarbon: false,
    guardIsLight: false,

    damperHex: 0x161a20,
    edgeHex: 0x94a3b8,
    edgeOpacity: 0.14,

    decalPrimary: '#ffffff',
    decalSecondary: '#fdece2',
    decalAccent: '#181c22',
    decalBoxBg: 'rgba(24, 28, 34, 0.16)',
    decalBoxStroke: 'rgba(255, 255, 255, 0.45)',
  },
  carbon: {
    shellHex: 0x20252d,
    shellRoughness: 0.46,
    shellMetalness: 0.15,
    shellClearcoat: 0.24,
    shellClearcoatRoughness: 0.34,
    shellEnv: 1.08,
    shellUsesCarbon: true,
    shellIsLight: false,

    guardHex: 0x1b2027,
    guardRoughness: 0.54,
    guardMetalness: 0.14,
    guardClearcoat: 0.12,
    guardEnv: 1.02,
    guardUsesCarbon: true,
    guardIsLight: false,

    damperHex: 0x111419,
    edgeHex: 0x8ea4be,
    edgeOpacity: 0.16,

    decalPrimary: '#f1f5f9',
    decalSecondary: '#94a3b8',
    decalAccent: '#f07a24',
    decalBoxBg: 'rgba(56, 189, 248, 0.10)',
    decalBoxStroke: 'rgba(240, 122, 36, 0.48)',
  },
};

/* ---------------- Procedural PBR & Silkscreen Canvas Textures ---------------- */

function createCarbonPolymerRoughnessTexture() {
  const size = 256;
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d');

  ctx.fillStyle = '#8c9098';
  ctx.fillRect(0, 0, size, size);

  const img = ctx.getImageData(0, 0, size, size);
  const d = img.data;
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const idx = (y * size + x) * 4;
      const wx = ((x >> 1) + (y >> 1)) & 1;
      const twill = ((x + y * 2) % 8 < 4) ? 10 : -10;
      const grain = ((Math.sin(x * 12.9898 + y * 78.233) * 43758.5453) % 1) * 18 - 9;
      const v = clamp(144 + (wx ? 7 : -7) + twill * 0.45 + grain, 92, 214);
      d[idx] = v;
      d[idx + 1] = v;
      d[idx + 2] = v;
      d[idx + 3] = 255;
    }
  }
  ctx.putImageData(img, 0, 0);

  const tex = new THREE.CanvasTexture(canvas);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(6, 6);
  tex.anisotropy = 4;
  return tex;
}

function drawTopShellSilkscreen(canvas, skinKey = 'white') {
  const pal = SHELL_SKINS[skinKey] || SHELL_SKINS.white;
  const w = canvas.width;
  const h = canvas.height;
  const ctx = canvas.getContext('2d');

  ctx.clearRect(0, 0, w, h);

  // Subtle registration ticks
  ctx.strokeStyle = pal.decalBoxStroke;
  ctx.lineWidth = 2.5;
  const padX = 52;
  const padY = 34;
  const tick = 18;
  const corners = [
    [padX, padY, 1, 1],
    [w - padX, padY, -1, 1],
    [padX, h - padY, 1, -1],
    [w - padX, h - padY, -1, -1],
  ];
  for (const [cx, cy, sx, sy] of corners) {
    ctx.beginPath();
    ctx.moveTo(cx, cy + sy * tick);
    ctx.lineTo(cx, cy);
    ctx.lineTo(cx + sx * tick, cy);
    ctx.stroke();
  }

  // Forward heading chevron (top of canvas maps to +Z Nose!)
  ctx.fillStyle = pal.decalAccent;
  ctx.beginPath();
  ctx.moveTo(w / 2, 50);
  ctx.lineTo(w / 2 + 24, 86);
  ctx.lineTo(w / 2, 75);
  ctx.lineTo(w / 2 - 24, 86);
  ctx.closePath();
  ctx.fill();

  // Geoscan stylized horizon bar
  ctx.fillStyle = pal.decalAccent;
  ctx.fillRect(w / 2 - 58, 108, 116, 4);

  // Crisp GEOSCAN // PIONEER MINI 2 silkscreen typography
  ctx.textAlign = 'center';
  ctx.fillStyle = pal.decalPrimary;
  ctx.font = '800 42px "IBM Plex Sans", -apple-system, BlinkMacSystemFont, sans-serif';
  ctx.fillText('GEOSCAN', w / 2, 156);

  ctx.fillStyle = pal.decalSecondary;
  ctx.font = '700 22px "IBM Plex Mono", ui-monospace, SFMono-Regular, Menlo, monospace';
  ctx.fillText('PIONEER MINI 2', w / 2, 188);

  // Technical divider line
  ctx.strokeStyle = pal.decalBoxStroke;
  ctx.lineWidth = 1.5;
  ctx.beginPath();
  ctx.moveTo(92, 214);
  ctx.lineTo(w - 92, 214);
  ctx.stroke();

  // Lower AI / RK3576 technical spec badge
  ctx.fillStyle = pal.decalBoxBg;
  ctx.fillRect(78, 344, w - 156, 76);
  ctx.strokeStyle = pal.decalBoxStroke;
  ctx.lineWidth = 2;
  ctx.strokeRect(78, 344, w - 156, 76);

  ctx.fillStyle = pal.decalPrimary;
  ctx.font = '700 21px "IBM Plex Mono", ui-monospace, monospace';
  ctx.fillText('GEOSCAN // PIONEER MINI 2', w / 2, 376);

  ctx.fillStyle = pal.decalSecondary;
  ctx.font = '600 16px "IBM Plex Mono", ui-monospace, monospace';
  ctx.fillText('RK3576 · 6 TOPS NPU · DUAL CSI', w / 2, 403);
}

function createSocDieTexture() {
  const s = 256;
  const canvas = document.createElement('canvas');
  canvas.width = s;
  canvas.height = s;
  const ctx = canvas.getContext('2d');

  ctx.fillStyle = '#12161c';
  ctx.fillRect(0, 0, s, s);
  ctx.strokeStyle = 'rgba(234, 179, 8, 0.65)';
  ctx.lineWidth = 4;
  ctx.strokeRect(10, 10, s - 20, s - 20);

  ctx.fillStyle = '#e2e8f0';
  ctx.textAlign = 'center';
  ctx.font = '700 26px ui-monospace, monospace';
  ctx.fillText('ROCKCHIP', s / 2, 88);
  ctx.fillStyle = '#38bdf8';
  ctx.font = '800 36px ui-monospace, monospace';
  ctx.fillText('RK3576', s / 2, 136);
  ctx.fillStyle = '#f59e0b';
  ctx.font = '700 18px ui-monospace, monospace';
  ctx.fillText('NPU 6.0 TOPS · AI', s / 2, 178);

  ctx.fillStyle = '#eab308';
  ctx.beginPath();
  ctx.arc(32, 32, 7, 0, Math.PI * 2);
  ctx.fill();

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

function createBellyOpticsSilkscreen() {
  const w = 256;
  const h = 384;
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d');

  ctx.clearRect(0, 0, w, h);
  ctx.strokeStyle = 'rgba(148, 163, 184, 0.32)';
  ctx.lineWidth = 2;
  ctx.strokeRect(14, 14, w - 28, h - 28);

  ctx.fillStyle = 'rgba(241, 245, 249, 0.85)';
  ctx.textAlign = 'center';
  ctx.font = '700 15px ui-monospace, monospace';
  ctx.fillText('OPT · OV9281 -90°', w / 2, 44);
  ctx.fillStyle = 'rgba(56, 189, 248, 0.85)';
  ctx.font = '600 13px ui-monospace, monospace';
  ctx.fillText('GLOBAL SHUTTER 1280×800', w / 2, 64);

  ctx.fillStyle = 'rgba(240, 122, 36, 0.92)';
  ctx.font = '700 14px ui-monospace, monospace';
  ctx.fillText('VI5300 LASER ToF · IR', w / 2, h - 32);

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

function createBatteryLabelTexture() {
  const w = 256;
  const h = 128;
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d');

  ctx.fillStyle = '#181c23';
  ctx.fillRect(0, 0, w, h);
  ctx.strokeStyle = 'rgba(234, 99, 31, 0.72)';
  ctx.lineWidth = 3;
  ctx.strokeRect(8, 8, w - 16, h - 16);

  ctx.fillStyle = '#ea631f';
  ctx.fillRect(18, 20, 8, h - 40);

  ctx.fillStyle = '#f1f5f9';
  ctx.font = '700 22px ui-monospace, monospace';
  ctx.fillText('GEOSCAN 2S', 38, 48);
  ctx.fillStyle = '#94a3b8';
  ctx.font = '600 16px ui-monospace, monospace';
  ctx.fillText('Li-Ion 7.4V · 1300mAh', 38, 76);
  ctx.fillStyle = '#38bdf8';
  ctx.font = '600 14px ui-monospace, monospace';
  ctx.fillText('SMART CARTRIDGE // 9.6Wh', 38, 100);

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

/* ---------------- Precision Hard-Surface CAD Geometry Builders ---------------- */

function createChamferBoxGeo(w, h, d, radius = 0.008, bevel = 0.0025) {
  const shape = new THREE.Shape();
  const hw = Math.max(0.0015, w / 2 - bevel);
  const hd = Math.max(0.0015, d / 2 - bevel);
  const r = Math.min(radius, hw * 0.85, hd * 0.85);

  shape.moveTo(-hw + r, -hd);
  shape.lineTo(hw - r, -hd);
  shape.quadraticCurveTo(hw, -hd, hw, -hd + r);
  shape.lineTo(hw, hd - r);
  shape.quadraticCurveTo(hw, hd, hw - r, hd);
  shape.lineTo(-hw + r, hd);
  shape.quadraticCurveTo(-hw, hd, -hw, hd - r);
  shape.lineTo(-hw, -hd + r);
  shape.quadraticCurveTo(-hw, -hd, -hw + r, -hd);

  const depth = Math.max(0.001, h - bevel * 2);
  const geo = new THREE.ExtrudeGeometry(shape, {
    depth,
    bevelEnabled: bevel > 0,
    bevelThickness: bevel,
    bevelSize: bevel,
    bevelSegments: 2,
    curveSegments: 8,
  });
  geo.rotateX(-Math.PI / 2);
  geo.translate(0, -depth / 2, 0);
  geo.computeVertexNormals();
  return geo;
}

/**
 * Evaluates the sculpted 3D teardrop shell surface of Geoscan Pioneer Mini 2:
 * bodyL ~ 0.168 (z in [-0.080 .. +0.088]), bodyW ~ 0.106 (x in [-0.053 .. +0.053]),
 * wide sloped nose camera recess, molded shoulder seam crease, and recessed top power dish.
 */
function evalPioneerShellPoint(s, u) {
  // s: 0 (rear tail -0.080) -> 1 (front nose brow +0.088), bodyL = 0.168
  const zMin = -0.080;
  const zMax = 0.088;
  const zBase = lerp(zMin, zMax, s);

  // Sculpted teardrop planform half-width (max 0.053 => bodyW = 0.106 at s ~ 0.57)
  let halfW;
  if (s < 0.57) {
    const t = clamp(s / 0.57, 0, 1);
    halfW = 0.022 + 0.031 * Math.pow(Math.sin(t * Math.PI * 0.5), 0.74);
  } else {
    const t = clamp((s - 0.57) / 0.43, 0, 1);
    halfW = 0.053 - 0.022 * Math.pow(t, 1.38);
  }

  const x = u * halfW;
  const au = Math.abs(u);

  // Nose recessed brow arch (scoops inward in Z and upward in Y over OV13B10 gimbal niche)
  const noseCutWindow = smoothstep(0.76, 1.0, s) * Math.max(0, Math.cos(clamp(au / 0.76, 0, 1) * Math.PI * 0.5));
  const z = zBase - noseCutWindow * 0.0085;

  // Lower parting waterline where white shell meets dark lower carbon chassis
  const tailKick = (1.0 - smoothstep(0.0, 0.22, s)) * 0.0055;
  const noseRise = smoothstep(0.68, 1.0, s) * 0.0095;
  const yRim = 0.0725 + tailKick + noseRise + noseCutWindow * 0.0075;

  // Aerodynamic teardrop dorsal spine height
  const rearArch = smoothstep(0.0, 0.46, s);
  const frontSlope = 1.0 - 0.62 * Math.pow(smoothstep(0.50, 1.0, s), 1.45);
  const yCrown = 0.0825 + 0.0295 * Math.pow(rearArch, 0.72) * frontSlope;

  // Hard-surface automotive transverse section with molded shoulder crease at au ~ 0.57
  let sectionFactor;
  if (au <= 0.54) {
    const q = au / 0.54;
    sectionFactor = 1.0 - 0.14 * q * q;
  } else if (au <= 0.61) {
    // Crisp molded panel crease / shoulder chamfer
    const q = (au - 0.54) / 0.07;
    sectionFactor = lerp(0.86, 0.75, smoothstep(0, 1, q));
  } else {
    const q = (au - 0.61) / 0.39;
    sectionFactor = 0.75 * Math.sqrt(Math.max(0, 1.0 - q * q * 0.985));
  }

  let y = lerp(yRim, yCrown, sectionFactor);

  // Molded longitudinal panel groove indent along au = 0.575
  const grooveDist = Math.abs(au - 0.575);
  if (grooveDist < 0.032 && s > 0.08 && s < 0.92) {
    const gMask = (1.0 - grooveDist / 0.032) * smoothstep(0.08, 0.16, s) * (1.0 - smoothstep(0.84, 0.92, s));
    y -= 0.0009 * gMask;
  }

  // Recessed tactical power button dish around (x = 0, z = -0.044)
  const dxBtn = x;
  const dzBtn = z - (-0.044);
  const rBtn = Math.hypot(dxBtn, dzBtn);
  if (rBtn < 0.0175) {
    const dish = 1.0 - smoothstep(0.0105, 0.0175, rBtn);
    y -= 0.0026 * dish;
  }

  return { x, y, z, yRim };
}

function createSculptedTeardropShellGeo() {
  const segS = 44;
  const segU = 36;
  const positions = [];
  const uvs = [];
  const indices = [];

  // 1. Outer sculpted dome grid: i along -Z -> +Z, j along -X -> +X
  for (let i = 0; i <= segS; i++) {
    const s = i / segS;
    for (let j = 0; j <= segU; j++) {
      const u = (j / segU) * 2.0 - 1.0;
      const p = evalPioneerShellPoint(s, u);
      positions.push(p.x, p.y, p.z);
      uvs.push(j / segU, s);
    }
  }

  const rowStride = segU + 1;
  for (let i = 0; i < segS; i++) {
    for (let j = 0; j < segU; j++) {
      const a = i * rowStride + j;
      const b = (i + 1) * rowStride + j;
      const c = (i + 1) * rowStride + (j + 1);
      const d = i * rowStride + (j + 1);
      // Outward (+Y) CCW winding
      indices.push(a, b, c, a, c, d);
    }
  }

  // 2. Molded 2.4mm shell thickness perimeter return lip (visible during magnetic peek & explode!)
  const perimeterSamples = [];
  for (let i = 0; i <= segS; i++) perimeterSamples.push({ s: i / segS, u: 1.0 });
  for (let j = segU - 1; j >= 0; j--) perimeterSamples.push({ s: 1.0, u: (j / segU) * 2.0 - 1.0 });
  for (let i = segS - 1; i >= 0; i--) perimeterSamples.push({ s: i / segS, u: -1.0 });
  for (let j = 1; j <= segU; j++) perimeterSamples.push({ s: 0.0, u: (j / segU) * 2.0 - 1.0 });

  const lipBase = positions.length / 3;
  for (let k = 0; k < perimeterSamples.length; k++) {
    const ps = perimeterSamples[k];
    const outer = evalPioneerShellPoint(ps.s, ps.u);
    const innerS = lerp(0.5, ps.s, 0.955);
    const innerU = ps.u * 0.92;
    const innerRef = evalPioneerShellPoint(innerS, innerU);
    positions.push(outer.x, outer.y, outer.z);
    uvs.push(0, 0);
    positions.push(innerRef.x, outer.y - 0.0014, innerRef.z);
    uvs.push(0, 1);
  }

  for (let k = 0; k < perimeterSamples.length - 1; k++) {
    const o0 = lipBase + k * 2;
    const i0 = o0 + 1;
    const o1 = lipBase + (k + 1) * 2;
    const i1 = o1 + 1;
    indices.push(o0, o1, i1, o0, i1, i0);
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geo.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  geo.setIndex(indices);
  geo.computeVertexNormals();
  return geo;
}

/**
 * Builds a surface-conforming curved decal mesh hugging the central dorsal dome
 * so GEOSCAN // PIONEER MINI 2 silkscreen never clips or floats.
 */
function createConformingShellDecalGeo() {
  const segS = 18;
  const segU = 14;
  const sMin = 0.34; // aft of power button (-0.023)
  const sMax = 0.89; // nose slope (+0.070)
  const uMax = 0.48;

  const positions = [];
  const uvs = [];
  const indices = [];

  for (let i = 0; i <= segS; i++) {
    const vs = i / segS;
    const s = lerp(sMin, sMax, vs);
    for (let j = 0; j <= segU; j++) {
      // Note: looking from +Y down onto the drone with +Z nose upward on canvas:
      // Left of canvas (uv.x = 0) corresponds to +X (port), right of canvas (uv.x = 1) corresponds to -X (starboard)!
      const vu = j / segU;
      const u = lerp(uMax, -uMax, vu);
      const p = evalPioneerShellPoint(s, u);
      positions.push(p.x, p.y + 0.00045, p.z);
      uvs.push(vu, vs);
    }
  }

  const stride = segU + 1;
  for (let i = 0; i < segS; i++) {
    for (let j = 0; j < segU; j++) {
      // Since u runs +uMax -> -uMax (right-to-left in +X), reverse quad winding so normal points +Y!
      const a = i * stride + j;
      const b = (i + 1) * stride + j;
      const c = (i + 1) * stride + (j + 1);
      const d = i * stride + (j + 1);
      indices.push(a, c, b, a, d, c);
    }
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geo.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  geo.setIndex(indices);
  geo.computeVertexNormals();
  return geo;
}

function createLowerChassisTubGeo() {
  // Lower dark carbon-polymer monocoque matching the teardrop upper shell footprint
  const shape = new THREE.Shape();
  const wf = 0.032;
  const wm = 0.050;
  const wr = 0.036;
  const lf = 0.088;
  const lr = 0.082;

  shape.moveTo(-wf * 0.78, lf);
  shape.quadraticCurveTo(0, lf + 0.005, wf * 0.78, lf);
  shape.lineTo(wf, lf * 0.72);
  shape.quadraticCurveTo(wm + 0.003, lf * 0.16, wm, -lr * 0.16);
  shape.lineTo(wr, -lr * 0.86);
  shape.quadraticCurveTo(wr * 0.85, -lr, wr * 0.55, -lr);
  shape.lineTo(-wr * 0.55, -lr);
  shape.quadraticCurveTo(-wr * 0.85, -lr, -wr, -lr * 0.86);
  shape.lineTo(-wm, -lr * 0.16);
  shape.quadraticCurveTo(-wm - 0.003, lf * 0.16, -wf, lf * 0.72);
  shape.closePath();

  const bevel = 0.0035;
  const height = 0.046;
  const depth = height - bevel * 2;
  const geo = new THREE.ExtrudeGeometry(shape, {
    depth,
    bevelEnabled: true,
    bevelThickness: bevel,
    bevelSize: bevel,
    bevelSegments: 2,
    curveSegments: 10,
  });
  geo.rotateX(Math.PI / 2);
  geo.translate(0, depth / 2, 0);
  geo.computeVertexNormals();
  return geo;
}

/**
 * Builds an open Warren-truss structural arm web with 3 genuine through-cut
 * rounded triangular lightening windows (сквозные треугольные окна).
 * Local Z runs from 0 (fuselage root) to armLen (motor cup).
 */
function createFlatTrussArmGeo(armLen, wRoot = 0.0305, wTip = 0.0212, thickness = 0.0086) {
  const halfAt = (z) => lerp(wRoot, wTip, clamp(z / armLen, 0, 1)) * 0.5;
  const shape = new THREE.Shape();
  const N = 20;
  const zEnd = armLen - 0.004;
  shape.moveTo(0, -halfAt(0));
  for (let i = 1; i <= N; i++) { const z = (i / N) * zEnd; shape.lineTo(z, -halfAt(z)); }
  shape.lineTo(armLen, -halfAt(armLen) * 0.55);
  shape.lineTo(armLen, halfAt(armLen) * 0.55);
  for (let i = N; i >= 1; i--) { const z = (i / N) * zEnd; shape.lineTo(z, halfAt(z)); }
  shape.lineTo(0, halfAt(0));
  shape.closePath();

  const slotLen = armLen * 0.60;
  const slotW = 0.0066;
  const off = 0.0043;
  const z0 = (armLen - slotLen) * 0.5;
  for (const s of [-1, 1]) {
    const hole = new THREE.Path();
    const x0 = z0, x1 = z0 + slotLen;
    const y0 = s * off - slotW * 0.5, y1 = s * off + slotW * 0.5;
    const r = slotW * 0.5;
    hole.moveTo(x0 + r, y0);
    hole.lineTo(x1 - r, y0);
    hole.quadraticCurveTo(x1, y0, x1, y0 + r);
    hole.lineTo(x1, y1 - r);
    hole.quadraticCurveTo(x1, y1, x1 - r, y1);
    hole.lineTo(x0 + r, y1);
    hole.quadraticCurveTo(x0, y1, x0, y1 - r);
    hole.lineTo(x0, y0 + r);
    hole.quadraticCurveTo(x0, y0, x0 + r, y0);
    hole.closePath();
    shape.holes.push(hole);
  }

  const geo = new THREE.ExtrudeGeometry(shape, {
    depth: thickness, bevelEnabled: true, bevelThickness: 0.0006,
    bevelSize: 0.0005, bevelSegments: 1, curveSegments: 6,
  });
  geo.rotateY(-Math.PI / 2);
  geo.rotateZ(Math.PI / 2);
  geo.translate(0, thickness * 0.5, 0);
  geo.computeVertexNormals();
  return geo;
}

function createOpenTrussArmWebGeo(armLen, hRoot = 0.0165, hTip = 0.0115, thickness = 0.0068) {
  const shape = new THREE.Shape();
  const hAt = (z) => lerp(hRoot, hTip, clamp(z / armLen, 0, 1));

  shape.moveTo(0, -hRoot * 0.5);
  shape.lineTo(armLen, -hTip * 0.5);
  shape.lineTo(armLen, hTip * 0.5);
  shape.lineTo(0, hRoot * 0.5);
  shape.closePath();

  // Punch 3 alternating Warren-truss triangular lightening windows right through the web!
  const marginEnd = 0.009;
  const usable = armLen - marginEnd * 2;
  if (usable > 0.028) {
    const bay = usable / 3.0;
    for (let k = 0; k < 3; k++) {
      const z0 = marginEnd + k * bay + 0.0020;
      const z1 = marginEnd + (k + 1) * bay - 0.0020;
      const zm = (z0 + z1) * 0.5;
      if (z1 - z0 < 0.006) continue;

      const chordMargin = 0.0027;
      const upTri = (k % 2 === 0);
      const pts = upTri
        ? [
            new THREE.Vector2(z0, -hAt(z0) * 0.5 + chordMargin),
            new THREE.Vector2(z1, -hAt(z1) * 0.5 + chordMargin),
            new THREE.Vector2(zm, hAt(zm) * 0.5 - chordMargin),
          ]
        : [
            new THREE.Vector2(z0, hAt(z0) * 0.5 - chordMargin),
            new THREE.Vector2(zm, -hAt(zm) * 0.5 + chordMargin),
            new THREE.Vector2(z1, hAt(z1) * 0.5 - chordMargin),
          ];

      // Rounded triangle hole path (CW winding inside CCW outer shape)
      const hole = new THREE.Path();
      const n = pts.length;
      for (let i = 0; i < n; i++) {
        const pPrev = pts[(i + n - 1) % n];
        const pCurr = pts[i];
        const pNext = pts[(i + 1) % n];
        const vA = pPrev.clone().sub(pCurr).setLength(0.0014).add(pCurr);
        const vB = pNext.clone().sub(pCurr).setLength(0.0014).add(pCurr);
        if (i === 0) hole.moveTo(vA.x, vA.y);
        else hole.lineTo(vA.x, vA.y);
        hole.quadraticCurveTo(pCurr.x, pCurr.y, vB.x, vB.y);
      }
      hole.closePath();
      shape.holes.push(hole);
    }
  }

  const geo = new THREE.ExtrudeGeometry(shape, {
    depth: thickness,
    bevelEnabled: true,
    bevelThickness: 0.0006,
    bevelSize: 0.0005,
    bevelSegments: 1,
    curveSegments: 5,
  });
  // Shape X -> local +Z, Shape Y -> local +Y, Extrude Z -> local X centered at 0
  geo.rotateY(-Math.PI / 2);
  geo.translate(thickness * 0.5, 0, 0);
  geo.computeVertexNormals();
  return geo;
}

/**
 * Generates an analytically G1-tangent closed cloverleaf perimeter point list
 * matching the signature Geoscan Pioneer Mini 2 unified prop-guard bumper!
 * Clockwise when viewed from +Y: Front(0,+Z) -> FL(+X,+Z) -> Side(+X,0) -> RL(+X,-Z) -> Rear(0,-Z) -> RR -> Side(-X,0) -> FR -> Front.
 */
function generateCloverleafPerimeterPoints(rx = 0.100, rz = 0.105, Rg = 0.075) {
  // Concave waist indents at X=0 (front/rear) and Z=0 (left/right)
  const dSide = 0.041; // side waist at X = ±(rx + dSide) = ±0.141
  const dFront = 0.037; // front/rear waist at Z = ±(rz + dFront) = ±0.142

  // Exact Apollonius external tangent fillet circle radii:
  const RfSide = (rz * rz + dSide * dSide - Rg * Rg) / (2 * (Rg - dSide));
  const RfFront = (rx * rx + dFront * dFront - Rg * Rg) / (2 * (Rg - dFront));

  const cxSide = rx + dSide + RfSide;
  const czFront = rz + dFront + RfFront;

  // Exact tangency angles on FL rotor circle (+rx, +rz):
  // Angle convention: phi = atan2(x - cx, z - cz) so 0 = +Z, PI/2 = +X
  const phiFrontTan = Math.atan2(-rx, czFront - rz); // negative angle (toward X=0)
  const phiSideTan = Math.atan2(cxSide - rx, -rz); // > PI/2 (toward Z=0)

  // Tangency half-spans on the concave fillet circles:
  const waistFrontHalf = Math.atan2(rx, czFront - rz);
  const waistSideHalf = Math.atan2(rz, cxSide - rx);

  const rawPts = [];
  const pushArc = (cx, cz, rad, a0, a1, steps, includeEnd = false) => {
    const limit = includeEnd ? steps : steps - 1;
    for (let i = 0; i <= limit; i++) {
      const t = i / steps;
      const a = lerp(a0, a1, t);
      const x = cx + rad * Math.sin(a);
      const z = cz + rad * Math.cos(a);
      // Subtle upward camera-brow arch at the front nose waist so OV13B10 FOV is 100% clear even at +30°!
      let yArch = 0;
      if (z > 0.115 && Math.abs(x) < 0.056) {
        const w = Math.cos((x / 0.056) * Math.PI * 0.5);
        yArch = 0.0068 * w * w * smoothstep(0.115, 0.136, z);
      }
      rawPts.push(new THREE.Vector3(x, yArch, z));
    }
  };

  const arcSteps = 22;
  const waistSteps = 12;

  // 1. Half of Front waist: X=0 -> FL tangency (center (0, +czFront), angle PI -> PI - waistFrontHalf)
  pushArc(0, czFront, RfFront, Math.PI, Math.PI - waistFrontHalf, waistSteps / 2);
  // 2. FL outer rotor arc (+rx, +rz): phiFrontTan -> phiSideTan
  pushArc(rx, rz, Rg, phiFrontTan, phiSideTan, arcSteps);
  // 3. Left (+X) concave side waist (center (+cxSide, 0)): -PI/2 + waistSideHalf -> -PI/2 - waistSideHalf
  pushArc(cxSide, 0, RfSide, -Math.PI / 2 + waistSideHalf, -Math.PI / 2 - waistSideHalf, waistSteps);
  // 4. RL outer rotor arc (+rx, -rz): (PI - phiSideTan) -> (PI - phiFrontTan)
  pushArc(rx, -rz, Rg, Math.PI - phiSideTan, Math.PI - phiFrontTan, arcSteps);
  // 5. Rear (-Z) concave waist (center (0, -czFront)): waistFrontHalf -> -waistFrontHalf
  pushArc(0, -czFront, RfFront, waistFrontHalf, -waistFrontHalf, waistSteps);
  // 6. RR outer rotor arc (-rx, -rz): (PI + phiFrontTan) -> (PI + phiSideTan)
  pushArc(-rx, -rz, Rg, Math.PI + phiFrontTan, Math.PI + phiSideTan, arcSteps);
  // 7. Right (-X) concave side waist (center (-cxSide, 0)): PI/2 + waistSideHalf -> PI/2 - waistSideHalf
  pushArc(-cxSide, 0, RfSide, Math.PI / 2 + waistSideHalf, Math.PI / 2 - waistSideHalf, waistSteps);
  // 8. FR outer rotor arc (-rx, +rz): (2*PI - phiSideTan) -> (2*PI - phiFrontTan)
  pushArc(-rx, rz, Rg, Math.PI * 2 - phiSideTan, Math.PI * 2 - phiFrontTan, arcSteps);
  // 9. Second half of Front waist: FR tangency -> X=0
  pushArc(0, czFront, RfFront, Math.PI + waistFrontHalf, Math.PI, waistSteps / 2);

  // Smooth via closed CatmullRomCurve3 for silky C2 reflections along the entire perimeter
  const curve = new THREE.CatmullRomCurve3(rawPts, true, 'centripetal', 0.35);
  return { curve, Rg, dSide, dFront };
}

/**
 * Sweeps a 2D cross-section profile [(outOffset, upOffset), ...] (ordered CCW)
 * along a sub-range [uStart..uEnd] of a closed clockwise-from-top curve.
 */
function createSweptPerimeterRailGeo(curve, uStart, uEnd, steps, profile2D, yOffset = 0) {
  const positions = [];
  const normals = [];
  const indices = [];
  const upWorld = new THREE.Vector3(0, 1, 0);
  const pLen = profile2D.length;
  const isClosedLoop = Math.abs((uEnd - uStart) - 1.0) < 1e-5;

  const pt = new THREE.Vector3();
  const tan = new THREE.Vector3();
  const outward = new THREE.Vector3();
  const upFrame = new THREE.Vector3();

  for (let i = 0; i <= steps; i++) {
    const u = (uStart + (uEnd - uStart) * (i / steps)) % 1.0;
    curve.getPointAt(u < 0 ? u + 1 : u, pt);
    curve.getTangentAt(u < 0 ? u + 1 : u, tan);

    // Clockwise loop in XZ when viewed from +Y => T × Up points strictly OUTWARD!
    outward.crossVectors(tan, upWorld).normalize();
    upFrame.crossVectors(outward, tan).normalize();

    for (let j = 0; j < pLen; j++) {
      const [px, py, nx, ny] = profile2D[j];
      const vx = pt.x + outward.x * px + upFrame.x * py;
      const vy = pt.y + yOffset + outward.y * px + upFrame.y * py;
      const vz = pt.z + outward.z * px + upFrame.z * py;
      positions.push(vx, vy, vz);

      const vnx = outward.x * nx + upFrame.x * ny;
      const vny = outward.y * nx + upFrame.y * ny;
      const vnz = outward.z * nx + upFrame.z * ny;
      normals.push(vnx, vny, vnz);
    }
  }

  for (let i = 0; i < steps; i++) {
    const r0 = i * pLen;
    const r1 = (i + 1) * pLen;
    for (let j = 0; j < pLen; j++) {
      const jNext = (j + 1) % pLen;
      const a = r0 + j;
      const b = r1 + j;
      const c = r1 + jNext;
      const d = r0 + jNext;
      indices.push(a, b, c, a, c, d);
    }
  }

  // Cap open ends cleanly when splitting front/rear or creating corner damper cuffs
  if (!isClosedLoop) {
    for (const [ringStart, flip] of [[0, true], [steps * pLen, false]]) {
      let cx = 0;
      let cy = 0;
      let cz = 0;
      for (let j = 0; j < pLen; j++) {
        cx += positions[(ringStart + j) * 3];
        cy += positions[(ringStart + j) * 3 + 1];
        cz += positions[(ringStart + j) * 3 + 2];
      }
      const cIdx = positions.length / 3;
      positions.push(cx / pLen, cy / pLen, cz / pLen);
      normals.push(0, 1, 0);
      for (let j = 0; j < pLen; j++) {
        const jNext = (j + 1) % pLen;
        if (flip) indices.push(cIdx, ringStart + jNext, ringStart + j);
        else indices.push(cIdx, ringStart + j, ringStart + jNext);
      }
    }
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geo.setAttribute('normal', new THREE.Float32BufferAttribute(normals, 3));
  geo.setIndex(indices);
  geo.computeVertexNormals();
  return geo;
}

function makeChamferProfile2D(halfW, halfH, bevel = 0.0007) {
  const raw = [
    [halfW, -halfH + bevel],
    [halfW, halfH - bevel],
    [halfW - bevel, halfH],
    [-halfW + bevel, halfH],
    [-halfW, halfH - bevel],
    [-halfW, -halfH + bevel],
    [-halfW + bevel, -halfH],
    [halfW - bevel, -halfH],
  ];
  return raw.map(([x, y]) => {
    const len = Math.hypot(x, y) || 1;
    return [x, y, x / len, y / len];
  });
}

/**
 * Generates an authentic Geoscan Pioneer Mini 2 crescent (серповидный) 2-blade propeller
 * with continuous pitch twist from 28° at root to 7° at tip, scimitar leading-edge sweep,
 * and verified outward surface normals for both CW (+1) and CCW (-1) spin directions!
 */
function createCrescentPropellerGeo(radius = 0.0635, spinDir = 1) {
  const radialSegs = 24;
  const chordSegs = 8;
  const positions = [];
  const normals = [];
  const indices = [];

  const addBlade = (azimuthOffset) => {
    const baseVertex = positions.length / 3;
    const rings = [];
    const loopSteps = chordSegs * 2;

    for (let i = 0; i <= radialSegs; i++) {
      const u = i / radialSegs;
      const r = lerp(0.0072, radius, u);

      // Crescent / scimitar chord envelope
      const neck = smoothstep(0.0, 0.22, u);
      const tipTaper = Math.sqrt(Math.max(0.012, 1.0 - Math.pow(Math.max(0, (u - 0.36) / 0.64), 1.9)));
      const chord = 0.0156 * (0.38 + 0.78 * neck) * tipTaper;

      // Pronounced crescent forward curve mid-span + swept aero tip
      const crescentSweep = Math.sin(u * Math.PI * 0.92) * 0.0038 - Math.pow(u, 2.5) * 0.0046;

      // Exact requested pitch twist: 28° at root -> 7° at tip!
      const pitchRad = THREE.MathUtils.degToRad(lerp(28.0, 7.0, Math.pow(u, 0.78))) * spinDir;
      const thickness = lerp(0.0021, 0.00052, u) * tipTaper;

      const ringVerts = [];
      for (let j = 0; j < loopSteps; j++) {
        const ang = (j / loopSteps) * Math.PI * 2;
        const cNorm = Math.cos(ang) * 0.5;
        const isTop = Math.sin(ang) >= 0;

        const xc = cNorm + 0.5;
        const yt = 5.0 * thickness * (
          0.2969 * Math.sqrt(Math.max(0, xc)) -
          0.1260 * xc -
          0.3516 * xc * xc +
          0.2843 * xc * xc * xc -
          0.1015 * xc * xc * xc * xc
        );
        const camber = 0.0009 * Math.sin(xc * Math.PI) * (1 - u * 0.38);
        const localY = camber + (isTop ? yt : -yt * 0.62);
        const localZ = (cNorm * chord + crescentSweep) * spinDir;

        const cosP = Math.cos(pitchRad);
        const sinP = Math.sin(pitchRad);
        const twistedZ = localZ * cosP - localY * sinP;
        const twistedY = localZ * sinP + localY * cosP;

        const cosA = Math.cos(azimuthOffset);
        const sinA = Math.sin(azimuthOffset);
        const vx = r * cosA - twistedZ * sinA;
        const vz = r * sinA + twistedZ * cosA;
        const vy = twistedY;

        positions.push(vx, vy, vz);
        normals.push(0, isTop ? 1 : -1, 0);
        ringVerts.push(baseVertex + rings.length * loopSteps + j);
      }
      rings.push(ringVerts);
    }

    for (let i = 0; i < radialSegs; i++) {
      const r0 = rings[i];
      const r1 = rings[i + 1];
      for (let j = 0; j < loopSteps; j++) {
        const jNext = (j + 1) % loopSteps;
        const a = r0[j];
        const b = r1[j];
        const c = r1[jNext];
        const d = r0[jNext];
        if (spinDir > 0) {
          indices.push(a, b, c, a, c, d);
        } else {
          // Flip winding when Z was mirrored by spinDir = -1 so normals point strictly outward!
          indices.push(a, c, b, a, d, c);
        }
      }
    }

    const tipRing = rings[radialSegs];
    const tipCenterIdx = positions.length / 3;
    const cosA = Math.cos(azimuthOffset);
    const sinA = Math.sin(azimuthOffset);
    positions.push(radius * cosA, 0, radius * sinA);
    normals.push(cosA, 0, sinA);
    for (let j = 0; j < loopSteps; j++) {
      const jNext = (j + 1) % loopSteps;
      if (spinDir > 0) {
        indices.push(tipRing[j], tipCenterIdx, tipRing[jNext]);
      } else {
        indices.push(tipRing[j], tipRing[jNext], tipCenterIdx);
      }
    }
  };

  addBlade(0);
  addBlade(Math.PI);

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geo.setAttribute('normal', new THREE.Float32BufferAttribute(normals, 3));
  geo.setIndex(indices);
  geo.computeVertexNormals();
  return geo;
}

/* ---------------- Custom GLSL Shaders (Amber-Silver Rotor Blur & RGB Wave Halo) ---------------- */

function createRotorBlurShaderMaterial(spinDir = 1) {
  return new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    side: THREE.DoubleSide,
    uniforms: {
      uRpm: { value: 0.0 },
      uPhase: { value: 0.0 },
      uSpinDir: { value: spinDir },
      uTime: { value: 0.0 },
      uOpacityBoost: { value: 1.0 },
      uHighlight: { value: 0.0 },
    },
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      void main() {
        vUv = uv;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      uniform float uRpm;
      uniform float uPhase;
      uniform float uSpinDir;
      uniform float uTime;
      uniform float uOpacityBoost;
      uniform float uHighlight;

      varying vec2 vUv;

      void main() {
        vec2 p = (vUv - 0.5) * 2.0;
        float r = length(p);
        if (r > 1.0 || r < 0.13) discard;

        float vis = smoothstep(0.06, 0.36, uRpm);
        if (vis <= 0.002) discard;

        float theta = atan(p.y, p.x);

        // Crescent sweeping dual-blade motion-blur trail
        float crescentTwist = r * 1.45 * uSpinDir;
        float rotAngle = theta - uSpinDir * uPhase + crescentTwist * 0.45;
        float twoBlade = 0.5 + 0.5 * cos(2.0 * rotAngle);
        float fourHarmonic = 0.5 + 0.5 * cos(4.0 * rotAngle - crescentTwist);

        float streakSharp = mix(3.4, 0.62, smoothstep(0.18, 0.94, uRpm));
        float bladeDensity = mix(pow(twoBlade, streakSharp), mix(0.58, 0.96, fourHarmonic), smoothstep(0.32, 0.96, uRpm));

        // Anisotropic studio key-light silver-amber bow-tie lobes
        float aniso1 = pow(abs(cos(theta - 0.68)), 6.5);
        float aniso2 = pow(abs(cos(theta + 1.18)), 10.0) * 0.48;

        float rings = 0.80 + 0.20 * sin(r * 54.0 - uTime * 4.5) * sin(r * 21.0);
        float tipRing = smoothstep(0.88, 0.96, r) * (1.0 - smoothstep(0.97, 1.0, r));
        float hubFade = smoothstep(0.13, 0.27, r);
        float outerFade = 1.0 - smoothstep(0.94, 1.0, r);

        // Signature Geoscan translucent amber-orange (#F07A24) + silky silver specular trail
        vec3 amberCore = vec3(0.94, 0.48, 0.14);
        vec3 silverSpec = vec3(0.96, 0.93, 0.88) * (aniso1 * 0.82 + aniso2) * rings;
        vec3 tipCol = mix(vec3(0.98, 0.56, 0.18), vec3(0.32, 0.82, 0.98), uHighlight * 0.55) * tipRing * 1.15;

        vec3 col = amberCore * (0.48 + 0.52 * bladeDensity) * rings + silverSpec * 0.72 + tipCol;

        float alpha = vis * hubFade * outerFade * (
          0.13 +
          0.30 * bladeDensity +
          0.22 * aniso1 * rings +
          0.36 * tipRing
        ) * uOpacityBoost;

        gl_FragColor = vec4(col, clamp(alpha, 0.0, 0.78));
      }
    `,
  });
}

function createPowerHaloShaderMaterial() {
  return new THREE.ShaderMaterial({
    transparent: false,
    uniforms: {
      uColor: { value: new THREE.Color(0x10b981) },
      uIntensity: { value: 1.85 },
      uWaveAmt: { value: 0.0 },
      uTime: { value: 0.0 },
    },
    vertexShader: /* glsl */ `
      varying vec3 vLocalPos;
      void main() {
        vLocalPos = position;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      uniform vec3 uColor;
      uniform float uIntensity;
      uniform float uWaveAmt;
      uniform float uTime;
      varying vec3 vLocalPos;

      void main() {
        float ang = atan(vLocalPos.z, vLocalPos.x);
        // Traveling dual-crest photon wave when hovered ('power_link')
        float wave = 0.5 + 0.5 * cos(ang * 2.0 - uTime * 9.5);
        float chase = pow(wave, 2.4);
        vec3 waveTint = mix(uColor, vec3(0.98, 0.95, 0.85), chase * 0.55 * uWaveAmt);
        float boost = mix(1.0, 0.65 + 1.65 * chase, uWaveAmt);
        gl_FragColor = vec4(waveTint * uIntensity * boost, 1.0);
      }
    `,
  });
}

/* ============================================================================
   MAIN CLASS: PioneerMini2Model
   ============================================================================ */

export class PioneerMini2Model {
  constructor() {
    this.root = new THREE.Group();
    this.root.name = 'PioneerMini2Root';

    this.chassisGroup = new THREE.Group();
    this.chassisGroup.name = 'ChassisSuspended';
    this.root.add(this.chassisGroup);

    this.feetRootGroup = new THREE.Group();
    this.feetRootGroup.name = 'LandingFeetRoot';
    this.root.add(this.feetRootGroup);

    // Sub-assemblies for exploded view & tactile hover micro-reactions
    this.monocoqueGroup = new THREE.Group();
    this.rk3576BoardGroup = new THREE.Group();
    this.topCoverGroup = new THREE.Group();
    this.propGuardsGroup = new THREE.Group();
    this.motorsFrontGroup = new THREE.Group();
    this.motorsRearGroup = new THREE.Group();
    this.gimbalAssemblyGroup = new THREE.Group();
    this.batteryGroup = new THREE.Group();
    this.bellyOpticsGroup = new THREE.Group();

    this.chassisGroup.add(
      this.monocoqueGroup,
      this.rk3576BoardGroup,
      this.topCoverGroup,
      this.propGuardsGroup,
      this.motorsFrontGroup,
      this.motorsRearGroup,
      this.gimbalAssemblyGroup,
      this.batteryGroup,
      this.bellyOpticsGroup
    );

    // Core flight & kinematic state
    this.shellSkin = 'white';
    this.gimbalDeg = 10.0;
    this.targetGimbalDeg = 10.0;
    this._appliedGimbalVisualDeg = NaN;
    this._gimbalSliderActiveUntil = -1;
    this._clockSec = 0;

    this.explodeFactor = 0.0;
    this._explodeTopCoverY = 0.0;
    this.springCompression = 0.12;
    this.rpmNorm = 0.0;
    this.propPhase = 0.0;

    // Physical hover micro-animation states (zero-allocation scalars)
    this._peekLift = 0.0;
    this._powerPressAmt = 0.0;
    this._camFocusAmt = 0.0;
    this._frontCogAmt = 0.0;
    this._rearCogAmt = 0.0;
    this._frontCogImpulse = 0.0;
    this._rearCogImpulse = 0.0;
    this._prevFocusedId = null;

    // LED state
    this.customLedColor = null;
    this.ledCurrentColor = new THREE.Color(0x10b981);
    this.ledTargetColor = new THREE.Color(0x10b981);
    this.flightMode = 'ON_LAND';

    // Hotspot highlight tracking & zero-allocation color scratchpads
    this.hoveredHotspot = null;
    this.activeHotspot = null;
    this.groupMaterials = new Map();
    this.groupEdgeLines = new Map();
    this.groupHighlightState = new Map();
    this.globalDimFactor = 0;
    this._materialsDirty = true;

    this._tmpColorA = new THREE.Color();
    this._tmpColorB = new THREE.Color();
    this._accentEmissive = new THREE.Color(0x2898c8);
    this._activeEmissive = new THREE.Color(0x38bdf8);
    this._tmpQuat = new THREE.Quaternion();

    // Skin-reactive material registries
    this._shellSkinMats = [];
    this._guardSkinMats = [];
    this._damperSkinMats = [];
    this._shellSkinEdges = [];

    // Rotors, dampers & strictly O(1) 8-box raycast targets
    this.rotors = [];
    this.dampers = [];
    this.hotspotAnchors = new Map();
    this.raycastTargets = [];
    this._stationaryShellColliders = [];

    this._initMaterials();
    this._buildMonocoqueAndPorts();
    this._buildRk3576InternalModule();
    this._buildTopCoverAndPowerLink();
    this._buildBatteryModule();
    this._buildPropGuardsAndTrussArms();
    this._buildMotorsAndPropellers();
    this._buildLandingDampers();
    this._buildNoseGimbalOV13B10();
    this._buildBellyOpticsOV9281AndVI5300();
    this._buildExplodeGuideLines();
    this._buildHotspotAnchorsAndColliders();

    this.setShellSkin('white');
    this._applyGimbalRotation(this.gimbalDeg, 0);
    this.setSpringCompression(this.springCompression);
  }

  /* ---------------- PBR Material Factory & Skin System ---------------- */

  _initMaterials() {
    this.carbonRoughnessTex = createCarbonPolymerRoughnessTexture();

    this.topDecalCanvas = document.createElement('canvas');
    this.topDecalCanvas.width = 512;
    this.topDecalCanvas.height = 512;
    drawTopShellSilkscreen(this.topDecalCanvas, 'white');
    this.topDecalTex = new THREE.CanvasTexture(this.topDecalCanvas);
    this.topDecalTex.colorSpace = THREE.SRGBColorSpace;
    this.topDecalTex.anisotropy = 8;

    this.socDieTex = createSocDieTexture();
    this.bellySilkTex = createBellyOpticsSilkscreen();
    this.batteryLabelTex = createBatteryLabelTexture();

    const defSkin = SHELL_SKINS.white;

    this.baseTemplates = {
      shellMain: new THREE.MeshPhysicalMaterial({
        color: defSkin.shellHex,
        roughness: defSkin.shellRoughness,
        metalness: defSkin.shellMetalness,
        clearcoat: defSkin.shellClearcoat,
        clearcoatRoughness: defSkin.shellClearcoatRoughness,
        reflectivity: 0.65,
        envMapIntensity: defSkin.shellEnv,
      }),
      guardMain: new THREE.MeshPhysicalMaterial({
        color: defSkin.guardHex,
        roughness: defSkin.guardRoughness,
        metalness: defSkin.guardMetalness,
        clearcoat: defSkin.guardClearcoat,
        clearcoatRoughness: 0.28,
        envMapIntensity: defSkin.guardEnv,
      }),
      guardDamper: new THREE.MeshStandardMaterial({
        color: defSkin.damperHex,
        roughness: 0.78,
        metalness: 0.08,
        envMapIntensity: 0.9,
      }),
      carbonChassis: new THREE.MeshStandardMaterial({
        color: 0x1c2026,
        roughness: 0.56,
        metalness: 0.15,
        roughnessMap: this.carbonRoughnessTex,
        envMapIntensity: 1.05,
      }),
      titaniumDark: new THREE.MeshStandardMaterial({
        color: 0x323944,
        roughness: 0.28,
        metalness: 0.86,
        envMapIntensity: 1.35,
      }),
      cncChrome: new THREE.MeshStandardMaterial({
        color: 0xc8d0dc,
        roughness: 0.16,
        metalness: 0.95,
        envMapIntensity: 1.65,
      }),
      cncSilver: new THREE.MeshStandardMaterial({
        color: 0xa4b0be,
        roughness: 0.23,
        metalness: 0.90,
        envMapIntensity: 1.40,
      }),
      copperStator: new THREE.MeshStandardMaterial({
        color: 0xd47132,
        roughness: 0.24,
        metalness: 0.92,
        envMapIntensity: 1.50,
      }),
      armLight: new THREE.MeshStandardMaterial({ color: 0xd8d8d4, roughness: 0.42, metalness: 0.15, envMapIntensity: 1.0 }),
      // Светлая нижняя юбка корпуса (низ изделия белый)
      hullLight: new THREE.MeshPhysicalMaterial({ color: 0xeeece7, roughness: 0.42, metalness: 0.02, clearcoat: 0.35, envMapIntensity: 0.95 }),
      motorBellRed: new THREE.MeshStandardMaterial({ color: 0xc4372b, roughness: 0.26, metalness: 0.18, envMapIntensity: 1.05 }),
      legTerracotta: new THREE.MeshStandardMaterial({ color: 0xd0603a, roughness: 0.52, metalness: 0.0, envMapIntensity: 0.9 }),
      cameraBall: new THREE.MeshPhysicalMaterial({ color: 0x141516, roughness: 0.22, metalness: 0.2, clearcoat: 0.7, envMapIntensity: 1.0 }),
      geoscanOrange: new THREE.MeshStandardMaterial({
        color: 0xea631f,
        roughness: 0.30,
        metalness: 0.28,
        envMapIntensity: 1.20,
      }),
      pcbMatte: new THREE.MeshStandardMaterial({
        color: 0x0f1720,
        roughness: 0.44,
        metalness: 0.24,
      }),
      goldPad: new THREE.MeshStandardMaterial({
        color: 0xf2b705,
        roughness: 0.18,
        metalness: 0.96,
        envMapIntensity: 1.5,
      }),
      elastomer: new THREE.MeshStandardMaterial({
        color: 0x12151a,
        roughness: 0.90,
        metalness: 0.04,
      }),
      // Saturated amber-orange polycarbonate propeller (#EF7418)
      propAmberPoly: new THREE.MeshPhysicalMaterial({
        color: 0xef7418,
        roughness: 0.26,
        metalness: 0.0,
        opacity: 0.95,
        clearcoat: 0.6,
        clearcoatRoughness: 0.14,
        transparent: true,
      }),
      opticalLens: new THREE.MeshPhysicalMaterial({
        color: 0x061524,
        roughness: 0.05,
        metalness: 0.10,
        clearcoat: 1.0,
        clearcoatRoughness: 0.03,
        ior: 1.55,
        reflectivity: 0.96,
        envMapIntensity: 1.90,
      }),
      irCoatWindow: new THREE.MeshPhysicalMaterial({
        color: 0x2b0614,
        emissive: 0x24030c,
        emissiveIntensity: 0.22,
        roughness: 0.05,
        metalness: 0.12,
        clearcoat: 1.0,
        clearcoatRoughness: 0.04,
        ior: 1.58,
        reflectivity: 0.96,
        envMapIntensity: 1.80,
      }),
    };

    this.materialsByGroup = {};
    const groups = [
      'chassis',
      'power_link',
      'cam_main',
      'cam_opt',
      'motors_front',
      'motors_rear',
      'rk3576_core',
    ];

    for (const gid of groups) {
      this.groupMaterials.set(gid, []);
      this.groupEdgeLines.set(gid, []);
      this.groupHighlightState.set(gid, 0);
      this.materialsByGroup[gid] = {};
    }

    this.ledMaterial = new THREE.MeshStandardMaterial({
      color: 0x10b981,
      emissive: 0x10b981,
      emissiveIntensity: 2.2,
      roughness: 0.16,
      metalness: 0.05,
    });
    this.powerHaloMat = createPowerHaloShaderMaterial();

    // Dedicated glowing NPU trace material on internal RK3576 board (intensifies during magnetic peek!)
    this.npuGlowTraceMat = new THREE.MeshStandardMaterial({
      color: 0xfbbf24,
      emissive: 0x38bdf8,
      emissiveIntensity: 0.22,
      roughness: 0.20,
      metalness: 0.90,
    });
  }

  _mat(groupId, key) {
    const bucket = this.materialsByGroup[groupId];
    if (bucket[key]) return bucket[key];

    const src = this.baseTemplates[key];
    const cloned = src.clone();
    cloned.userData = {
      templateKey: key,
      baseColor: cloned.color.clone(),
      baseEmissive: cloned.emissive ? cloned.emissive.clone() : new THREE.Color(0x000000),
      baseEmissiveIntensity: cloned.emissiveIntensity || 0,
      baseEnvIntensity: cloned.envMapIntensity !== undefined ? cloned.envMapIntensity : 1.0,
      usesCarbonRoughness: key === 'carbonChassis',
      isLightSurface: key === 'shellMain' || key === 'guardMain',
      groupId,
    };
    bucket[key] = cloned;
    this.groupMaterials.get(groupId).push(cloned);

    if (key === 'shellMain') this._shellSkinMats.push(cloned);
    if (key === 'guardMain') this._guardSkinMats.push(cloned);
    if (key === 'guardDamper') this._damperSkinMats.push(cloned);

    return cloned;
  }

  /**
   * Tags visual mesh for shadows & group association.
   * CRITICAL 120 FPS FIX: Visual high-poly meshes are NEVER added to this.raycastTargets!
   * Only the 8 invisible O(1) BoxGeometry colliders in _buildHotspotAnchorsAndColliders are raycasted.
   */
  _tagMesh(mesh, groupId, castShadow = true, receiveShadow = true) {
    mesh.castShadow = castShadow;
    mesh.receiveShadow = receiveShadow;
    mesh.userData.hotspotGroup = groupId;
    return mesh;
  }

  _addCadEdges(parentMesh, groupId, thresholdAngle = 34, baseOpacity = 0.14, skinReactive = false) {
    const edgesGeo = new THREE.EdgesGeometry(parentMesh.geometry, thresholdAngle);
    const lineMat = new THREE.LineBasicMaterial({
      color: 0x8ea4be,
      transparent: true,
      opacity: baseOpacity,
      depthWrite: false,
    });
    lineMat.userData = { baseOpacity, baseColor: new THREE.Color(0x8ea4be) };
    const lines = new THREE.LineSegments(edgesGeo, lineMat);
    parentMesh.add(lines);
    if (this.groupEdgeLines.has(groupId)) {
      this.groupEdgeLines.get(groupId).push(lines);
    }
    if (skinReactive) {
      this._shellSkinEdges.push(lineMat);
    }
    return lines;
  }

  /**
   * Switches removable teardrop shell & unified prop-guard colorway in 1 click:
   * 'white' (default pearlescent white ABS/PC) | 'orange' (#EA631F) | 'carbon' (#20252D)
   */
  setShellSkin(skin = 'white') {
    const key = SHELL_SKINS[skin] ? skin : 'white';
    this.shellSkin = key;
    const pal = SHELL_SKINS[key];

    for (const m of this._shellSkinMats) {
      m.color.setHex(pal.shellHex);
      m.userData.baseColor.setHex(pal.shellHex);
      m.userData.baseEnvIntensity = pal.shellEnv;
      m.userData.isLightSurface = pal.shellIsLight;
      m.roughness = pal.shellRoughness;
      m.metalness = pal.shellMetalness;
      m.clearcoat = pal.shellClearcoat;
      m.clearcoatRoughness = pal.shellClearcoatRoughness;
      m.envMapIntensity = pal.shellEnv;
      const nextMap = pal.shellUsesCarbon ? this.carbonRoughnessTex : null;
      if (m.roughnessMap !== nextMap) {
        m.roughnessMap = nextMap;
        m.needsUpdate = true;
      }
    }

    for (const m of this._guardSkinMats) {
      m.color.setHex(pal.guardHex);
      m.userData.baseColor.setHex(pal.guardHex);
      m.userData.baseEnvIntensity = pal.guardEnv;
      m.userData.isLightSurface = pal.guardIsLight;
      m.roughness = pal.guardRoughness;
      m.metalness = pal.guardMetalness;
      m.clearcoat = pal.guardClearcoat;
      m.envMapIntensity = pal.guardEnv;
      const nextMap = pal.guardUsesCarbon ? this.carbonRoughnessTex : null;
      if (m.roughnessMap !== nextMap) {
        m.roughnessMap = nextMap;
        m.needsUpdate = true;
      }
    }

    for (const m of this._damperSkinMats) {
      m.color.setHex(pal.damperHex);
      m.userData.baseColor.setHex(pal.damperHex);
    }

    for (const lm of this._shellSkinEdges) {
      lm.color.setHex(pal.edgeHex);
      lm.userData.baseColor.setHex(pal.edgeHex);
      lm.userData.baseOpacity = pal.edgeOpacity;
      lm.opacity = pal.edgeOpacity;
    }

    if (this.topDecalCanvas && this.topDecalTex) {
      drawTopShellSilkscreen(this.topDecalCanvas, key);
      this.topDecalTex.needsUpdate = true;
    }

    this._materialsDirty = true;
    this._refreshHighlightMaterials(0.016, true);
  }

  /* ---------------- 1. Dark Lower Carbon Chassis, USB-C & microSD ---------------- */

  _buildMonocoqueAndPorts() {
    const g = this.monocoqueGroup;

    // Light structural monocoque tub (низ изделия светлый)
    const tubGeo = createLowerChassisTubGeo();
    const tub = this._tagMesh(
      new THREE.Mesh(tubGeo, this._mat('chassis', 'hullLight')),
      'chassis'
    );
    // Низ корпуса убран вглубь оболочки: раньше он торчал белым «ящиком»
    tub.scale.set(0.84, 0.40, 0.86);
    tub.position.set(0, 0.042, 0.003);
    g.add(tub);
    this._addCadEdges(tub, 'chassis', 36, 0.14);

    // Dark waterline gasket trim between lower carbon tub and removable upper shell
    for (const side of [-1, 1]) {
      const flankChannel = this._tagMesh(
        new THREE.Mesh(
          createChamferBoxGeo(0.006, 0.012, 0.096, 0.0025, 0.001),
          this._mat('chassis', 'titaniumDark')
        ),
        'chassis'
      );
      flankChannel.position.set(side * 0.0485, 0.056, 0.004);
      g.add(flankChannel);

      // Lower avionics cooling micro-louvers
      for (let k = 0; k < 4; k++) {
        const fin = this._tagMesh(
          new THREE.Mesh(
            new THREE.BoxGeometry(0.0028, 0.0075, 0.0022),
            this._mat('chassis', 'cncSilver')
          ),
          'chassis',
          false
        );
        fin.position.set(side * 0.0512, 0.056, 0.032 - k * 0.0085);
        fin.rotation.x = 0.35;
        g.add(fin);
      }
    }

    // Starboard (-X) Side USB Type-C Port
    const usbGroup = new THREE.Group();
    usbGroup.position.set(-0.0505, 0.056, -0.018);
    g.add(usbGroup);

    const usbShell = this._tagMesh(
      new THREE.Mesh(
        createChamferBoxGeo(0.0038, 0.0072, 0.0156, 0.0032, 0.0007),
        this._mat('chassis', 'cncChrome')
      ),
      'chassis',
      false
    );
    usbGroup.add(usbShell);

    const usbCavity = new THREE.Mesh(
      createChamferBoxGeo(0.0042, 0.0046, 0.0126, 0.002, 0.0004),
      this._mat('chassis', 'elastomer')
    );
    usbCavity.position.x = -0.0004;
    usbGroup.add(usbCavity);

    const usbTongue = new THREE.Mesh(
      new THREE.BoxGeometry(0.0034, 0.0013, 0.0096),
      this._mat('chassis', 'goldPad')
    );
    usbTongue.position.x = -0.0005;
    usbGroup.add(usbTongue);

    // Port (+X) Side microSD Spring Slot + Inserted Card Edge
    const sdGroup = new THREE.Group();
    sdGroup.position.set(0.0505, 0.056, -0.018);
    g.add(sdGroup);

    const sdBezel = this._tagMesh(
      new THREE.Mesh(
        createChamferBoxGeo(0.0034, 0.0054, 0.020, 0.0016, 0.0005),
        this._mat('chassis', 'titaniumDark')
      ),
      'chassis',
      false
    );
    sdGroup.add(sdBezel);

    const sdSlot = new THREE.Mesh(
      new THREE.BoxGeometry(0.0038, 0.0018, 0.016),
      this._mat('chassis', 'elastomer')
    );
    sdSlot.position.x = 0.0003;
    sdGroup.add(sdSlot);

    const sdCardEdge = this._tagMesh(
      new THREE.Mesh(
        new THREE.BoxGeometry(0.0022, 0.0013, 0.0138),
        this._mat('chassis', 'geoscanOrange')
      ),
      'chassis',
      false
    );
    sdCardEdge.position.x = 0.0012;
    sdGroup.add(sdCardEdge);

    // Nose lower bulkhead framing the gimbal bay
    const noseBulkhead = this._tagMesh(
      new THREE.Mesh(
        createChamferBoxGeo(0.048, 0.018, 0.016, 0.005, 0.0018),
        this._mat('chassis', 'titaniumDark')
      ),
      'chassis'
    );
    noseBulkhead.position.set(0, 0.052, 0.089);
    g.add(noseBulkhead);

    // 4 Neodymium magnetic alignment pins on upper rim of chassis (revealed during lid magnetic peek!)
    for (const [sx, sz] of [[-1, 1], [1, 1], [-1, -1], [1, -1]]) {
      const magPin = this._tagMesh(
        new THREE.Mesh(
          new THREE.CylinderGeometry(0.0022, 0.0026, 0.005, 12),
          this._mat('chassis', 'cncChrome')
        ),
        'chassis',
        false
      );
      magPin.position.set(sx * 0.033, 0.0725, 0.008 + sz * 0.044);
      g.add(magPin);
    }
  }

  /* ---------------- 1b. Internal RK3576 NPU Board with Gold Traces ---------------- */

  _buildRk3576InternalModule() {
    const g = this.rk3576BoardGroup;
    g.position.set(0, 0.0745, 0.008);

    // 6-layer matte dark PCB
    const pcb = this._tagMesh(
      new THREE.Mesh(
        createChamferBoxGeo(0.068, 0.0030, 0.106, 0.005, 0.0006),
        this._mat('rk3576_core', 'pcbMatte')
      ),
      'rk3576_core'
    );
    g.add(pcb);

    // 4 Corner brass standoffs / gold ground pads
    for (const [sx, sz] of [[-1, -1], [1, -1], [-1, 1], [1, 1]]) {
      const pad = this._tagMesh(
        new THREE.Mesh(
          new THREE.CylinderGeometry(0.0034, 0.0034, 0.0036, 12),
          this._mat('rk3576_core', 'goldPad')
        ),
        'rk3576_core',
        false
      );
      pad.position.set(sx * 0.027, 0.0005, sz * 0.044);
      g.add(pad);
    }

    // Rockchip RK3576 SoC BGA Package with laser-etched die
    const socMat = this._mat('rk3576_core', 'titaniumDark').clone();
    socMat.map = this.socDieTex;
    socMat.userData = {
      baseColor: new THREE.Color(0xffffff),
      baseEmissive: new THREE.Color(0x062032),
      baseEmissiveIntensity: 0.18,
      baseEnvIntensity: 1.25,
    };
    this.groupMaterials.get('rk3576_core').push(socMat);

    const soc = this._tagMesh(
      new THREE.Mesh(new THREE.BoxGeometry(0.024, 0.0032, 0.024), socMat),
      'rk3576_core',
      false
    );
    soc.position.set(0, 0.0031, 0.004);
    g.add(soc);

    // Luminous NPU substrate ring around RK3576 die + golden high-speed differential PCB traces!
    const dieHalo = new THREE.Mesh(
      new THREE.BoxGeometry(0.0268, 0.0012, 0.0268),
      this.npuGlowTraceMat
    );
    dieHalo.position.set(0, 0.0019, 0.004);
    g.add(dieHalo);

    // 10 Gold PCB bus traces radiating from RK3576 SoC to RAM, eMMC & dual MIPI-CSI ports
    const traceSpecs = [
      [-0.015, 0.015, 0.014, 0.0012, -0.6],
      [-0.015, 0.019, 0.014, 0.0012, -0.6],
      [0.015, 0.015, 0.014, 0.0012, 0.6],
      [0.015, 0.019, 0.014, 0.0012, 0.6],
      [-0.006, 0.027, 0.0014, 0.022, 0],
      [-0.002, 0.027, 0.0014, 0.022, 0],
      [0.002, 0.027, 0.0014, 0.022, 0],
      [0.006, 0.027, 0.0014, 0.022, 0],
      [-0.018, -0.014, 0.016, 0.0014, 0.35],
      [0.018, -0.014, 0.016, 0.0014, -0.35],
    ];
    for (const [tx, tz, tw, td, rotY] of traceSpecs) {
      const tr = new THREE.Mesh(
        new THREE.BoxGeometry(tw, 0.0007, td),
        this.npuGlowTraceMat
      );
      tr.position.set(tx, 0.0018, tz);
      tr.rotation.y = rotY;
      g.add(tr);
    }

    // LPDDR4X & eMMC memory chips
    for (const [mx, mz, mw, md] of [[-0.019, 0.024, 0.014, 0.010], [0.019, 0.024, 0.013, 0.012]]) {
      const chip = this._tagMesh(
        new THREE.Mesh(
          new THREE.BoxGeometry(mw, 0.0024, md),
          this._mat('rk3576_core', 'titaniumDark')
        ),
        'rk3576_core',
        false
      );
      chip.position.set(mx, 0.0026, mz);
      g.add(chip);
    }

    // Copper heatpipe conducting heat aft toward shell cooling louvers
    const heatpipe = this._tagMesh(
      new THREE.Mesh(
        createChamferBoxGeo(0.011, 0.0020, 0.056, 0.0025, 0.0005),
        this._mat('rk3576_core', 'copperStator')
      ),
      'rk3576_core',
      false
    );
    heatpipe.position.set(0, 0.0052, -0.012);
    g.add(heatpipe);

    // Dual MIPI-CSI camera connectors
    for (const sx of [-0.015, 0.015]) {
      const csi = this._tagMesh(
        new THREE.Mesh(
          new THREE.BoxGeometry(0.011, 0.0025, 0.004),
          this._mat('rk3576_core', 'cncSilver')
        ),
        'rk3576_core',
        false
      );
      csi.position.set(sx, 0.0027, 0.042);
      g.add(csi);
    }
  }

  /* ---------------- 1c. Sculpted Pearlescent Teardrop Top Shell & Power/RGB ---------------- */

  _buildTopCoverAndPowerLink() {
    const g = this.topCoverGroup;

    // 1. Sculpted Teardrop Molded ABS/PC Canopy Shell (bodyL ~ 0.168, bodyW ~ 0.106)
    const canopyGeo = createSculptedTeardropShellGeo();
    const canopyMesh = this._tagMesh(
      new THREE.Mesh(canopyGeo, this._mat('rk3576_core', 'shellMain')),
      'rk3576_core'
    );
    g.add(canopyMesh);
    this._addCadEdges(canopyMesh, 'rk3576_core', 34, 0.11, true);

    // 2. Molded longitudinal seam accent lines along the left/right shoulder creases
    for (const side of [-1, 1]) {
      const seamPts = [];
      for (let i = 0; i <= 20; i++) {
        const s = lerp(0.12, 0.88, i / 20);
        const p = evalPioneerShellPoint(s, side * 0.575);
        seamPts.push(new THREE.Vector3(p.x, p.y + 0.00025, p.z));
      }
      const seamCurve = new THREE.CatmullRomCurve3(seamPts);
      const seamGeo = new THREE.TubeGeometry(seamCurve, 24, 0.00048, 6, false);
      const seamMesh = this._tagMesh(
        new THREE.Mesh(seamGeo, this._mat('rk3576_core', 'titaniumDark')),
        'rk3576_core',
        false,
        false
      );
      g.add(seamMesh);
    }

    // 3. Neat side cheek RK3576 cooling louver grilles (port & starboard upper flanks)
    for (const side of [-1, 1]) {
      const ventPocketPos = evalPioneerShellPoint(0.47, side * 0.78);
      const ventGroup = new THREE.Group();
      ventGroup.position.set(ventPocketPos.x * 0.99, ventPocketPos.y - 0.0005, ventPocketPos.z);
      ventGroup.rotation.z = -side * 0.62;
      ventGroup.rotation.y = side * 0.06;
      g.add(ventGroup);

      const ventBacking = this._tagMesh(
        new THREE.Mesh(
          createChamferBoxGeo(0.0085, 0.0022, 0.036, 0.0025, 0.0004),
          this._mat('rk3576_core', 'elastomer')
        ),
        'rk3576_core',
        false
      );
      ventGroup.add(ventBacking);

      for (let k = 0; k < 5; k++) {
        const slat = this._tagMesh(
          new THREE.Mesh(
            new THREE.BoxGeometry(0.0068, 0.0018, 0.0024),
            this._mat('rk3576_core', 'titaniumDark')
          ),
          'rk3576_core',
          false
        );
        slat.position.set(0, 0.0010, 0.0128 - k * 0.0064);
        slat.rotation.x = -0.36;
        ventGroup.add(slat);
      }
    }

    // 4. Four molded perimeter screw bosses + recessed stainless M1.6 cap screws
    for (const [sVal, uVal] of [[0.22, 0.88], [0.22, -0.88], [0.76, 0.88], [0.76, -0.88]]) {
      const bp = evalPioneerShellPoint(sVal, uVal);
      const bossCollar = this._tagMesh(
        new THREE.Mesh(
          new THREE.CylinderGeometry(0.0032, 0.0036, 0.0022, 14),
          this._mat('rk3576_core', 'titaniumDark')
        ),
        'rk3576_core',
        false
      );
      bossCollar.position.set(bp.x * 0.98, bp.y + 0.0002, bp.z);
      bossCollar.rotation.z = -Math.sign(uVal) * 0.45;
      g.add(bossCollar);

      const screwHead = this._tagMesh(
        new THREE.Mesh(
          new THREE.CylinderGeometry(0.0018, 0.0018, 0.0026, 6),
          this._mat('rk3576_core', 'cncChrome')
        ),
        'rk3576_core',
        false
      );
      screwHead.position.copy(bossCollar.position);
      screwHead.position.y += 0.0003;
      screwHead.rotation.z = bossCollar.rotation.z;
      g.add(screwHead);
    }

    // 5. Surface-conforming high-DPI silkscreen: GEOSCAN // PIONEER MINI 2
    const decalGeo = createConformingShellDecalGeo();
    const decalMat = new THREE.MeshBasicMaterial({
      map: this.topDecalTex,
      transparent: true,
      opacity: 0.96,
      depthWrite: false,
      polygonOffset: true,
      polygonOffsetFactor: -1,
    });
    const decalMesh = new THREE.Mesh(decalGeo, decalMat);
    g.add(decalMesh);

    // 6. Nose hood brow trim framing the OV13B10 gimbal cutout
    const browTrim = this._tagMesh(
      new THREE.Mesh(
        createChamferBoxGeo(0.044, 0.0032, 0.008, 0.002, 0.0006),
        this._mat('rk3576_core', 'titaniumDark')
      ),
      'rk3576_core',
      false
    );
    browTrim.position.set(0, 0.0885, 0.081);
    browTrim.rotation.x = 0.22;
    g.add(browTrim);

    /* ---- Recessed Tactical Power Button & 360° Glowing RGB Ring ('power_link') ---- */
    const pwrSurface = evalPioneerShellPoint(((-0.044) - (-0.080)) / 0.168, 0);
    this.powerModuleGroup = new THREE.Group();
    this.powerModuleGroup.position.set(0, pwrSurface.y + 0.0006, -0.044);
    this.powerModuleGroup.rotation.x = -0.16; // Follows aft teardrop spine slope!
    g.add(this.powerModuleGroup);

    // Outer recessed CNC bezel collar sitting flush inside molded shell dish
    const outerCollar = this._tagMesh(
      new THREE.Mesh(
        new THREE.CylinderGeometry(0.0132, 0.0142, 0.0026, 32),
        this._mat('power_link', 'titaniumDark')
      ),
      'power_link'
    );
    this.powerModuleGroup.add(outerCollar);

    // 360° Glowing RGB optical diffuser halo ring (with GPU traveling wave on hover!)
    const rgbHalo = this._tagMesh(
      new THREE.Mesh(
        new THREE.TorusGeometry(0.0098, 0.00145, 14, 36),
        this.powerHaloMat
      ),
      'power_link',
      false
    );
    rgbHalo.rotation.x = Math.PI / 2;
    rgbHalo.position.y = 0.0014;
    this.powerModuleGroup.add(rgbHalo);

    // Twin flanking status LED light-pipes
    for (const side of [-1, 1]) {
      const sidePipe = this._tagMesh(
        new THREE.Mesh(
          createChamferBoxGeo(0.0024, 0.0020, 0.013, 0.001, 0.0004),
          this.powerHaloMat
        ),
        'power_link',
        false
      );
      sidePipe.position.set(side * 0.0162, 0.0012, 0);
      this.powerModuleGroup.add(sidePipe);
    }

    // Moving tactile button cap assembly (depresses physically on 'power_link' hover!)
    this.powerButtonCap = new THREE.Group();
    this.powerButtonCap.position.y = 0.0015;
    this.powerModuleGroup.add(this.powerButtonCap);

    const btnCapMesh = this._tagMesh(
      new THREE.Mesh(
        new THREE.CylinderGeometry(0.0074, 0.0078, 0.0026, 28),
        this._mat('power_link', 'titaniumDark')
      ),
      'power_link',
      false
    );
    this.powerButtonCap.add(btnCapMesh);

    const btnChromeRim = this._tagMesh(
      new THREE.Mesh(
        new THREE.TorusGeometry(0.0073, 0.00055, 8, 28),
        this._mat('power_link', 'cncChrome')
      ),
      'power_link',
      false
    );
    btnChromeRim.rotation.x = Math.PI / 2;
    btnChromeRim.position.y = 0.0012;
    this.powerButtonCap.add(btnChromeRim);

    const pwrIconPip = this._tagMesh(
      new THREE.Mesh(
        new THREE.CylinderGeometry(0.0020, 0.0020, 0.0029, 16),
        this.ledMaterial
      ),
      'power_link',
      false
    );
    this.powerButtonCap.add(pwrIconPip);

    // Local physical PointLight casting subtle RGB glow onto pearlescent shell
    this.ledPointLight = new THREE.PointLight(0x10b981, 0.42, 0.34, 2.0);
    this.ledPointLight.position.set(0, 0.015, 0);
    this.powerModuleGroup.add(this.ledPointLight);
  }

  /* ---------------- 1d. Removable Rear 2S Li-Ion Battery Cassette & Latch ---------------- */

  _buildBatteryModule() {
    const g = this.batteryGroup;
    g.position.set(0, 0.053, -0.078);

    // 2S Li-Ion cartridge body fitting snugly into rear lower carbon chassis
    const pack = this._tagMesh(
      new THREE.Mesh(
        createChamferBoxGeo(0.052, 0.027, 0.054, 0.006, 0.002),
        this._mat('chassis', 'carbonChassis')
      ),
      'chassis'
    );
    g.add(pack);
    this._addCadEdges(pack, 'chassis', 34, 0.15);

    // Side technical 2S Li-Ion label decal
    for (const side of [-1, 1]) {
      const lbl = new THREE.Mesh(
        new THREE.PlaneGeometry(0.040, 0.018),
        new THREE.MeshBasicMaterial({
          map: this.batteryLabelTex,
          transparent: false,
        })
      );
      lbl.position.set(side * 0.0262, 0.0, 0.001);
      lbl.rotation.y = side * Math.PI * 0.5;
      g.add(lbl);
    }

    // Geoscan Orange tactile squeeze release latch on rear face
    const latch = this._tagMesh(
      new THREE.Mesh(
        createChamferBoxGeo(0.026, 0.0125, 0.009, 0.003, 0.001),
        this._mat('chassis', 'geoscanOrange')
      ),
      'chassis'
    );
    latch.position.set(0, 0.001, -0.0268);
    g.add(latch);

    for (let i = -1; i <= 1; i++) {
      const grip = this._tagMesh(
        new THREE.Mesh(
          new THREE.BoxGeometry(0.016, 0.0014, 0.0015),
          this._mat('chassis', 'titaniumDark')
        ),
        'chassis',
        false
      );
      grip.position.set(0, 0.001 + i * 0.0030, -0.0315);
      g.add(grip);
    }

    // 4-dot smart battery charge indicator bar on rear endcap
    for (let d = 0; d < 4; d++) {
      const dot = new THREE.Mesh(
        new THREE.CircleGeometry(0.0011, 10),
        d < 3 ? this.ledMaterial : this._mat('chassis', 'elastomer')
      );
      dot.position.set(-0.006 + d * 0.004, -0.0085, -0.0272);
      dot.rotation.y = Math.PI;
      g.add(dot);
    }

    // Gold XT/blade power pins on front face (revealed when battery slides out in Exploded View!)
    const connectorBlock = this._tagMesh(
      new THREE.Mesh(
        new THREE.BoxGeometry(0.020, 0.009, 0.0055),
        this._mat('chassis', 'elastomer')
      ),
      'chassis',
      false
    );
    connectorBlock.position.set(0, -0.002, 0.028);
    g.add(connectorBlock);

    for (let p = -1.5; p <= 1.5; p += 1.0) {
      const pin = new THREE.Mesh(
        new THREE.BoxGeometry(0.0020, 0.0050, 0.0042),
        this._mat('chassis', 'goldPad')
      );
      pin.position.set(p * 0.0040, -0.002, 0.0305);
      g.add(pin);
    }
  }

  /* ---------------- 2. Open Truss Arms & Unified Cloverleaf Prop-Guard Cage ---------------- */

  _buildPropGuardsAndTrussArms() {
    this.rotorCoords = [
      { name: 'FL', x: 0.100, z: 0.105, spinDir: -1, groupId: 'motors_front' },
      { name: 'FR', x: -0.100, z: 0.105, spinDir: 1, groupId: 'motors_front' },
      { name: 'RL', x: 0.100, z: -0.105, spinDir: 1, groupId: 'motors_rear' },
      { name: 'RR', x: -0.100, z: -0.105, spinDir: -1, groupId: 'motors_rear' },
    ];

    /* ---- A. 4 Open Warren-Truss Diagonal Arms with Through-Cut Triangular Windows ---- */
    for (const rc of this.rotorCoords) {
      const gId = rc.groupId;
      const rootX = Math.sign(rc.x) * 0.034;
      const rootZ = Math.sign(rc.z) * 0.041;
      const cupRadius = 0.0165;
      const dx = rc.x - rootX;
      const dz = rc.z - rootZ;
      const fullDist = Math.hypot(dx, dz);
      const armLen = fullDist - cupRadius * 0.72;
      const armYaw = Math.atan2(dx, dz);

      const armGroup = new THREE.Group();
      armGroup.position.set(rootX, 0.0565, rootZ);
      armGroup.rotation.y = armYaw;
      this.monocoqueGroup.add(armGroup);

      // Vertical truss web with 3 through-cut rounded triangular lightening windows!
      const webGeo = createFlatTrussArmGeo(armLen, 0.0305, 0.0212, 0.0086);
      const webMesh = this._tagMesh(
        new THREE.Mesh(webGeo, this._mat(gId, 'armLight')),
        gId
      );
      armGroup.add(webMesh);
      this._addCadEdges(webMesh, gId, 38, 0.15);

      // Upper & Lower structural T-chord stiffening ribs framing the triangular windows
      const topRib = this._tagMesh(
        new THREE.Mesh(
          createChamferBoxGeo(0.0124, 0.0026, armLen + 0.004, 0.002, 0.0006),
          this._mat(gId, 'carbonChassis')
        ),
        gId
      );
      topRib.position.set(0, 0.0069, armLen * 0.5);
      topRib.rotation.x = 0.028; // matches gentle taper from hRoot to hTip
      // плоский луч: продольных рёбер нет

      const botRib = this._tagMesh(
        new THREE.Mesh(
          createChamferBoxGeo(0.0116, 0.0024, armLen + 0.004, 0.002, 0.0006),
          this._mat(gId, 'titaniumDark')
        ),
        gId
      );
      botRib.position.set(0, -0.0068, armLen * 0.5);
      botRib.rotation.x = -0.028;
      // плоский луч: продольных рёбер нет

      // Molded cylindrical motor cup cradle at tip of truss arm
      const motorCup = this._tagMesh(
        new THREE.Mesh(
          new THREE.CylinderGeometry(0.0182, 0.0162, 0.0125, 28),
          this._mat(gId, 'carbonChassis')
        ),
        gId
      );
      motorCup.position.set(rc.x, 0.0545, rc.z);
      this.monocoqueGroup.add(motorCup);
    }

    /* ---- B. Unified Closed Cloverleaf Two-Tier Perimeter Prop-Guard Cage ---- */
    const guardY = 0.0765;
    const tierHalfGap = 0.0068;
    const { curve, Rg } = generateCloverleafPerimeterPoints(0.100, 0.105, 0.075);

    const railProfileUpper = makeChamferProfile2D(0.0019, 0.0016, 0.0005);
    const railProfileLower = makeChamferProfile2D(0.0021, 0.0017, 0.0005);

    // Split continuous closed loop cleanly at the left/right side waists (u = 0.25 & u = 0.75, where Z = 0):
    // Front half: u in [-0.25 .. +0.25] -> 'motors_front'
    // Rear half:  u in [+0.25 .. +0.75] -> 'motors_rear'
    const halves = [
      { u0: -0.25, u1: 0.25, groupId: 'motors_front' },
      { u0: 0.25, u1: 0.75, groupId: 'motors_rear' },
    ];

    for (const h of halves) {
      const upperGeo = createSweptPerimeterRailGeo(curve, h.u0, h.u1, 96, railProfileUpper, guardY + tierHalfGap);
      const upperMesh = this._tagMesh(
        new THREE.Mesh(upperGeo, this._mat(h.groupId, 'guardMain')),
        h.groupId
      );
      this.propGuardsGroup.add(upperMesh);

      const lowerGeo = createSweptPerimeterRailGeo(curve, h.u0, h.u1, 96, railProfileLower, guardY - tierHalfGap);
      const lowerMesh = this._tagMesh(
        new THREE.Mesh(lowerGeo, this._mat(h.groupId, 'guardMain')),
        h.groupId
      );
      this.propGuardsGroup.add(lowerMesh);
    }

    // 28 Vertical aerodynamic stiffening ribs uniting upper & lower belts around the cloverleaf
    const numRibs = 28;
    const sharedRibGeo = createChamferBoxGeo(0.0028, tierHalfGap * 2.0 + 0.0022, 0.0038, 0.0008, 0.0004);
    const tmpPt = new THREE.Vector3();
    const tmpTan = new THREE.Vector3();
    for (let i = 0; i < numRibs; i++) {
      // Skip exact center of front nose arch (i === 0) to keep front brow ultra-clean
      if (i === 0) continue;
      const u = i / numRibs;
      curve.getPointAt(u, tmpPt);
      curve.getTangentAt(u, tmpTan);
      const gId = tmpPt.z >= 0 ? 'motors_front' : 'motors_rear';

      const rib = this._tagMesh(
        new THREE.Mesh(sharedRibGeo, this._mat(gId, 'guardMain')),
        gId,
        false
      );
      rib.position.set(tmpPt.x, guardY + tmpPt.y, tmpPt.z);
      rib.rotation.y = Math.atan2(tmpTan.x, tmpTan.z);
      this.propGuardsGroup.add(rib);
    }

    // 4 Molded Dark Graphite Elastomer Corner Impact Dampers on outer 45° diagonals
    const damperProfile = makeChamferProfile2D(0.0031, tierHalfGap + 0.0026, 0.0010);
    const cornerSpans = [
      { uCenter: 0.125, groupId: 'motors_front' }, // FL outer 45°
      { uCenter: 0.375, groupId: 'motors_rear' },  // RL outer 135°
      { uCenter: 0.625, groupId: 'motors_rear' },  // RR outer 225°
      { uCenter: 0.875, groupId: 'motors_front' }, // FR outer 315°
    ];
    for (const c of cornerSpans) {
      const cuffGeo = createSweptPerimeterRailGeo(
        curve,
        c.uCenter - 0.036,
        c.uCenter + 0.036,
        20,
        damperProfile,
        guardY
      );
      const cuffMesh = this._tagMesh(
        new THREE.Mesh(cuffGeo, this._mat(c.groupId, 'guardDamper')),
        c.groupId
      );
      this.propGuardsGroup.add(cuffMesh);
    }

    // Side waist graphite coupling sleeves (Z = 0, X = ±0.141) + lateral struts to lower chassis
    for (const side of [-1, 1]) {
      const uWaist = side > 0 ? 0.25 : 0.75;
      const waistSleeveGeo = createSweptPerimeterRailGeo(
        curve,
        uWaist - 0.018,
        uWaist + 0.018,
        10,
        makeChamferProfile2D(0.0028, tierHalfGap + 0.0020, 0.0008),
        guardY
      );
      const waistSleeve = this._tagMesh(
        new THREE.Mesh(waistSleeveGeo, this._mat('chassis', 'guardDamper')),
        'chassis'
      );
      this.propGuardsGroup.add(waistSleeve);

      // Lateral Y-brace tying concave side waist directly into central fuselage flank
      curve.getPointAt(uWaist, tmpPt);
      const inX = side * 0.049;
      const spanX = tmpPt.x - inX;
      const tieLen = Math.hypot(spanX, 0.012);
      const waistStrut = this._tagMesh(
        new THREE.Mesh(
          createChamferBoxGeo(Math.abs(spanX), 0.0034, 0.0075, 0.0015, 0.0005),
          this._mat('chassis', 'guardMain')
        ),
        'chassis'
      );
      waistStrut.position.set((inX + tmpPt.x) * 0.5, guardY - 0.0055, 0);
      waistStrut.rotation.z = side * Math.asin(0.011 / Math.max(0.02, tieLen));
      this.propGuardsGroup.add(waistStrut);
    }

    // Complete 360° lower sub-ring & 5 radial spokes under each rotor tying guard to motor cup!
    const innerSubR = Rg - 0.0038;
    const sharedSubRingGeo = new THREE.TorusGeometry(innerSubR, 0.0014, 10, 48);
    const rIn = 0.016;
    const rOut = Rg - 0.001;
    const sharedSpokeGeo = new THREE.BoxGeometry(0.0026, 0.0032, rOut - rIn);
    const rMid = (rIn + rOut) * 0.5;

    for (const rc of this.rotorCoords) {
      const gId = rc.groupId;

      const subRing = this._tagMesh(
        new THREE.Mesh(sharedSubRingGeo, this._mat(gId, 'guardMain')),
        gId,
        false
      );
      subRing.rotation.x = Math.PI / 2;
      subRing.position.set(rc.x, guardY - tierHalfGap, rc.z);
      this.propGuardsGroup.add(subRing);

      // 5 radial aerodynamic spokes from motor cup collar out to perimeter lower belt
      const baseAngle = Math.atan2(rc.x, rc.z);
      for (let s = 0; s < 5; s++) {
        const sPhi = baseAngle + (s - 2) * 0.72;

        const spoke = this._tagMesh(
          new THREE.Mesh(sharedSpokeGeo, this._mat(gId, 'guardMain')),
          gId,
          false
        );
        spoke.position.set(
          rc.x + Math.sin(sPhi) * rMid,
          0.0635,
          rc.z + Math.cos(sPhi) * rMid
        );
        spoke.rotation.y = sPhi;
        spoke.rotation.x = -0.20; // slopes gracefully up from motor cup (0.058) to lower guard belt (0.0697)!
        this.propGuardsGroup.add(spoke);
      }
    }

    // Real Pioneer Mini 2 has no tubular prop cage - drop the whole guard cage.
    this.propGuardsGroup.clear();
  }

  /* ---------------- 3. Chrome Brushless Motors & Translucent Amber Blades ---------------- */

  _buildMotorsAndPropellers() {
    const bladeGeoCW = createCrescentPropellerGeo(0.0635, 1);
    const bladeGeoCCW = createCrescentPropellerGeo(0.0635, -1);

    // Turned CNC chrome-titanium motor bell outer skirt
    const bellSkirtPts = [
      new THREE.Vector2(0.0138, 0.0075),
      new THREE.Vector2(0.0146, 0.0085),
      new THREE.Vector2(0.0146, 0.0160),
      new THREE.Vector2(0.0130, 0.0180),
      new THREE.Vector2(0.0118, 0.0180),
      new THREE.Vector2(0.0134, 0.0156),
      new THREE.Vector2(0.0134, 0.0075),
    ];
    const bellSkirtGeo = new THREE.LatheGeometry(bellSkirtPts, 32);
    const sharedMountBaseGeo = new THREE.CylinderGeometry(0.0156, 0.0168, 0.0048, 24);
    const sharedStatorCoreGeo = new THREE.CylinderGeometry(0.0086, 0.0086, 0.0115, 18);
    const sharedCopperCoilGeo = new THREE.CylinderGeometry(0.0022, 0.0022, 0.0095, 10);
    const sharedCapCenterGeo = new THREE.CylinderGeometry(0.0054, 0.0058, 0.0022, 20);
    const sharedCapRimGeo = new THREE.TorusGeometry(0.0124, 0.0011, 10, 28);
    const sharedCapSpokeGeo = new THREE.BoxGeometry(0.0022, 0.0018, 0.0082);
    const sharedPropHubGeo = new THREE.CylinderGeometry(0.0070, 0.0076, 0.0062, 22);
    const sharedSpinnerCollarGeo = new THREE.CylinderGeometry(0.0048, 0.0056, 0.0022, 18);
    const sharedSpinnerConeGeo = new THREE.CylinderGeometry(0.0012, 0.0046, 0.0058, 18);
    const sharedBlurDiscGeo = new THREE.PlaneGeometry(0.132, 0.132);

    for (const rc of this.rotorCoords) {
      const parentGroup = rc.z > 0 ? this.motorsFrontGroup : this.motorsRearGroup;
      const gId = rc.groupId;

      const motorAssembly = new THREE.Group();
      motorAssembly.position.set(rc.x, 0.056, rc.z);
      parentGroup.add(motorAssembly);

      // Anodized dark motor stator base
      const mountBase = this._tagMesh(
        new THREE.Mesh(sharedMountBaseGeo, this._mat(gId, 'titaniumDark')),
        gId,
        false
      );
      mountBase.position.y = 0.0024;
      motorAssembly.add(mountBase);

      // Internal silicon-steel core + 12 gleaming copper stator coils visible through top & side vents!
      const statorCore = this._tagMesh(
        new THREE.Mesh(sharedStatorCoreGeo, this._mat(gId, 'titaniumDark')),
        gId,
        false
      );
      statorCore.position.y = 0.0108;
      motorAssembly.add(statorCore);

      for (let c = 0; c < 12; c++) {
        const ca = (c / 12) * Math.PI * 2;
        const coil = this._tagMesh(
          new THREE.Mesh(sharedCopperCoilGeo, this._mat(gId, 'copperStator')),
          gId,
          false
        );
        coil.position.set(Math.cos(ca) * 0.0104, 0.0112, Math.sin(ca) * 0.0104);
        motorAssembly.add(coil);
      }

      // Rotating Rotor Group (Chrome Bell + Dark Ventilated Top Cap + Amber Crescent Blades)
      const spinGroup = new THREE.Group();
      const parkedAngle = rc.x > 0 ? (rc.z > 0 ? 0.54 : -0.46) : (rc.z > 0 ? -0.62 : 0.38);
      spinGroup.rotation.y = parkedAngle;
      motorAssembly.add(spinGroup);

      // Turned chrome-titanium motor bell cylinder
      const bellSkirt = this._tagMesh(
        new THREE.Mesh(bellSkirtGeo, this._mat(gId, 'motorBellRed')),
        gId
      );
      spinGroup.add(bellSkirt);

      // Dark anodized top cap hub + 6 radial spider spokes framing open ventilation windows over copper coils!
      const capCenter = this._tagMesh(
        new THREE.Mesh(sharedCapCenterGeo, this._mat(gId, 'titaniumDark')),
        gId,
        false
      );
      capCenter.position.y = 0.0176;
      spinGroup.add(capCenter);

      const capOuterRim = this._tagMesh(
        new THREE.Mesh(sharedCapRimGeo, this._mat(gId, 'titaniumDark')),
        gId,
        false
      );
      capOuterRim.rotation.x = Math.PI / 2;
      capOuterRim.position.y = 0.0176;
      spinGroup.add(capOuterRim);

      for (let p = 0; p < 6; p++) {
        const pa = (p / 6) * Math.PI * 2;
        const spoke = this._tagMesh(
          new THREE.Mesh(sharedCapSpokeGeo, this._mat(gId, 'titaniumDark')),
          gId,
          false
        );
        spoke.position.set(Math.sin(pa) * 0.0088, 0.0176, Math.cos(pa) * 0.0088);
        spoke.rotation.y = pa;
        spinGroup.add(spoke);
      }

      // Translucent amber-orange propeller central hub collar + conical anodized spinner nut
      const bladeMat = this._mat(gId, 'propAmberPoly').clone();
      bladeMat.userData = {
        ...this._mat(gId, 'propAmberPoly').userData,
        baseColor: bladeMat.color.clone(),
        baseEmissive: bladeMat.emissive.clone(),
        baseOpacity: 0.86,
      };
      this.groupMaterials.get(gId).push(bladeMat);

      const propHub = this._tagMesh(
        new THREE.Mesh(sharedPropHubGeo, this._mat(gId, 'motorBellRed')),
        gId,
        false
      );
      propHub.position.y = 0.0216;
      spinGroup.add(propHub);

      const spinnerCollar = this._tagMesh(
        new THREE.Mesh(sharedSpinnerCollarGeo, this._mat(gId, 'geoscanOrange')),
        gId,
        false
      );
      spinnerCollar.position.y = 0.0256;
      spinGroup.add(spinnerCollar);

      const spinnerCone = this._tagMesh(
        new THREE.Mesh(sharedSpinnerConeGeo, this._mat(gId, 'cncChrome')),
        gId,
        false
      );
      spinnerCone.position.y = 0.0294;
      spinGroup.add(spinnerCone);

      // Crescent 2-blade translucent amber-orange polycarbonate propeller (28° -> 7° twist)
      const bladeMesh = this._tagMesh(
        new THREE.Mesh(rc.spinDir > 0 ? bladeGeoCW : bladeGeoCCW, bladeMat),
        gId
      );
      bladeMesh.position.y = 0.0222;
      spinGroup.add(bladeMesh);

      // Custom GLSL amber-silver radial motion-blur rotor disc
      const blurMat = createRotorBlurShaderMaterial(rc.spinDir);
      const blurDisc = new THREE.Mesh(sharedBlurDiscGeo, blurMat);
      blurDisc.rotation.x = -Math.PI / 2;
      blurDisc.position.y = 0.0226;
      blurDisc.renderOrder = 4;
      motorAssembly.add(blurDisc);

      this.rotors.push({
        name: rc.name,
        groupId: gId,
        spinDir: rc.spinDir,
        spinGroup,
        baseAngle: parkedAngle,
        accumSpin: 0,
        bladeMesh,
        bladeMat,
        blurDisc,
        blurMat,
      });
    }
  }

  /* ---------------- 3b. Conical Spring-Damped Landing Supports ---------------- */

  _buildLandingDampers() {
    for (const rc of this.rotorCoords) {
      const gId = rc.groupId;
      const footX = rc.x * 0.97;
      const footZ = rc.z * 0.97;

      // Tapered conical upper leg sleeve attached to suspended chassis
      const upperCone = this._tagMesh(
        new THREE.Mesh(
          new THREE.CylinderGeometry(0.0098, 0.0062, 0.040, 20),
          this._mat(gId, 'legTerracotta')
        ),
        gId
      );
      upperCone.position.set(footX, 0.040, footZ);
      this.chassisGroup.add(upperCone);

      // Copper / Geoscan-orange anodized damper collar ring at base of upper cone
      const damperCollar = this._tagMesh(
        new THREE.Mesh(
          new THREE.TorusGeometry(0.0052, 0.0011, 10, 20),
          this._mat(gId, 'legTerracotta')
        ),
        gId,
        false
      );
      damperCollar.rotation.x = Math.PI / 2;
      damperCollar.position.set(footX, 0.0205, footZ);
      this.chassisGroup.add(damperCollar);

      // Helical spring coils scaling physically during touchdown compression
      const springGroup = new THREE.Group();
      springGroup.position.set(footX, 0.0075, footZ);
      this.feetRootGroup.add(springGroup);

      for (let k = 0; k < 4; k++) {
        const coil = new THREE.Mesh(
          new THREE.TorusGeometry(0.0044, 0.0009, 8, 18),
          this._mat(gId, 'copperStator')
        );
        coil.rotation.x = Math.PI / 2 + 0.12;
        coil.position.y = 0.0025 + k * 0.0038;
        springGroup.add(coil);
      }

      // Telescopic chrome damper piston
      const lowerPiston = this._tagMesh(
        new THREE.Mesh(
          new THREE.CylinderGeometry(0.0031, 0.0035, 0.030, 12),
          this._mat(gId, 'cncChrome')
        ),
        gId
      );
      lowerPiston.position.set(footX, 0.020, footZ);
      this.feetRootGroup.add(lowerPiston);

      // Rubber shock-absorbing hemispherical/conical foot pad resting flush at Y = 0.000
      const footPad = this._tagMesh(
        new THREE.Mesh(
          new THREE.CylinderGeometry(0.0068, 0.0096, 0.0062, 18),
          this._mat(gId, 'elastomer')
        ),
        gId
      );
      footPad.position.set(footX, 0.0031, footZ);
      this.feetRootGroup.add(footPad);

      const footCopperRing = new THREE.Mesh(
        new THREE.TorusGeometry(0.0070, 0.00085, 8, 18),
        this._mat(gId, 'copperStator')
      );
      footCopperRing.rotation.x = Math.PI / 2;
      footCopperRing.position.set(footX, 0.0063, footZ);
      this.feetRootGroup.add(footCopperRing);

      this.dampers.push({ springGroup });
    }
  }

  /* ---------------- 4. Nose 1-Axis Servo Gimbal OV13B10 (-80°..+30°) ---------------- */

  _buildNoseGimbalOV13B10() {
    const g = this.gimbalAssemblyGroup;
    g.position.set(0, 0.059, 0.098);

    // Anti-vibration top shelf + 4 elastomer damper balls inside nose recess
    const upperPlate = this._tagMesh(
      new THREE.Mesh(
        createChamferBoxGeo(0.038, 0.0038, 0.024, 0.004, 0.0009),
        this._mat('cam_main', 'carbonChassis')
      ),
      'cam_main'
    );
    upperPlate.position.set(0, 0.013, 0.008);
    g.add(upperPlate);

    for (const [sx, sz] of [[-1, -1], [1, -1], [-1, 1], [1, 1]]) {
      const ball = this._tagMesh(
        new THREE.Mesh(
          new THREE.SphereGeometry(0.0029, 12, 10),
          this._mat('cam_main', 'elastomer')
        ),
        'cam_main',
        false
      );
      ball.scale.y = 0.85;
      ball.position.set(sx * 0.0135, 0.0092, 0.008 + sz * 0.0068);
      g.add(ball);
    }

    // U-shaped CNC gimbal fork (П-образная вилка подвеса)
    const yokeBridge = this._tagMesh(
      new THREE.Mesh(
        createChamferBoxGeo(0.043, 0.0040, 0.022, 0.004, 0.001),
        this._mat('cam_main', 'titaniumDark')
      ),
      'cam_main'
    );
    yokeBridge.position.set(0, 0.0055, 0.012);
    g.add(yokeBridge);

    for (const side of [-1, 1]) {
      const yokeArm = this._tagMesh(
        new THREE.Mesh(
          createChamferBoxGeo(0.0042, 0.020, 0.020, 0.003, 0.0009),
          this._mat('cam_main', 'titaniumDark')
        ),
        'cam_main'
      );
      yokeArm.position.set(side * 0.0198, -0.0035, 0.020);
      g.add(yokeArm);

      const bearing = this._tagMesh(
        new THREE.Mesh(
          new THREE.CylinderGeometry(0.0038, 0.0038, 0.0030, 16),
          this._mat('cam_main', 'cncChrome')
        ),
        'cam_main',
        false
      );
      bearing.rotation.z = Math.PI / 2;
      bearing.position.set(side * 0.0222, -0.007, 0.024);
      g.add(bearing);
    }

    // Servo drive unit + articulated Geoscan-orange/copper servo linkage rod (серво-тяга)
    const servoBox = this._tagMesh(
      new THREE.Mesh(
        createChamferBoxGeo(0.0068, 0.013, 0.014, 0.0016, 0.0007),
        this._mat('cam_main', 'carbonChassis')
      ),
      'cam_main',
      false
    );
    servoBox.position.set(0.0235, 0.001, 0.011);
    g.add(servoBox);

    this.servoHorn = this._tagMesh(
      new THREE.Mesh(
        createChamferBoxGeo(0.0020, 0.0040, 0.0145, 0.0014, 0.0005),
        this._mat('cam_main', 'geoscanOrange')
      ),
      'cam_main',
      false
    );
    this.servoHorn.position.set(0.0255, -0.007, 0.024);
    g.add(this.servoHorn);

    // ---- Pivoting Black Anodized OV13B10 Camera Block ----
    this.gimbalPitchGroup = new THREE.Group();
    this.gimbalPitchGroup.position.set(0, -0.007, 0.024);
    g.add(this.gimbalPitchGroup);

    const camHousing = this._tagMesh(
      new THREE.Mesh(
        createChamferBoxGeo(0.032, 0.024, 0.022, 0.0045, 0.0014),
        this._mat('cam_main', 'carbonChassis')
      ),
      'cam_main'
    );
    // Коробчатый корпус модуля заменён чёрным шаром камеры — не торчит.
    camHousing.visible = false;
    this.gimbalPitchGroup.add(camHousing);
    this._addCadEdges(camHousing, 'cam_main', 32, 0.22);

    // ---- Чёрный шар камеры в носу (вместо коробчатого модуля OV13B10) ----
    const camBall = this._tagMesh(
      new THREE.Mesh(
        new THREE.SphereGeometry(0.0128, 32, 24),
        this._mat('cam_main', 'cameraBall')
      ),
      'cam_main'
    );
    camBall.position.set(0, 0, -0.010);
    this.gimbalPitchGroup.add(camBall);

    // Объектив на лицевой стороне шара (ось цилиндра — вперёд по +Z)
    const camBallObjective = this._tagMesh(
      new THREE.Mesh(
        new THREE.CylinderGeometry(0.0052, 0.0052, 0.0028, 20),
        this._mat('cam_main', 'opticalLens')
      ),
      'cam_main'
    );
    camBallObjective.rotation.x = Math.PI / 2;
    camBallObjective.position.set(0, 0, 0.0042);
    this.gimbalPitchGroup.add(camBallObjective);

    // Rear finned aluminum radiator heatsink
    for (let f = 0; f < 6; f++) {
      const fin = this._tagMesh(
        new THREE.Mesh(
          new THREE.BoxGeometry(0.025, 0.0016, 0.0050),
          this._mat('cam_main', 'cncSilver')
        ),
        'cam_main',
        false
      );
      fin.position.set(0, -0.0078 + f * 0.0031, -0.0125);
      this.gimbalPitchGroup.add(fin);
    }

    // Axial focus-hunting lens group (animates subtly during 'cam_main' hover micro-focus!)
    this.camFocusBarrelGroup = new THREE.Group();
    // Старый выдвижной объектив заменён объективом на чёрном шаре.
    this.camFocusBarrelGroup.visible = false;
    this.gimbalPitchGroup.add(this.camFocusBarrelGroup);

    const barrelPts = [
      new THREE.Vector2(0.0110, 0.009),
      new THREE.Vector2(0.0110, 0.015),
      new THREE.Vector2(0.0098, 0.0162),
      new THREE.Vector2(0.0098, 0.0215),
      new THREE.Vector2(0.0080, 0.0215),
      new THREE.Vector2(0.0070, 0.0175),
      new THREE.Vector2(0.0070, 0.011),
    ];
    const barrelGeo = new THREE.LatheGeometry(barrelPts, 32);
    barrelGeo.rotateX(Math.PI / 2);
    const lensBarrel = this._tagMesh(
      new THREE.Mesh(barrelGeo, this._mat('cam_main', 'titaniumDark')),
      'cam_main'
    );
    this.camFocusBarrelGroup.add(lensBarrel);

    // Signature copper anodized lens accent ring
    const copperLensRing = this._tagMesh(
      new THREE.Mesh(
        new THREE.TorusGeometry(0.0097, 0.00095, 12, 32),
        this._mat('cam_main', 'copperStator')
      ),
      'cam_main',
      false
    );
    copperLensRing.position.set(0, 0, 0.0212);
    this.camFocusBarrelGroup.add(copperLensRing);

    // Multi-element AR-coated glass objective
    const innerIris = new THREE.Mesh(
      new THREE.CircleGeometry(0.0069, 24),
      new THREE.MeshStandardMaterial({ color: 0x04080f, roughness: 0.35, metalness: 0.35 })
    );
    innerIris.position.set(0, 0, 0.0155);
    this.camFocusBarrelGroup.add(innerIris);

    const innerElement = new THREE.Mesh(
      new THREE.SphereGeometry(0.0058, 20, 14, 0, Math.PI * 2, 0, 0.58),
      this._mat('cam_main', 'opticalLens')
    );
    innerElement.rotation.x = Math.PI / 2;
    innerElement.position.set(0, 0, 0.0138);
    this.camFocusBarrelGroup.add(innerElement);

    const frontLens = this._tagMesh(
      new THREE.Mesh(
        new THREE.SphereGeometry(0.0086, 24, 16, 0, Math.PI * 2, 0, 0.62),
        this._mat('cam_main', 'opticalLens')
      ),
      'cam_main',
      false
    );
    frontLens.rotation.x = Math.PI / 2;
    frontLens.position.set(0, 0, 0.0148);
    this.camFocusBarrelGroup.add(frontLens);

    this.camMainLensOrigin = new THREE.Object3D();
    this.camMainLensOrigin.position.set(0, 0, 0.0056);
    this.gimbalPitchGroup.add(this.camMainLensOrigin);
  }

  /* ---------------- 5. Belly Optical Module OV9281 (-90°) + VI5300 ToF ---------------- */

  _buildBellyOpticsOV9281AndVI5300() {
    const g = this.bellyOpticsGroup;
    // Proudly positioned at Y = 0.0215 clearly outside/below the lower chassis belly (0.026)!
    g.position.set(0, 0.0215, 0.008);

    const plate = this._tagMesh(
      new THREE.Mesh(
        createChamferBoxGeo(0.062, 0.0065, 0.094, 0.008, 0.0015),
        this._mat('cam_opt', 'titaniumDark')
      ),
      'cam_opt'
    );
    g.add(plate);
    this._addCadEdges(plate, 'cam_opt', 32, 0.24);

    const silk = new THREE.Mesh(
      new THREE.PlaneGeometry(0.054, 0.084),
      new THREE.MeshBasicMaterial({
        map: this.bellySilkTex,
        transparent: true,
        opacity: 0.90,
        depthWrite: false,
      })
    );
    silk.rotation.x = Math.PI / 2;
    silk.position.set(0, -0.0034, 0);
    g.add(silk);

    // Raised CNC protective guard frame around sensors
    const frameBars = [
      [0, -0.0046, 0.034, 0.042, 0.0032, 0.0034],
      [0, -0.0046, -0.031, 0.042, 0.0032, 0.0034],
      [-0.0195, -0.0046, 0.0015, 0.0034, 0.0032, 0.068],
      [0.0195, -0.0046, 0.0015, 0.0034, 0.0032, 0.068],
    ];
    for (const [fx, fy, fz, fw, fh, fd] of frameBars) {
      const bar = this._tagMesh(
        new THREE.Mesh(
          new THREE.BoxGeometry(fw, fh, fd),
          this._mat('cam_opt', 'cncChrome')
        ),
        'cam_opt',
        false
      );
      bar.position.set(fx, fy, fz);
      g.add(bar);
    }

    for (const [sx, sz] of [[-1, -1], [1, -1], [-1, 1], [1, 1]]) {
      const bolt = this._tagMesh(
        new THREE.Mesh(
          new THREE.CylinderGeometry(0.0020, 0.0020, 0.002, 8),
          this._mat('cam_opt', 'cncChrome')
        ),
        'cam_opt',
        false
      );
      bolt.position.set(sx * 0.023, -0.0036, sz * 0.038);
      g.add(bolt);
    }

    // OV9281 (-90° Nadir) Global-Shutter Optical Flow Objective
    const ovGroup = new THREE.Group();
    ovGroup.position.set(0, -0.0032, 0.012);
    g.add(ovGroup);

    const ovBezel = this._tagMesh(
      new THREE.Mesh(
        new THREE.CylinderGeometry(0.0128, 0.0120, 0.0046, 28),
        this._mat('cam_opt', 'carbonChassis')
      ),
      'cam_opt',
      false
    );
    ovBezel.position.y = -0.0014;
    ovGroup.add(ovBezel);

    const ovTrimRing = this._tagMesh(
      new THREE.Mesh(
        new THREE.TorusGeometry(0.0108, 0.0008, 10, 28),
        this._mat('cam_opt', 'copperStator')
      ),
      'cam_opt',
      false
    );
    ovTrimRing.rotation.x = Math.PI / 2;
    ovTrimRing.position.y = -0.0036;
    ovGroup.add(ovTrimRing);

    const cmosDie = new THREE.Mesh(
      new THREE.PlaneGeometry(0.0092, 0.0062),
      new THREE.MeshStandardMaterial({ color: 0x0b2634, roughness: 0.24, metalness: 0.72 })
    );
    cmosDie.rotation.x = Math.PI / 2;
    cmosDie.position.y = -0.0015;
    ovGroup.add(cmosDie);

    const ovLens = this._tagMesh(
      new THREE.Mesh(
        new THREE.SphereGeometry(0.0098, 24, 16, 0, Math.PI * 2, 0, 0.56),
        this._mat('cam_opt', 'opticalLens')
      ),
      'cam_opt',
      false
    );
    ovLens.rotation.x = Math.PI;
    ovLens.position.y = 0.0046;
    ovGroup.add(ovLens);

    // Twin Ruby-IR Laser VI5300 ToF Rangefinder Module
    const tofGroup = new THREE.Group();
    tofGroup.position.set(0, -0.0032, -0.015);
    g.add(tofGroup);

    const tofHousing = this._tagMesh(
      new THREE.Mesh(
        createChamferBoxGeo(0.022, 0.0044, 0.012, 0.004, 0.0008),
        this._mat('cam_opt', 'carbonChassis')
      ),
      'cam_opt',
      false
    );
    tofHousing.position.y = -0.0014;
    tofGroup.add(tofHousing);

    for (const sx of [-0.0048, 0.0048]) {
      const eyeRim = new THREE.Mesh(
        new THREE.TorusGeometry(0.0029, 0.00048, 8, 18),
        this._mat('cam_opt', 'goldPad')
      );
      eyeRim.rotation.x = Math.PI / 2;
      eyeRim.position.set(sx, -0.0037, 0);
      tofGroup.add(eyeRim);

      const irEye = this._tagMesh(
        new THREE.Mesh(
          new THREE.SphereGeometry(0.0027, 16, 12, 0, Math.PI * 2, 0, 0.65),
          this._mat('cam_opt', 'irCoatWindow')
        ),
        'cam_opt',
        false
      );
      irEye.rotation.x = Math.PI;
      irEye.position.set(sx, -0.0018, 0);
      tofGroup.add(irEye);
    }

    this.camOptOrigin = new THREE.Object3D();
    this.camOptOrigin.position.set(0, -0.006, 0.002);
    g.add(this.camOptOrigin);
  }

  /* ---------------- CAD Explode Axis Datum Lines ---------------- */

  _buildExplodeGuideLines() {
    const pts = [
      0, 0.11, 0.008, 0, -0.08, 0.008,
      0, 0.059, 0.098, 0, 0.051, 0.21,
      0, 0.053, -0.078, 0, 0.053, -0.19,
    ];
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.Float32BufferAttribute(pts, 3));
    this.explodeGuidesMat = new THREE.LineBasicMaterial({
      color: 0x38bdf8,
      transparent: true,
      opacity: 0.0,
      depthWrite: false,
    });
    this.explodeGuides = new THREE.LineSegments(geo, this.explodeGuidesMat);
    this.chassisGroup.add(this.explodeGuides);
  }

  /* ---------------- 6 Exact 3D Hotspots & ONLY 8 Simple Box Colliders ---------------- */

  _buildHotspotAnchorsAndColliders() {
    const colliderMat = new THREE.MeshBasicMaterial({ visible: false });

    const addAnchor = (id, parentGroup, localPos) => {
      const anchor = new THREE.Object3D();
      anchor.position.copy(localPos);
      anchor.name = `HotspotAnchor_${id}`;
      parentGroup.add(anchor);
      this.hotspotAnchors.set(id, anchor);
      return anchor;
    };

    const addBoxCollider = (id, parent, pos, w, h, d) => {
      const box = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), colliderMat);
      box.position.copy(pos);
      box.userData.hotspotId = id;
      box.userData.isHotspotCollider = true;
      parent.add(box);
      this.raycastTargets.push(box);
      return box;
    };

    // 1. 'power_link' — anchor moves with lid; collider mounted on chassisGroup (synced only to explodeY) to prevent hover-peek oscillation!
    addAnchor('power_link', this.topCoverGroup, new THREE.Vector3(0, 0.106, -0.044));
    const pwrCol = addBoxCollider(
      'power_link',
      this.chassisGroup,
      new THREE.Vector3(0, 0.105, -0.045),
      0.052,
      0.034,
      0.042
    );
    this._stationaryShellColliders.push({ mesh: pwrCol, baseY: 0.105 });

    // 2. 'rk3576_core' — anchor on crown of teardrop shell; collider spans shell + peeked RK3576 chip without moving during magnetic peek
    addAnchor('rk3576_core', this.topCoverGroup, new THREE.Vector3(0, 0.111, 0.015));
    const rkCol = addBoxCollider(
      'rk3576_core',
      this.chassisGroup,
      new THREE.Vector3(0, 0.104, 0.018),
      0.068,
      0.042,
      0.068
    );
    this._stationaryShellColliders.push({ mesh: rkCol, baseY: 0.104 });

    // 3. 'cam_main' — front OV13B10 13MP camera on servo gimbal
    addAnchor('cam_main', this.gimbalAssemblyGroup, new THREE.Vector3(0, -0.006, 0.042));
    addBoxCollider(
      'cam_main',
      this.gimbalAssemblyGroup,
      new THREE.Vector3(0, -0.004, 0.022),
      0.052,
      0.050,
      0.062
    );

    // 4. 'cam_opt' — bottom OV9281 (-90°) + VI5300 ToF module on belly (Y = 0.0215)
    addAnchor('cam_opt', this.bellyOpticsGroup, new THREE.Vector3(0, -0.006, 0.002));
    addBoxCollider(
      'cam_opt',
      this.bellyOpticsGroup,
      new THREE.Vector3(0, -0.004, 0.0),
      0.076,
      0.024,
      0.102
    );

    // 5. 'motors_front' — FL & FR brushless motors + orange blades + front cloverleaf guards
    addAnchor('motors_front', this.motorsFrontGroup, new THREE.Vector3(0.100, 0.078, 0.105));
    addBoxCollider('motors_front', this.motorsFrontGroup, new THREE.Vector3(0.104, 0.076, 0.105), 0.136, 0.050, 0.138);
    addBoxCollider('motors_front', this.motorsFrontGroup, new THREE.Vector3(-0.104, 0.076, 0.105), 0.136, 0.050, 0.138);

    // 6. 'motors_rear' — RL & RR brushless motors + orange blades + rear cloverleaf guards
    addAnchor('motors_rear', this.motorsRearGroup, new THREE.Vector3(0.100, 0.078, -0.105));
    addBoxCollider('motors_rear', this.motorsRearGroup, new THREE.Vector3(0.104, 0.076, -0.105), 0.136, 0.050, 0.138);
    addBoxCollider('motors_rear', this.motorsRearGroup, new THREE.Vector3(-0.104, 0.076, -0.105), 0.136, 0.050, 0.138);
  }

  /* ---------------- Public Controls ---------------- */

  /**
   * Calibrated Geoscan Pioneer Mini 2 servo gimbal pitch:
   *  +10° ->  0° horizontal forward (+Z)
   *  -80° -> 90° strictly downward into nadir (-Y)
   *  +30° -> 20° pitched above horizon
   */
  setGimbalAngle(deg) {
    const next = clamp(Number.isFinite(Number(deg)) ? Number(deg) : 10, -80, 30);
    if (Math.abs(next - this.targetGimbalDeg) > 0.05 && this._clockSec > 0.1) {
      this._gimbalSliderActiveUntil = this._clockSec + 1.25;
    }
    this.targetGimbalDeg = next;
  }

  _applyGimbalRotation(deg, focusBarrelZ = 0) {
    const clampedVisual = clamp(deg, -80, 30);
    if (
      Math.abs(clampedVisual - this._appliedGimbalVisualDeg) > 0.0003 ||
      (this.camFocusBarrelGroup && Math.abs(this.camFocusBarrelGroup.position.z - focusBarrelZ) > 0.00002)
    ) {
      this._appliedGimbalVisualDeg = clampedVisual;
      const depressionRad = THREE.MathUtils.degToRad(10.0 - clampedVisual);
      this.gimbalPitchGroup.rotation.x = depressionRad;
      if (this.servoHorn) {
        this.servoHorn.rotation.x = depressionRad * 0.65;
      }
      if (this.camFocusBarrelGroup) {
        this.camFocusBarrelGroup.position.z = focusBarrelZ;
      }
    }
  }

  setLedColor(r, g, b) {
    if (r === null || r === undefined) {
      this.customLedColor = null;
      return;
    }
    const norm = (v) => {
      const n = Number(v) || 0;
      return clamp(n > 1.001 ? n / 255 : n, 0, 1);
    };
    if (!this.customLedColor) this.customLedColor = new THREE.Color();
    this.customLedColor.setRGB(norm(r), norm(g), norm(b), THREE.SRGBColorSpace);
  }

  setFlightMode(mode) {
    this.flightMode = mode || 'ON_LAND';
  }

  setSpringCompression(compression01) {
    const c = clamp(compression01, 0, 1);
    this.springCompression = c;
    const travel = c * 0.0155;
    this.chassisGroup.position.y = -travel;
    const springScaleY = Math.max(0.38, 1.0 - c * 0.52);
    const springBulge = 1.0 + c * 0.14;
    for (let i = 0; i < this.dampers.length; i++) {
      this.dampers[i].springGroup.scale.set(springBulge, springScaleY, springBulge);
    }
  }

  setExplodeFactor(t) {
    const raw = clamp(Number(t) || 0, 0, 1);
    this.explodeFactor = raw;
    const e = raw * raw * (3 - 2 * raw);

    this._explodeTopCoverY = e * 0.118;
    this.topCoverGroup.position.set(0, this._explodeTopCoverY + this._peekLift, 0);
    for (let i = 0; i < this._stationaryShellColliders.length; i++) {
      const sc = this._stationaryShellColliders[i];
      sc.mesh.position.y = sc.baseY + this._explodeTopCoverY;
    }

    this.rk3576BoardGroup.position.set(0, 0.0745 + e * 0.056, 0.008);
    this.propGuardsGroup.position.set(0, e * 0.028, 0);
    this.motorsFrontGroup.position.set(0, e * 0.068, e * 0.010);
    this.motorsRearGroup.position.set(0, e * 0.068, -e * 0.010);
    this.gimbalAssemblyGroup.position.set(0, 0.059 - e * 0.010, 0.098 + e * 0.092);
    this.batteryGroup.position.set(0, 0.053, -0.078 - e * 0.096);
    this.bellyOpticsGroup.position.set(0, 0.0215 - e * 0.082, 0.008);

    if (this.explodeGuidesMat) {
      this.explodeGuidesMat.opacity = smoothstep(0.03, 0.35, raw) * 0.36;
    }
  }

  setHotspotState(hoveredId, activeId) {
    this.hoveredHotspot = hoveredId || null;
    this.activeHotspot = activeId || null;
  }

  getHotspotAnchor(id) {
    return this.hotspotAnchors.get(id) || null;
  }

  getMainCameraWorldRay(originOut, dirOut) {
    this.camMainLensOrigin.getWorldPosition(originOut);
    this.camMainLensOrigin.getWorldQuaternion(this._tmpQuat);
    dirOut.set(0, 0, 1).applyQuaternion(this._tmpQuat).normalize();
  }

  getBellyOpticsWorldPos(posOut) {
    this.camOptOrigin.getWorldPosition(posOut);
    return posOut;
  }

  /* ---------------- Zero-Allocation Highlight & Dimming Refresh ---------------- */

  _refreshHighlightMaterials(safeDt, force = false) {
    const focusedId = this.hoveredHotspot || this.activeHotspot;
    const targetDim = focusedId ? 1.0 : 0.0;
    const prevDim = this.globalDimFactor;
    let nextDim = prevDim + (targetDim - prevDim) * Math.min(1, safeDt * 10.0);
    if (Math.abs(targetDim - nextDim) < 0.0005) nextDim = targetDim;
    const dimChanged = Math.abs(nextDim - prevDim) > 0.0001;
    this.globalDimFactor = nextDim;

    for (const [gid, matList] of this.groupMaterials.entries()) {
      const isHovered = this.hoveredHotspot === gid;
      const isActive = this.activeHotspot === gid;
      const targetHi = isHovered ? 1.0 : (isActive ? 0.85 : 0.0);
      const prevHi = this.groupHighlightState.get(gid) || 0;
      const hiDelta = Math.abs(targetHi - prevHi);

      if (!force && !this._materialsDirty && !dimChanged && hiDelta <= 0.001) {
        if (prevHi !== targetHi) this.groupHighlightState.set(gid, targetHi);
        continue;
      }

      let hi = prevHi + (targetHi - prevHi) * Math.min(1, safeDt * 12.0);
      if (Math.abs(targetHi - hi) <= 0.001) hi = targetHi;
      this.groupHighlightState.set(gid, hi);

      const dimAtten = lerp(1.0, 0.52, nextDim * (1.0 - hi));
      const targetEmissiveCol = isActive ? this._activeEmissive : this._accentEmissive;

      for (let i = 0; i < matList.length; i++) {
        const m = matList[i];
        const ud = m.userData;
        if (!ud || !ud.baseColor) continue;

        const boost = ud.isLightSurface ? (1.0 + hi * 0.04) : (1.0 + hi * 0.14);
        m.color.copy(ud.baseColor).multiplyScalar(dimAtten * boost);

        if (m.emissive) {
          this._tmpColorA.copy(ud.baseEmissive).lerp(targetEmissiveCol, hi);
          m.emissive.copy(this._tmpColorA);
          const peakEm = ud.isLightSurface ? 0.12 : (isHovered ? 0.30 : 0.22);
          m.emissiveIntensity = lerp(ud.baseEmissiveIntensity, peakEm, hi);
        }
        if (m.envMapIntensity !== undefined) {
          m.envMapIntensity = ud.baseEnvIntensity * dimAtten * (1.0 + hi * 0.32);
        }
      }

      const lines = this.groupEdgeLines.get(gid);
      if (lines) {
        for (let i = 0; i < lines.length; i++) {
          const ln = lines[i];
          const lud = ln.material.userData;
          ln.material.opacity = lerp(
            lud.baseOpacity * lerp(1.0, 0.40, nextDim),
            0.70,
            hi
          );
          this._tmpColorB.copy(lud.baseColor).lerp(this._activeEmissive, hi * 0.85);
          ln.material.color.copy(this._tmpColorB);
        }
      }
    }

    this._materialsDirty = false;
  }

  /* ---------------- Per-Frame 120 FPS Animation & Micro-Reactions ---------------- */

  update(dt, timeSec, targetRpmNorm = 0) {
    const safeDt = Math.min(0.05, Math.max(0.0001, dt));
    this._clockSec = timeSec;

    const focusedId = this.hoveredHotspot || this.activeHotspot;
    const microGate = this.explodeFactor < 0.05 ? (1.0 - smoothstep(0.025, 0.05, this.explodeFactor)) : 0.0;

    // Trigger BLDC magnetic cogging impulse on fresh hover/select of front or rear motor nodes!
    if (focusedId !== this._prevFocusedId) {
      if (focusedId === 'motors_front' && microGate > 0.1 && targetRpmNorm < 0.04) {
        this._frontCogImpulse = 1.0;
      } else if (focusedId === 'motors_rear' && microGate > 0.1 && targetRpmNorm < 0.04) {
        this._rearCogImpulse = 1.0;
      }
      this._prevFocusedId = focusedId;
    }

    // 1. Physical Hover Micro-Reaction A: 'rk3576_core' magnetic lid peek (+0.018u)
    const wantPeek = (focusedId === 'rk3576_core' ? 0.018 : 0.0) * microGate;
    const floatRipple = wantPeek > 0.001 ? Math.sin(timeSec * 3.6) * 0.0007 * microGate : 0;
    const targetPeek = wantPeek + floatRipple;
    if (Math.abs(targetPeek - this._peekLift) > 0.00002) {
      this._peekLift += (targetPeek - this._peekLift) * Math.min(1, safeDt * 9.5);
      if (Math.abs(targetPeek - this._peekLift) <= 0.00002) this._peekLift = targetPeek;
      this.topCoverGroup.position.y = this._explodeTopCoverY + this._peekLift;
      const peekNorm = clamp(this._peekLift / 0.018, 0, 1);
      this.npuGlowTraceMat.emissiveIntensity = 0.22 + peekNorm * (1.25 + 0.35 * Math.sin(timeSec * 6.0));
    }

    // 2. Physical Hover Micro-Reaction B: 'cam_main' optical micro-focus (when slider isn't being dragged)
    const wantCamFocus = (focusedId === 'cam_main' && timeSec > this._gimbalSliderActiveUntil ? 1.0 : 0.0) * microGate;
    this._camFocusAmt += (wantCamFocus - this._camFocusAmt) * Math.min(1, safeDt * 7.5);
    if (Math.abs(wantCamFocus - this._camFocusAmt) < 0.0005) this._camFocusAmt = wantCamFocus;

    this.gimbalDeg += (this.targetGimbalDeg - this.gimbalDeg) * Math.min(1, safeDt * 11.0);
    const focusPitchNodDeg = this._camFocusAmt > 0.001
      ? (Math.sin(timeSec * 2.7) * 1.8 + Math.sin(timeSec * 5.9) * 0.55) * this._camFocusAmt
      : 0.0;
    const focusBarrelZ = this._camFocusAmt > 0.001
      ? Math.sin(timeSec * 4.4) * 0.0011 * this._camFocusAmt
      : 0.0;
    this._applyGimbalRotation(this.gimbalDeg + focusPitchNodDeg, focusBarrelZ);

    // 3. Dual-mode Propeller Physics, BLDC Idle Cogging Spin & Amber-Silver GLSL Blur
    this.rpmNorm = clamp(targetRpmNorm, 0, 1);
    const omega = this.rpmNorm * 58.0;
    this.propPhase = (this.propPhase + omega * safeDt) % (Math.PI * 200);

    const wantFrontCog = (focusedId === 'motors_front' && this.rpmNorm < 0.03 ? 1.0 : 0.0) * microGate;
    const wantRearCog = (focusedId === 'motors_rear' && this.rpmNorm < 0.03 ? 1.0 : 0.0) * microGate;
    this._frontCogAmt += (wantFrontCog - this._frontCogAmt) * Math.min(1, safeDt * 9.0);
    this._rearCogAmt += (wantRearCog - this._rearCogAmt) * Math.min(1, safeDt * 9.0);
    this._frontCogImpulse *= Math.exp(-safeDt * 4.5);
    this._rearCogImpulse *= Math.exp(-safeDt * 4.5);

    const bladeAlpha = 0.86 * (1.0 - smoothstep(0.16, 0.72, this.rpmNorm) * 0.82);
    const showBlur = this.rpmNorm > 0.055;

    for (let i = 0; i < this.rotors.length; i++) {
      const r = this.rotors[i];
      const isFront = r.groupId === 'motors_front';
      const cogAmt = isFront ? this._frontCogAmt : this._rearCogAmt;
      const cogImp = isFront ? this._frontCogImpulse : this._rearCogImpulse;

      if (this.rpmNorm > 0.002) {
        r.accumSpin += omega * safeDt * r.spinDir * (1.0 + (i % 2) * 0.03);
      } else if (cogAmt > 0.002 || cogImp > 0.002) {
        // Authentic BLDC magnetic pre-arm cogging kick + gentle 12-pole detent stepping!
        const kickRate = cogImp * 4.6 * Math.cos((1.0 - cogImp) * 7.0);
        const idleDetentRate = cogAmt * (1.15 + 0.65 * Math.sin(r.accumSpin * 6.0));
        r.accumSpin += (kickRate + idleDetentRate) * safeDt * r.spinDir;
      }

      const nextAngle = r.baseAngle + r.accumSpin;
      if (Math.abs(r.spinGroup.rotation.y - nextAngle) > 0.0001) {
        r.spinGroup.rotation.y = nextAngle;
      }

      if (Math.abs(r.bladeMat.opacity - bladeAlpha) > 0.001) {
        r.bladeMat.opacity = bladeAlpha;
      }
      r.bladeMesh.castShadow = this.rpmNorm < 0.55;

      r.blurDisc.visible = showBlur;
      if (showBlur) {
        r.blurMat.uniforms.uRpm.value = this.rpmNorm;
        r.blurMat.uniforms.uPhase.value = this.propPhase + i * 1.1;
        r.blurMat.uniforms.uTime.value = timeSec;
        r.blurMat.uniforms.uHighlight.value = this.groupHighlightState.get(r.groupId) || 0;
        r.blurMat.uniforms.uOpacityBoost.value = (focusedId && focusedId !== r.groupId) ? 0.45 : 1.0;
      }
    }

    // 4. Physical Hover Micro-Reaction C: 'power_link' tactile button depress & traveling RGB wave
    const wantPwrHover = (focusedId === 'power_link' ? 1.0 : 0.0) * microGate;
    if (Math.abs(wantPwrHover - this._powerPressAmt) > 0.0005) {
      this._powerPressAmt += (wantPwrHover - this._powerPressAmt) * Math.min(1, safeDt * 12.0);
      if (Math.abs(wantPwrHover - this._powerPressAmt) <= 0.0005) this._powerPressAmt = wantPwrHover;
      if (this.powerButtonCap) {
        this.powerButtonCap.position.y = 0.0015 - this._powerPressAmt * 0.0014;
      }
    }

    let pulse = 1.0;
    if (this.customLedColor) {
      this.ledTargetColor.copy(this.customLedColor);
      pulse = 0.88 + 0.18 * Math.sin(timeSec * 3.2);
    } else if (this.flightMode === 'IN_SKY' || this.flightMode === 'ARMED') {
      const cycle = (timeSec * 1.35) % 1.0;
      if (cycle > 0.82 && cycle < 0.92) {
        this.ledTargetColor.setHex(0xf59e0b);
        pulse = 1.48;
      } else {
        this.ledTargetColor.setHex(0x22d3ee);
        pulse = 0.84 + 0.28 * Math.sin(timeSec * 4.5);
      }
    } else {
      this.ledTargetColor.setHex(0x10b981);
      pulse = 0.70 + 0.34 * (0.5 + 0.5 * Math.sin(timeSec * 2.4));
    }

    const waveBoost = 1.0 + this._powerPressAmt * (0.45 + 0.25 * Math.sin(timeSec * 9.5));
    this.ledCurrentColor.lerp(this.ledTargetColor, Math.min(1, safeDt * 12.0));
    this.ledMaterial.color.copy(this.ledCurrentColor);
    this.ledMaterial.emissive.copy(this.ledCurrentColor);
    this.ledMaterial.emissiveIntensity = 1.9 * pulse * waveBoost;

    this.powerHaloMat.uniforms.uColor.value.copy(this.ledCurrentColor);
    this.powerHaloMat.uniforms.uIntensity.value = 1.75 * pulse * waveBoost;
    this.powerHaloMat.uniforms.uWaveAmt.value = this._powerPressAmt;
    this.powerHaloMat.uniforms.uTime.value = timeSec;

    if (this.ledPointLight) {
      this.ledPointLight.color.copy(this.ledCurrentColor);
      this.ledPointLight.intensity = 0.38 * pulse * waveBoost;
    }

    // 5. Smart Dirty-Checked Subsystem Highlight & Dimming (< 0.02 ms idle!)
    this._refreshHighlightMaterials(safeDt, false);
  }
}
