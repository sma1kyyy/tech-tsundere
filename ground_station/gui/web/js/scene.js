import THREE from './three_loader.js';
import { PioneerMini2Model, HOTSPOT_DEFS } from './drone_model.js?v=web-final-3';
import { buildScanEffect } from './scene_parts/scan.js?v=web-final-3';

/* ============================================================================
   TECH-TSUNDERE // GEOSCAN PIONEER MINI 2 — REAL-TIME WEBGL STUDIO & CHOREOGRAPHY
   - 60–120 FPS frame-rate-independent exponential damping + inertial orbit
   - Adaptive Performance Governor (1.75x -> 1.25x DPR) & Smart Shadow Sleep
   - Dual Studio Lighting Modes: 'tactical' (#0c1017 + stage spot) & 'cyclorama' (#E8E5DD)
   - OV13B10 3D Holographic Laser Vision Frustum + Synchronized Traveling Scan Plane
   - OV9281 + VI5300 Magnetic Cushion Levitation + ToF Laser Cone & Floor Capture Grid
   ============================================================================ */

const clamp = (v, lo, hi) => (v < lo ? lo : v > hi ? hi : v);
const clamp01 = (v) => (v < 0 ? 0 : v > 1 ? 1 : v);
const lerp = (a, b, t) => a + (b - a) * t;
const damp = (cur, goal, lambda, dt) => cur + (goal - cur) * (1 - Math.exp(-lambda * dt));

const smoothstep = (e0, e1, x) => {
  const t = clamp01((x - e0) / Math.max(1e-6, e1 - e0));
  return t * t * (3 - 2 * t);
};
const easeOutCubic = (t) => 1 - Math.pow(1 - clamp01(t), 3);
const easeInOutCubic = (t) => {
  const x = clamp01(t);
  return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2;
};

const nearestAngle = (cur, goal) => {
  const twoPi = Math.PI * 2;
  const delta = ((((goal - cur) % twoPi) + twoPi * 1.5) % twoPi) - Math.PI;
  return cur + delta;
};

/* ---------------- Dual Studio Palettes ('tactical' & 'cyclorama') ---------------- */

const STUDIO_THEMES = {
  tactical: {
    bg: new THREE.Color(0x0c1017),
    fogDensity: 0.168,
    floorColor: new THREE.Color(0x141b26),
    floorRoughness: 0.64,
    floorMetalness: 0.14,
    floorEnvIntensity: 0.58,
    exposure: 1.14,
    hemiSky: new THREE.Color(0xe2f0ff),
    hemiGround: new THREE.Color(0x182232),
    hemiIntensity: 0.86,
    keyColor: new THREE.Color(0xffffff),
    keyIntensity: 2.72,
    spotColor: new THREE.Color(0xf4f9ff),
    spotIntensity: 15.5,
    spotPoolOpacity: 0.44,
    rimColor: new THREE.Color(0x38bdf8),
    rimIntensity: 1.34,
    kickColor: new THREE.Color(0xf59e0b),
    kickIntensity: 0.66,
    cageColor: new THREE.Color(0x64748b),
    cageOpacity: 0.17,
    shadowOpacity: 0.84,
    dustColor: new THREE.Color(0x94a3b8),
    wireCyan: new THREE.Color(0x38bdf8),
    wireAmber: new THREE.Color(0xf59e0b),
  },
  cyclorama: {
    bg: new THREE.Color(0xeae8e2),
    fogDensity: 0.052,
    floorColor: new THREE.Color(0xe4e1d9),
    floorRoughness: 0.84,
    floorMetalness: 0.03,
    floorEnvIntensity: 0.23,
    exposure: 0.91,
    hemiSky: new THREE.Color(0xffffff),
    hemiGround: new THREE.Color(0xbcb8b0),
    hemiIntensity: 0.92,
    keyColor: new THREE.Color(0xfffdf8),
    keyIntensity: 1.58,
    spotColor: new THREE.Color(0xfffcf5),
    spotIntensity: 2.8,
    spotPoolOpacity: 0.0,
    rimColor: new THREE.Color(0x64748b),
    rimIntensity: 0.32,
    kickColor: new THREE.Color(0xd9531e),
    kickIntensity: 0.12,
    cageColor: new THREE.Color(0x334155),
    cageOpacity: 0.20,
    shadowOpacity: 0.48,
    dustColor: new THREE.Color(0x475569),
    wireCyan: new THREE.Color(0x0284c7),
    wireAmber: new THREE.Color(0xd2511c),
  },
};

/* ---------------- Studio Environment & Pad Procedural Textures ---------------- */

function createStudioEnvironment(renderer, mode = 'tactical') {
  const w = 512;
  const h = 256;
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d');

  const drawSoftbox = (x, y, sw, sh, col) => {
    const g = ctx.createRadialGradient(
      x + sw / 2,
      y + sh / 2,
      2,
      x + sw / 2,
      y + sh / 2,
      Math.max(sw, sh) * 0.78
    );
    g.addColorStop(0, col);
    g.addColorStop(0.55, col.replace(/[\d.]+\)\s*$/, (m) => `${(parseFloat(m) * 0.45).toFixed(3)})`));
    g.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = g;
    ctx.fillRect(x - sw * 0.3, y - sh * 0.3, sw * 1.6, sh * 1.6);
  };

  if (mode === 'cyclorama') {
    const bg = ctx.createLinearGradient(0, 0, 0, h);
    bg.addColorStop(0.0, '#faf8f3');
    bg.addColorStop(0.46, '#eae7df');
    bg.addColorStop(0.54, '#dcd8ce');
    bg.addColorStop(1.0, '#c8c3b8');
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, w, h);

    // Architectural negative-fill graphite studio flags so glossy white shell retains crisp dark contour reflections
    drawSoftbox(w * 0.04, h * 0.34, w * 0.16, h * 0.24, 'rgba(22, 26, 34, 0.58)');
    drawSoftbox(w * 0.48, h * 0.36, w * 0.15, h * 0.22, 'rgba(26, 32, 42, 0.50)');
    // Bright overhead softboxes
    drawSoftbox(w * 0.22, h * 0.05, w * 0.32, h * 0.16, 'rgba(255, 255, 255, 0.96)');
    drawSoftbox(w * 0.66, h * 0.10, w * 0.24, h * 0.14, 'rgba(255, 250, 242, 0.85)');
  } else {
    const bg = ctx.createLinearGradient(0, 0, 0, h);
    bg.addColorStop(0.0, '#222d3d');
    bg.addColorStop(0.44, '#111722');
    bg.addColorStop(0.54, '#0b0f17');
    bg.addColorStop(1.0, '#06080d');
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, w, h);

    // High-contrast automotive softbox strips for glossy white shell & amber blades
    drawSoftbox(w * 0.14, h * 0.06, w * 0.28, h * 0.18, 'rgba(248, 252, 255, 0.98)');
    drawSoftbox(w * 0.56, h * 0.10, w * 0.28, h * 0.16, 'rgba(186, 230, 255, 0.78)');
    drawSoftbox(w * 0.82, h * 0.28, w * 0.15, h * 0.22, 'rgba(245, 158, 11, 0.38)');
    drawSoftbox(w * 0.36, h * 0.70, w * 0.28, h * 0.16, 'rgba(56, 189, 248, 0.18)');
  }

  const tex = new THREE.CanvasTexture(canvas);
  tex.mapping = THREE.EquirectangularReflectionMapping;
  tex.colorSpace = THREE.SRGBColorSpace;
  const pmrem = new THREE.PMREMGenerator(renderer);
  const env = pmrem.fromEquirectangular(tex).texture;
  pmrem.dispose();
  tex.dispose();
  return env;
}

function createStageSpotlightPoolTexture() {
  const s = 512;
  const c = document.createElement('canvas');
  c.width = s;
  c.height = s;
  const ctx = c.getContext('2d');
  const g = ctx.createRadialGradient(s / 2, s / 2, s * 0.02, s / 2, s / 2, s * 0.49);
  g.addColorStop(0.0, 'rgba(186, 224, 255, 0.34)');
  g.addColorStop(0.28, 'rgba(120, 175, 230, 0.19)');
  g.addColorStop(0.62, 'rgba(56, 118, 178, 0.06)');
  g.addColorStop(1.0, 'rgba(12, 16, 23, 0.0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, s, s);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

/* Пол сцены: одна ровная поверхность без разметки.
   Раньше здесь была тактическая сетка, штемпели и окружности
   посадочной площадки — визуальный мусор, по требованию заказчика
   на главном экране их быть не должно. */
function createPadDecalTexture() {
  const s = 4;
  const c = document.createElement('canvas');
  c.width = s;
  c.height = s;
  const ctx = c.getContext('2d');
  ctx.clearRect(0, 0, s, s);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

function createContactShadowTexture() {
  const s = 256;
  const c = document.createElement('canvas');
  c.width = s;
  c.height = s;
  const ctx = c.getContext('2d');
  const g = ctx.createRadialGradient(s / 2, s / 2, s * 0.03, s / 2, s / 2, s * 0.48);
  g.addColorStop(0.0, 'rgba(0, 0, 0, 0.90)');
  g.addColorStop(0.42, 'rgba(0, 0, 0, 0.50)');
  g.addColorStop(0.76, 'rgba(0, 0, 0, 0.14)');
  g.addColorStop(1.0, 'rgba(0, 0, 0, 0.0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, s, s);
  return new THREE.CanvasTexture(c);
}

/* ---------------- Custom GLSL Studio & Holographic Laser Shaders ---------------- */

function createDownwashShaderMaterial() {
  return new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    blending: THREE.NormalBlending,
    uniforms: {
      uTime: { value: 0 },
      uIntensity: { value: 0 },
      uRadius: { value: 0.35 },
      uThemeBlend: { value: 0 },
    },
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      void main() {
        vUv = uv * 2.0 - 1.0;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      uniform float uTime;
      uniform float uIntensity;
      uniform float uRadius;
      uniform float uThemeBlend;
      varying vec2 vUv;
      void main() {
        float r = length(vUv);
        if (r > 1.0 || uIntensity <= 0.001) discard;
        float angle = atan(vUv.y, vUv.x);
        float wave1 = fract(r * 2.4 - uTime * 1.45);
        float ring1 = smoothstep(0.0, 0.18, wave1) * (1.0 - smoothstep(0.18, 0.62, wave1));
        float swirl = 0.5 + 0.5 * sin(angle * 6.0 - uTime * 8.0 + r * 10.0);
        float env = smoothstep(0.10, 0.28, r) * (1.0 - smoothstep(uRadius, 1.0, r));
        float alpha = (ring1 * 0.75 + 0.25 * swirl) * env * uIntensity * mix(0.38, 0.46, uThemeBlend);

        vec3 darkCol = mix(vec3(0.28, 0.84, 1.15), vec3(1.10, 0.45, 0.16), r * 0.55);
        vec3 lightCol = mix(vec3(0.02, 0.48, 0.78), vec3(0.84, 0.30, 0.08), r * 0.55);
        vec3 col = mix(darkCol, lightCol, uThemeBlend);
        gl_FragColor = vec4(col, alpha);
      }
    `,
  });
}

function createMainFrustumWallShaderMaterial() {
  return new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    side: THREE.DoubleSide,
    blending: THREE.NormalBlending,
    uniforms: {
      uTime: { value: 0 },
      uOpacity: { value: 0 },
      uScanPhase: { value: 0 },
      uThemeBlend: { value: 0 },
    },
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      void main() {
        vUv = uv;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      uniform float uTime;
      uniform float uOpacity;
      uniform float uScanPhase;
      uniform float uThemeBlend;
      varying vec2 vUv;

      void main() {
        if (uOpacity <= 0.002) discard;
        // vUv.x: 0..1 across pyramid face, vUv.y: 0 (lens apex) -> 1 (far range)
        float depth = vUv.y;
        float across = abs(vUv.x - 0.5) * 2.0;

        // Crisp glowing edge rails along the 4 frustum corners
        float edgeGlow = pow(across, 3.2);
        // Longitudinal laser scanlines & range ticks
        float longLines = smoothstep(0.82, 0.98, 0.5 + 0.5 * cos(vUv.x * 37.699));
        float rangeTicks = smoothstep(0.90, 0.99, 0.5 + 0.5 * cos(depth * 50.265));

        // Synchronized traveling laser scan wave matching 3D scan slice
        float distToScan = depth - uScanPhase;
        float leadEdge = exp(-abs(distToScan) * 46.0);
        float trailWake = (distToScan < 0.0 && distToScan > -0.26)
          ? smoothstep(-0.26, 0.0, distToScan) * 0.45
          : 0.0;

        float apexBoost = (1.0 - smoothstep(0.0, 0.22, depth)) * 0.35;
        float farFade = 1.0 - smoothstep(0.84, 1.0, depth) * 0.55;

        vec3 cyanDark = vec3(0.24, 0.84, 1.20);
        vec3 amberDark = vec3(1.25, 0.52, 0.14);
        vec3 cyanLight = vec3(0.01, 0.50, 0.80);
        vec3 amberLight = vec3(0.86, 0.30, 0.06);

        vec3 cCyan = mix(cyanDark, cyanLight, uThemeBlend);
        vec3 cAmber = mix(amberDark, amberLight, uThemeBlend);

        vec3 col = mix(cCyan, cAmber, clamp(leadEdge * 0.72 + rangeTicks * 0.25, 0.0, 1.0));

        float density = (
          0.065 +
          edgeGlow * 0.26 +
          longLines * 0.055 +
          rangeTicks * 0.075 +
          trailWake * 0.32 +
          leadEdge * 0.68 +
          apexBoost
        ) * farFade;

        float alpha = clamp(density * uOpacity * mix(1.0, 1.22, uThemeBlend), 0.0, 0.82);
        if (alpha <= 0.003) discard;
        gl_FragColor = vec4(col, alpha);
      }
    `,
  });
}

function createMainScanSliceShaderMaterial() {
  return new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    side: THREE.DoubleSide,
    blending: THREE.NormalBlending,
    uniforms: {
      uTime: { value: 0 },
      uOpacity: { value: 0 },
      uThemeBlend: { value: 0 },
      uTrash: { value: Array.from({ length: 12 }, () => new THREE.Vector2(0, 0)) },
      uTrashCount: { value: 0 },
    },
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      void main() {
        vUv = uv;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      uniform float uTime;
      uniform float uOpacity;
      uniform float uThemeBlend;
      uniform vec2 uTrash[12];
      uniform float uTrashCount;
      varying vec2 vUv;

      void main() {
        if (uOpacity <= 0.002) discard;
        vec2 p = vUv * 2.0 - 1.0; // -1..1
        vec2 ap = abs(p);

        // Outer glowing laser perimeter frame
        float borderDist = max(ap.x, ap.y);
        float outerFrame = smoothstep(0.93, 0.985, borderDist);

        // Corner tactical L-brackets inside slice
        float inCornerZone = step(0.62, ap.x) * step(0.56, ap.y);
        float bracketStroke = (smoothstep(0.83, 0.86, ap.x) * step(ap.x, 0.89) +
                               smoothstep(0.80, 0.835, ap.y) * step(ap.y, 0.875)) * inCornerZone;

        // 6x4 YOLO tensor sub-grid
        vec2 gUv = fract(vUv * vec2(6.0, 4.0));
        vec2 gDist = min(gUv, 1.0 - gUv);
        float subGrid = (1.0 - smoothstep(0.0, 0.032, min(gDist.x, gDist.y))) * 0.35;

        // Center optical bore-sight reticle
        float r = length(p * vec2(1.35, 1.0));
        float centerRing = smoothstep(0.20, 0.225, r) * (1.0 - smoothstep(0.235, 0.26, r));
        float crossAxes = ((1.0 - smoothstep(0.0, 0.018, ap.x)) * step(ap.y, 0.34) +
                           (1.0 - smoothstep(0.0, 0.022, ap.y)) * step(ap.x, 0.30)) * step(0.07, r);

        // Vertical laser raster scan bar inside the slice
        float sweepY = sin(uTime * 3.8) * 0.85;
        float sweepBar = exp(-abs(p.y - sweepY) * 18.0) * 0.45;

        vec3 cCyan = mix(vec3(0.28, 0.88, 1.25), vec3(0.01, 0.48, 0.78), uThemeBlend);
        vec3 cAmber = mix(vec3(1.30, 0.54, 0.14), vec3(0.86, 0.28, 0.05), uThemeBlend);

        float accentMask = clamp(bracketStroke + centerRing + sweepBar * 0.6, 0.0, 1.0);
        vec3 col = mix(cCyan, cAmber, accentMask);

        float alpha = (
          0.08 +
          outerFrame * 0.75 +
          clamp(bracketStroke, 0.0, 1.0) * 0.72 +
          subGrid +
          centerRing * 0.7 +
          clamp(crossAxes, 0.0, 1.0) * 0.55 +
          sweepBar
        ) * uOpacity * mix(1.0, 1.18, uThemeBlend);

        gl_FragColor = vec4(col, clamp(alpha, 0.0, 0.90));
      }
    `,
  });
}

function createOptTofConeShaderMaterial() {
  return new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    side: THREE.DoubleSide,
    blending: THREE.NormalBlending,
    uniforms: {
      uTime: { value: 0 },
      uOpacity: { value: 0 },
      uThemeBlend: { value: 0 },
    },
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      varying vec3 vNormalView;
      varying vec3 vViewDir;
      void main() {
        vUv = uv;
        vec4 mv = modelViewMatrix * vec4(position, 1.0);
        vNormalView = normalize(normalMatrix * normal);
        vViewDir = normalize(-mv.xyz);
        gl_Position = projectionMatrix * mv;
      }
    `,
    fragmentShader: /* glsl */ `
      uniform float uTime;
      uniform float uOpacity;
      uniform float uThemeBlend;
      varying vec2 vUv;
      varying vec3 vNormalView;
      varying vec3 vViewDir;

      void main() {
        if (uOpacity <= 0.002) discard;
        // vUv.y: 1.0 at top (VI5300 emitter) -> 0.0 at floor impact
        float fresnel = 1.0 - abs(dot(normalize(vNormalView), normalize(vViewDir)));
        float rim = pow(clamp(fresnel, 0.0, 1.0), 1.8);

        // Downward Class-1 ToF photon pulses + upward reflected echo
        float downPulse = pow(fract(vUv.y * 2.5 + uTime * 2.6), 5.0);
        float upEcho = pow(fract((1.0 - vUv.y) * 2.0 + uTime * 2.6), 7.0) * 0.55;
        float spokes = smoothstep(0.84, 0.99, 0.5 + 0.5 * cos(vUv.x * 50.265));
        float rings = smoothstep(0.88, 0.99, 0.5 + 0.5 * cos(vUv.y * 43.98 + uTime * 10.0));

        vec3 rubyAmber = mix(vec3(1.32, 0.44, 0.16), vec3(0.86, 0.25, 0.06), uThemeBlend);
        vec3 lidarCyan = mix(vec3(0.24, 0.86, 1.22), vec3(0.01, 0.50, 0.80), uThemeBlend);
        vec3 col = mix(rubyAmber, lidarCyan, clamp(upEcho + rings * 0.45, 0.0, 1.0));

        float verticalEnv = 0.55 + 0.45 * smoothstep(0.0, 0.25, vUv.y);
        float alpha = (
          0.11 +
          rim * 0.34 +
          downPulse * 0.46 +
          upEcho * 0.32 +
          spokes * 0.12 +
          rings * 0.18
        ) * verticalEnv * uOpacity * mix(1.0, 1.22, uThemeBlend);

        gl_FragColor = vec4(col, clamp(alpha, 0.0, 0.86));
      }
    `,
  });
}

function createOptFloorGridShaderMaterial() {
  return new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    side: THREE.DoubleSide,
    blending: THREE.NormalBlending,
    uniforms: {
      uTime: { value: 0 },
      uOpacity: { value: 0 },
      uThemeBlend: { value: 0 },
    },
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      void main() {
        vUv = uv;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      uniform float uTime;
      uniform float uOpacity;
      uniform float uThemeBlend;
      varying vec2 vUv;

      void main() {
        if (uOpacity <= 0.002) discard;
        vec2 p = vUv * 2.0 - 1.0; // -1..1
        vec2 ap = abs(p);
        float boxR = max(ap.x, ap.y);
        if (boxR > 1.0) discard;

        // 1. Crisp 8x8 waste-capture segmentation matrix grid
        vec2 cellCoord = floor(vUv * 8.0);
        vec2 cellUv = fract(vUv * 8.0);
        vec2 cellEdge = min(cellUv, 1.0 - cellUv);
        float gridLine = 1.0 - smoothstep(0.012, 0.042, min(cellEdge.x, cellEdge.y));

        // Major center axes
        float majorAxes = (1.0 - smoothstep(0.004, 0.014, min(ap.x, ap.y))) * 0.65;

        // Outer square perimeter + bold tactical corner brackets
        float outerBorder = smoothstep(0.962, 0.988, boxR) * (1.0 - smoothstep(0.992, 1.0, boxR));
        float cornerZone = step(0.74, ap.x) * step(0.74, ap.y);
        float cornerBrackets = smoothstep(0.935, 0.965, boxR) * cornerZone;

        // 2. Orthogonal X & Z laser sweep bars across the capture pad
        float sweepX = sin(uTime * 2.15) * 0.92;
        float sweepY = cos(uTime * 1.65) * 0.92;
        float barX = exp(-abs(p.x - sweepX) * 26.0);
        float barY = exp(-abs(p.y - sweepY) * 26.0);

        // 3. VI5300 ToF concentric rangefinder impact rings (offset slightly aft toward VI5300 eye)
        vec2 tofCenter = vec2(0.0, 0.08);
        float rTof = length(p - tofCenter);
        float tofPing = fract(rTof * 2.8 - uTime * 1.85);
        float tofRings = smoothstep(0.0, 0.14, tofPing) * (1.0 - smoothstep(0.14, 0.42, tofPing))
          * (1.0 - smoothstep(0.25, 0.92, rTof));
        float tofSpot = 1.0 - smoothstep(0.0, 0.055, rTof);

        // 4. Метки отсканированного мусора — ровно на 3D-моделях предметов
        float targetHighlight = 0.0;
        for (int ti = 0; ti < 12; ti++) {
          if (float(ti) >= uTrashCount) break;
          vec2 tp = uTrash[ti];
          float td = length(p - tp);
          float ring = smoothstep(0.10, 0.062, td) * (1.0 - smoothstep(0.062, 0.10, td));
          float disc = (1.0 - smoothstep(0.0, 0.05, td)) * 0.30;
          float tpulse = 0.55 + 0.45 * sin(uTime * 2.6 + float(ti) * 1.7);
          targetHighlight += (ring * 1.10 + disc) * tpulse;
        }

        vec3 cCyan = mix(vec3(0.24, 0.86, 1.24), vec3(0.01, 0.48, 0.78), uThemeBlend);
        vec3 cAmber = mix(vec3(1.32, 0.50, 0.14), vec3(0.86, 0.27, 0.05), uThemeBlend);

        float amberMix = clamp(
          cornerBrackets + tofSpot + tofRings * 0.75 + targetHighlight * 1.1 + barY * 0.45,
          0.0,
          1.0
        );
        vec3 col = mix(cCyan, cAmber, amberMix);

        float vignette = 1.0 - smoothstep(0.82, 1.0, boxR) * 0.35;
        float alpha = (
          0.045 * vignette +
          gridLine * 0.30 * vignette +
          majorAxes * 0.38 +
          outerBorder * 0.65 +
          cornerBrackets * 0.88 +
          (barX + barY) * 0.36 * vignette +
          tofRings * 0.52 +
          tofSpot * 0.92 +
          targetHighlight * 0.72
        ) * uOpacity * mix(1.0, 1.22, uThemeBlend);

        if (alpha <= 0.003) discard;
        gl_FragColor = vec4(col, clamp(alpha, 0.0, 0.92));
      }
    `,
  });
}

function createFloorReticleShaderMaterial() {
  return new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    side: THREE.DoubleSide,
    blending: THREE.NormalBlending,
    uniforms: {
      uTime: { value: 0 },
      uOpacity: { value: 0 },
      uThemeBlend: { value: 0 },
    },
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      void main() {
        vUv = uv * 2.0 - 1.0;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      uniform float uTime;
      uniform float uOpacity;
      uniform float uThemeBlend;
      varying vec2 vUv;
      void main() {
        if (uOpacity <= 0.002) discard;
        float r = length(vUv);
        if (r > 1.0) discard;
        float ring1 = smoothstep(0.68, 0.73, r) * (1.0 - smoothstep(0.76, 0.81, r));
        float pulseR = fract(r * 1.8 - uTime * 1.8);
        float ping = smoothstep(0.0, 0.15, pulseR) * (1.0 - smoothstep(0.15, 0.48, pulseR)) * (1.0 - r);
        float cross = ((1.0 - smoothstep(0.0, 0.045, abs(vUv.x))) + (1.0 - smoothstep(0.0, 0.045, abs(vUv.y))))
          * step(0.18, r) * step(r, 0.92);
        float dotC = 1.0 - smoothstep(0.0, 0.11, r);

        vec3 cCyan = mix(vec3(0.26, 0.88, 1.24), vec3(0.01, 0.48, 0.78), uThemeBlend);
        vec3 cAmber = mix(vec3(1.30, 0.50, 0.14), vec3(0.86, 0.28, 0.06), uThemeBlend);
        vec3 col = mix(cCyan, cAmber, clamp(dotC + ring1 * 0.5, 0.0, 1.0));
        float alpha = (ring1 * 0.8 + ping * 0.45 + clamp(cross, 0.0, 1.0) * 0.55 + dotC * 0.9) * uOpacity;
        if (alpha <= 0.003) discard;
        gl_FragColor = vec4(col, clamp(alpha, 0.0, 0.9));
      }
    `,
  });
}

/* ---------------- Camera Focus Presets for All 6 Hotspots ---------------- */

const CAMERA_PRESETS = {
  overview: {
    az: 0.56,
    el: 0.27,
    dist: 1.06,
    target: [0.0, 0.085, 0.0],
    lift: 0.0,
  },
  power_link: {
    az: -0.54,
    el: 0.56,
    dist: 0.44,
    target: [0.05, 0.098, -0.045],
    lift: 0.0,
  },
  cam_main: {
    az: 0.44,
    el: 0.17,
    dist: 0.42,
    target: [-0.025, 0.056, 0.155],
    lift: 0.0,
  },
  cam_opt: {
    // Signature under-belly dive: frames OV9281 + VI5300 optics AND vertical ToF laser cone + floor capture grid
    az: 0.38,
    el: -0.10,
    dist: 0.40,
    target: [-0.02, 0.105, 0.010],
    lift: 0.155,
  },
  motors_front: {
    az: 0.76,
    el: 0.32,
    dist: 0.46,
    target: [0.065, 0.078, 0.095],
    lift: 0.0,
  },
  motors_rear: {
    az: 2.36,
    el: 0.34,
    dist: 0.48,
    target: [0.055, 0.076, -0.095],
    lift: 0.0,
  },
  rk3576_core: {
    az: -0.22,
    el: 0.72,
    dist: 0.46,
    target: [-0.045, 0.095, 0.016],
    lift: 0.0,
  },
};

export class DroneScene {
  constructor() {
    this.canvas = null;
    this.renderer = null;
    this.scene = null;
    this.camera = null;
    this.droneModel = null;
    this.droneRig = null;

    this.callbacks = {
      onLanded: null,
      onFrame: null,
      onHotspotHover: null,
      onHotspotClick: null,
    };

    // Studio theme & shell skin state ('tactical' default, 'cyclorama' seamless switch)
    this.theme = 'cyclorama';   /* по умолчанию — светлая студия, не тактический HUD */
    this._themeBlend = 0.0; // 0 = tactical, 1 = cyclorama
    this._themeGoal = 0.0;
    this._activeEnvMode = 'tactical';
    this._envTactical = null;
    this._envCyclorama = null;
    this.shellSkin = null;
    this.showSensorVolumes = typeof location !== 'undefined' && /(?:^|[?&])studio=1(?:&|$)/.test(location.search);

    // Landing timeline (~3.35 s to touchdown + 0.75 s rotor spindown)
    this.timeSec = 0;
    this.landingElapsed = 0;
    this.landingActive = true;
    this.landed = false;
    this._landedNotified = false;

    // Interactive orbit & focus state (with inertial velocity velAz / velEl)
    this.focusedHotspot = null;
    this.hoveredHotspot = null;
    this._raycastHoverId = null;
    this._externalHoverId = null;

    this.orbit = {
      az: 0.44,
      el: 0.24,
      dist: 0.96,
      targetAz: CAMERA_PRESETS.overview.az,
      targetEl: CAMERA_PRESETS.overview.el,
      targetDist: CAMERA_PRESETS.overview.dist,
      velAz: 0.0,
      velEl: 0.0,
    };
    this.camLookTarget = new THREE.Vector3(0, 0.22, 0);
    this.camLookGoal = new THREE.Vector3(...CAMERA_PRESETS.overview.target);
    this.mouseParallax = { x: 0, y: 0, tx: 0, ty: 0 };

    // Live telemetry sync & scroll-explode state
    this.liveSyncEnabled = true;
    this.telemetryAirborne = false;
    this.telemetryArmed = false;
    this.telemetryPos = new THREE.Vector3(0, 0, 0);
    this.telemetryYawRad = 0;
    this.telemetryRollRad = 0;
    this.telemetryPitchRad = 0;
    this.inspectionLift = 0;
    this.explodeProgress = 0;

    // Adaptive Performance Governor & Smart Shadow Sleep state
    this._maxDpr = 1.75;
    this._lowDpr = 1.25;
    this._currentDpr = 1.5;
    this._perfWarmupSec = 0.75;
    this._perfWindowSec = 0;
    this._perfWindowRawMs = 0;
    this._perfWindowFrames = 0;
    this._currentFps = 60;
    this._frameCount = 0;
    this._shadowDirtyFrames = 8;
    this._lastShadowPos = new THREE.Vector3(99, 99, 99);
    this._lastShadowRot = new THREE.Vector3(99, 99, 99);
    this._lastShadowExplode = -1;
    this._lastShadowGimbal = -999;

    // RAF-throttled pointer raycast state
    this._isPointerDown = false;
    this._raycastDirty = false;
    this._pendingPointerX = -999;
    this._pendingPointerY = -999;
    this._pendingPointerOnCanvas = false;

    // Lights & arena references
    this.hemiLight = null;
    this.keyLight = null;
    this.stageSpotLight = null;
    this.rimLight = null;
    this.kickLight = null;
    this.bellyLight = null;
    this.floorMat = null;
    this.spotPoolMesh = null;
    this.padDecalTactical = null;
    this.padDecalCyclorama = null;
    this.cageMat = null;

    // Dynamic stage elements & 3D Camera Scanning FX
    this.contactShadow = null;
    this.downwashMesh = null;
    this.downwashMat = null;
    this.dustPoints = null;
    this.dustPositions = null;
    this.dustSeeds = null;
    this.dustMat = null;

    // OV13B10 (cam_main) 3D holographic laser frustum + traveling scan plane
    this._mainScanProgress = 0;
    this.mainFrustumGroup = null;
    this.mainFrustumScaleGroup = null;
    this.mainFrustumWallMat = null;
    this.mainFrustumWireMat = null;
    this.mainFrustumAccentMat = null;
    this.mainScanSliceMesh = null;
    this.mainScanSliceMat = null;
    this.mainFloorHitMesh = null;
    this.mainFloorHitMat = null;
    this.forwardConeMesh = null;

    // OV9281 + VI5300 (cam_opt) ToF laser cone + floor waste-capture projection grid
    this._optScanProgress = 0;
    this.optTofConeMesh = null;
    this.optTofConeMat = null;
    this.optTofBeamLine = null;
    this.optTofBeamMat = null;
    this.optPyramidLines = null;
    this.optPyramidPosAttr = null;
    this.optPyramidLineMat = null;
    this.optFloorGridMesh = null;
    this.optFloorGridMat = null;

    this.wasteMarkersGroup = null;
    this._wasteMarkerPool = [];

    // Pre-allocated scratch math objects (Zero GC in 120 FPS hot loop)
    this.raycaster = new THREE.Raycaster();
    this.pointerNdc = new THREE.Vector2(-5, -5);
    this._tmpVec3 = new THREE.Vector3();
    this._tmpDroneCenter = new THREE.Vector3();
    this._camRayOrigin = new THREE.Vector3();
    this._camRayDir = new THREE.Vector3(0, 0, 1);
    this._frustumLocalX = new THREE.Vector3();
    this._frustumLocalY = new THREE.Vector3();
    this._frustumBasisMat = new THREE.Matrix4();
    this._bellyOrigin = new THREE.Vector3();
    this._ovWorldPos = new THREE.Vector3();
    this._tofWorldPos = new THREE.Vector3();
    this._fwdHoriz = new THREE.Vector3();
    this._rightHoriz = new THREE.Vector3();
    this._tmpColor = new THREE.Color();

    this._rafId = 0;
    this._lastNow = 0;
  }

  init(canvasEl, callbacks = {}, context = null) {
    this.canvas = canvasEl;
    this.callbacks = { ...this.callbacks, ...callbacks };

    const rawDpr = (typeof window !== 'undefined' && window.devicePixelRatio) || 1;
    this._maxDpr = Math.min(rawDpr, 1.75);
    this._lowDpr = Math.min(this._maxDpr, 1.25);
    this._currentDpr = this._maxDpr;

    const renderer = new THREE.WebGLRenderer({
      canvas: canvasEl,
      context,
      antialias: true,
      alpha: false,
      powerPreference: 'high-performance',
    });
    renderer.setPixelRatio(this._currentDpr);
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer.shadowMap.autoUpdate = false;
    renderer.shadowMap.needsUpdate = true;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer = renderer;

    // Pre-bake dual studio HDRI reflection maps (<3ms total)
    this._envTactical = createStudioEnvironment(renderer, 'tactical');
    this._envCyclorama = createStudioEnvironment(renderer, 'cyclorama');

    const initPal = STUDIO_THEMES[this.theme] || STUDIO_THEMES.tactical;
    this._themeGoal = this.theme === 'cyclorama' ? 1.0 : 0.0;
    this._themeBlend = this._themeGoal;
    this._activeEnvMode = this.theme;

    const scene = new THREE.Scene();
    scene.background = initPal.bg.clone();
    scene.fog = new THREE.FogExp2(initPal.bg.getHex(), initPal.fogDensity);
    scene.environment = this.theme === 'cyclorama' ? this._envCyclorama : this._envTactical;
    renderer.toneMappingExposure = initPal.exposure;
    this.scene = scene;

    const camera = new THREE.PerspectiveCamera(36, 1, 0.03, 40);
    camera.position.set(0.55, 0.36, 0.82);
    this.camera = camera;

    this._buildStudioLights();
    this._buildArenaAndCage();
    this._buildDownwashAndDust();

    // CAD Pioneer Mini 2 Digital Twin
    this.droneRig = new THREE.Group();
    this.droneModel = new PioneerMini2Model();
    this.droneModel.setGimbalAngle(10);
    if (this.shellSkin) {
      this.droneModel?.setShellSkin?.(this.shellSkin);
    }
    this.droneRig.add(this.droneModel.root);
    scene.add(this.droneRig);

    // 3D Laser Scanning Systems for OV13B10 (cam_main) & OV9281 + VI5300 (cam_opt)
    this._buildMainCameraLaserFrustum();
    this._buildBellyOpticalScannerFX();
    this._applyStudioThemeImmediate(this._themeBlend);

    // Optional skip via ?skip=1 for fast automated testing if requested
    if (typeof window !== 'undefined' && /(^|[?&])skip=1/.test(window.location.search)) {
      this._landingStartMs = performance.now() - 5000;
      this.landingElapsed = 5.0;
      this.landingActive = false;
      this.landed = true;
      this._landedNotified = true;
      this.droneModel.setFlightMode('ON_LAND');
      if (typeof document !== 'undefined') document.body.classList.add('skip-intro');
    } else {
      this.replayLanding();
    }

    this.resize();
    this._bindEvents();

    this._lastNow = performance.now();
    const tick = (now) => {
      this._rafId = requestAnimationFrame(tick);
      const rawMs = now - this._lastNow;
      this._lastNow = now;
      const dt = clamp(rawMs / 1000, 0.0005, 0.05);
      this._updatePerformanceGovernor(rawMs, dt);
      this._step(dt);
    };
    this._rafId = requestAnimationFrame(tick);
    return this;
  }

  /* ---------------- Studio Lighting, Dual Cyclorama/Tactical Stage & FX ---------------- */

  _buildStudioLights() {
    const pal = STUDIO_THEMES[this.theme] || STUDIO_THEMES.tactical;

    this.hemiLight = new THREE.HemisphereLight(
      pal.hemiSky.getHex(),
      pal.hemiGround.getHex(),
      pal.hemiIntensity
    );
    this.scene.add(this.hemiLight);

    this.keyLight = new THREE.DirectionalLight(pal.keyColor.getHex(), pal.keyIntensity);
    this.keyLight.position.set(1.38, 2.72, 1.48);
    this.keyLight.castShadow = true;
    this.keyLight.shadow.mapSize.set(2048, 2048);
    this.keyLight.shadow.camera.near = 0.25;
    this.keyLight.shadow.camera.far = 7.5;
    const d = 1.65;
    this.keyLight.shadow.camera.left = -d;
    this.keyLight.shadow.camera.right = d;
    this.keyLight.shadow.camera.top = d;
    this.keyLight.shadow.camera.bottom = -d;
    this.keyLight.shadow.bias = -0.00035;
    this.keyLight.shadow.normalBias = 0.0065;
    this.scene.add(this.keyLight);

    // Overhead studio stage spotlight illuminating the central landing pad & glossy white shell
    this.stageSpotLight = new THREE.SpotLight(
      pal.spotColor.getHex(),
      pal.spotIntensity,
      6.8,
      Math.PI * 0.20,
      0.84,
      1.6
    );
    this.stageSpotLight.position.set(0.0, 2.85, 0.12);
    this.stageSpotLight.target.position.set(0, 0, 0);
    this.stageSpotLight.castShadow = false;
    this.scene.add(this.stageSpotLight);
    this.scene.add(this.stageSpotLight.target);

    // Cool tactical contour rim light
    this.rimLight = new THREE.DirectionalLight(pal.rimColor.getHex(), pal.rimIntensity);
    this.rimLight.position.set(-1.65, 1.15, -1.85);
    this.scene.add(this.rimLight);

    // Warm industrial amber kick light for blades & CNC bevels
    this.kickLight = new THREE.DirectionalLight(pal.kickColor.getHex(), pal.kickIntensity);
    this.kickLight.position.set(1.85, 0.64, -1.22);
    this.scene.add(this.kickLight);

    // Under-belly optical inspection fill light (illuminates OV9281 & VI5300 when levitating)
    this.bellyLight = new THREE.PointLight(0x7dd3fc, 0.58, 1.35, 1.5);
    this.bellyLight.position.set(0, 0.025, 0.03);
    this.scene.add(this.bellyLight);
  }

  _buildArenaAndCage() {
    const pal = STUDIO_THEMES[this.theme] || STUDIO_THEMES.tactical;

    // A plain studio floor keeps the silhouette and contact shadows legible.
    this.floorMat = new THREE.MeshStandardMaterial({
      color: pal.floorColor.clone(),
      roughness: pal.floorRoughness,
      metalness: pal.floorMetalness,
      envMapIntensity: pal.floorEnvIntensity,
    });

    const floor = new THREE.Mesh(new THREE.PlaneGeometry(20, 20), this.floorMat);
    floor.rotation.x = -Math.PI / 2;
    floor.receiveShadow = true;
    this.scene.add(floor);

    // Soft radial studio spotlight pool on the tactical slate floor
    this.spotPoolMesh = new THREE.Mesh(
      new THREE.PlaneGeometry(3.5, 3.5),
      new THREE.MeshBasicMaterial({
        map: createStageSpotlightPoolTexture(),
        transparent: true,
        opacity: pal.spotPoolOpacity,
        depthWrite: false,
      })
    );
    this.spotPoolMesh.rotation.x = -Math.PI / 2;
    this.spotPoolMesh.position.y = 0.0008;
    this.scene.add(this.spotPoolMesh);

    // Dual crossfading 3.0 x 3.0 m Stencil Pad Decals (Silver-on-Slate & Graphite-on-Cyclorama)
    const padGeo = new THREE.PlaneGeometry(3.0, 3.0);
    this.padDecalTactical = new THREE.Mesh(
      padGeo,
      new THREE.MeshBasicMaterial({
        map: createPadDecalTexture(),
        transparent: true,
        opacity: 0.95,
        depthWrite: false,
      })
    );
    this.padDecalTactical.rotation.x = -Math.PI / 2;
    this.padDecalTactical.position.y = 0.0013;
    this.scene.add(this.padDecalTactical);

    this.padDecalCyclorama = new THREE.Mesh(
      padGeo,
      new THREE.MeshBasicMaterial({
        map: createPadDecalTexture(),
        transparent: true,
        opacity: 0.0,
        depthWrite: false,
      })
    );
    this.padDecalCyclorama.rotation.x = -Math.PI / 2;
    this.padDecalCyclorama.position.y = 0.0014;
    this.padDecalCyclorama.visible = false;
    this.scene.add(this.padDecalCyclorama);

    // 3.0 x 3.0 x 2.5 m Protective Net Cage Volume Frame
    const cageGroup = new THREE.Group();
    const half = 1.5;
    const height = 2.5;
    const framePts = [
      -half, 0, -half, -half, height, -half,
      half, 0, -half, half, height, -half,
      half, 0, half, half, height, half,
      -half, 0, half, -half, height, half,
      -half, height, -half, half, height, -half,
      half, height, -half, half, height, half,
      half, height, half, -half, height, half,
      -half, height, half, -half, height, -half,
    ];
    for (let y = 0.5; y < height; y += 0.5) {
      framePts.push(
        -half, y, -half, half, y, -half,
        half, y, -half, half, y, half,
        half, y, half, -half, y, half,
        -half, y, half, -half, y, -half
      );
    }
    const cageGeo = new THREE.BufferGeometry();
    cageGeo.setAttribute('position', new THREE.Float32BufferAttribute(framePts, 3));
    this.cageMat = new THREE.LineBasicMaterial({
      color: pal.cageColor.clone(),
      transparent: true,
      opacity: pal.cageOpacity,
      depthWrite: false,
    });
    cageGroup.add(new THREE.LineSegments(cageGeo, this.cageMat));
    cageGroup.visible = this.showSensorVolumes;
    this.scene.add(cageGroup);

    // Let the aircraft render first. Detailed context is assembled off the
    // critical path and kept subdued while the operator works.
    const addContext = async () => {
      const [{ buildCageWalls }, { buildTrashItems }] = await Promise.all([
        import('./scene_parts/cage.js?v=web-final-3'),
        import('./scene_parts/trash.js?v=web-final-3'),
      ]);
      this.cageWalls = buildCageWalls();
      this.trash = buildTrashItems();
      for (const [group, opacity] of [[this.cageWalls.group, 0.035], [this.trash.group, 0.06]]) {
        const materials = new Set();
        group.traverse((part) => {
          if (!part.isMesh && !part.isLine && !part.isPoints) return;
          for (const material of (Array.isArray(part.material) ? part.material : [part.material])) {
            if (material) materials.add(material);
          }
        });
        for (const material of materials) {
          material.transparent = true;
          material.opacity *= opacity;
          material.depthWrite = false;
          material.needsUpdate = true;
        }
        this.scene.add(group);
      }
    };
    if (typeof requestIdleCallback === 'function') requestIdleCallback(addContext, { timeout: 1800 });
    else setTimeout(addContext, 100);

    // Эффект сканирования: полупрозрачные лучи из камеры при наведении.
    this.scanEffect = buildScanEffect();
    this.scene.add(this.scanEffect.group);

    // Dynamic Contact Shadow directly beneath the drone
    this.contactShadow = new THREE.Mesh(
      new THREE.PlaneGeometry(0.56, 0.56),
      new THREE.MeshBasicMaterial({
        map: createContactShadowTexture(),
        transparent: true,
        opacity: pal.shadowOpacity,
        depthWrite: false,
      })
    );
    this.contactShadow.rotation.x = -Math.PI / 2;
    this.contactShadow.position.y = 0.0030;
    this.scene.add(this.contactShadow);

    // 3D Pinned Waste Markers Group
    this.wasteMarkersGroup = new THREE.Group();
    this.scene.add(this.wasteMarkersGroup);
  }

  _buildDownwashAndDust() {
    this.downwashMat = createDownwashShaderMaterial();
    this.downwashMesh = new THREE.Mesh(new THREE.PlaneGeometry(1.35, 1.35), this.downwashMat);
    this.downwashMesh.rotation.x = -Math.PI / 2;
    this.downwashMesh.position.y = 0.0028;
    this.scene.add(this.downwashMesh);

    const count = 120;
    this.dustPositions = new Float32Array(count * 3);
    this.dustSeeds = new Float32Array(count * 3);
    for (let i = 0; i < count; i++) {
      this.dustSeeds[i * 3] = Math.random() * Math.PI * 2;
      this.dustSeeds[i * 3 + 1] = Math.random();
      this.dustSeeds[i * 3 + 2] = 0.4 + Math.random() * 0.8;
    }
    const pGeo = new THREE.BufferGeometry();
    pGeo.setAttribute('position', new THREE.BufferAttribute(this.dustPositions, 3));
    this.dustMat = new THREE.PointsMaterial({
      color: 0x94a3b8,
      size: 0.007,
      transparent: true,
      opacity: 0.0,
      depthWrite: false,
      blending: THREE.NormalBlending,
    });
    this.dustPoints = new THREE.Points(pGeo, this.dustMat);
    this.scene.add(this.dustPoints);
  }

  _buildMainCameraLaserFrustum() {
    // World-space group aligned each active frame via droneModel.getMainCameraWorldRay()
    this.mainFrustumGroup = new THREE.Group();
    this.mainFrustumGroup.visible = false;
    this.scene.add(this.mainFrustumGroup);

    this.mainFrustumScaleGroup = new THREE.Group();
    this.mainFrustumGroup.add(this.mainFrustumScaleGroup);

    // 4:3 OV13B10 13MP sensor pyramid (normalized depth z = 0..1)
    const hw = 0.35;
    const hh = 0.255;
    const corners = [
      [-hw, hh, 1.0],  // TL
      [hw, hh, 1.0],   // TR
      [hw, -hh, 1.0],  // BR
      [-hw, -hh, 1.0], // BL
    ];

    // 1. Volumetric holographic 4-sided pyramid walls with proper per-face UVs
    const wallPos = [];
    const wallUv = [];
    const wallIdx = [];
    for (let f = 0; f < 4; f++) {
      const c0 = corners[f];
      const c1 = corners[(f + 1) % 4];
      const base = f * 3;
      wallPos.push(0, 0, 0, c0[0], c0[1], c0[2], c1[0], c1[1], c1[2]);
      wallUv.push(0.5, 0.0, 0.0, 1.0, 1.0, 1.0);
      wallIdx.push(base, base + 1, base + 2);
    }
    const wallGeo = new THREE.BufferGeometry();
    wallGeo.setAttribute('position', new THREE.Float32BufferAttribute(wallPos, 3));
    wallGeo.setAttribute('uv', new THREE.Float32BufferAttribute(wallUv, 2));
    wallGeo.setIndex(wallIdx);
    wallGeo.computeVertexNormals();

    this.mainFrustumWallMat = createMainFrustumWallShaderMaterial();
    const wallMesh = new THREE.Mesh(wallGeo, this.mainFrustumWallMat);
    wallMesh.renderOrder = 6;
    this.mainFrustumScaleGroup.add(wallMesh);

    // 2. Crisp CAD laser wireframe rails + mid-range gate + bore-sight axis
    const wirePts = [];
    for (let f = 0; f < 4; f++) {
      const c0 = corners[f];
      const c1 = corners[(f + 1) % 4];
      // Corner ray from OV13B10 objective apex to far corner
      wirePts.push(0, 0, 0, c0[0], c0[1], c0[2]);
      // Far gate perimeter
      wirePts.push(c0[0], c0[1], c0[2], c1[0], c1[1], c1[2]);
      // Mid-range FOV gate at z = 0.52
      wirePts.push(
        c0[0] * 0.52, c0[1] * 0.52, 0.52,
        c1[0] * 0.52, c1[1] * 0.52, 0.52
      );
    }
    // Segmented optical bore-sight centerline
    for (let s = 0.06; s < 0.96; s += 0.12) {
      wirePts.push(0, 0, s, 0, 0, Math.min(1.0, s + 0.065));
    }
    const wireGeo = new THREE.BufferGeometry();
    wireGeo.setAttribute('position', new THREE.Float32BufferAttribute(wirePts, 3));
    this.mainFrustumWireMat = new THREE.LineBasicMaterial({
      color: 0x38bdf8,
      transparent: true,
      opacity: 0.0,
      depthWrite: false,
    });
    const wireMesh = new THREE.LineSegments(wireGeo, this.mainFrustumWireMat);
    wireMesh.renderOrder = 7;
    this.mainFrustumScaleGroup.add(wireMesh);
    this.forwardConeMesh = wireMesh;

    // Corner L-brackets on far FOV frame
    const bkPts = [];
    const bx = hw * 0.24;
    const by = hh * 0.28;
    for (const sx of [-1, 1]) {
      for (const sy of [-1, 1]) {
        const cx = sx * hw;
        const cy = sy * hh;
        bkPts.push(cx, cy, 1.0, cx - sx * bx, cy, 1.0);
        bkPts.push(cx, cy, 1.0, cx, cy - sy * by, 1.0);
      }
    }
    const bkGeo = new THREE.BufferGeometry();
    bkGeo.setAttribute('position', new THREE.Float32BufferAttribute(bkPts, 3));
    this.mainFrustumAccentMat = new THREE.LineBasicMaterial({
      color: 0xf59e0b,
      transparent: true,
      opacity: 0.0,
      depthWrite: false,
    });
    const bkLines = new THREE.LineSegments(bkGeo, this.mainFrustumAccentMat);
    bkLines.renderOrder = 8;
    this.mainFrustumScaleGroup.add(bkLines);

    // 3. Physical 3D Traveling Scan Plane gliding along optical ray
    this.mainScanSliceMat = createMainScanSliceShaderMaterial();
    this.mainScanSliceMesh = new THREE.Mesh(
      new THREE.PlaneGeometry(hw * 2, hh * 2),
      this.mainScanSliceMat
    );
    this.mainScanSliceMesh.renderOrder = 9;
    this.mainFrustumScaleGroup.add(this.mainScanSliceMesh);

    // 4. Floor intersection target lock reticle (when gimbal pitches downward onto pad)
    this.mainFloorHitMat = createFloorReticleShaderMaterial();
    this.mainFloorHitMesh = new THREE.Mesh(
      new THREE.PlaneGeometry(0.24, 0.24),
      this.mainFloorHitMat
    );
    this.mainFloorHitMesh.rotation.x = -Math.PI / 2;
    this.mainFloorHitMesh.position.y = 0.0038;
    this.mainFloorHitMesh.visible = false;
    this.mainFloorHitMesh.renderOrder = 5;
    this.scene.add(this.mainFloorHitMesh);
  }

  _buildBellyOpticalScannerFX() {
    // 1. VI5300 Class-1 Laser ToF Rangefinder Volumetric Cone (unit height 1.0 centered at Y=0)
    const coneGeo = new THREE.CylinderGeometry(0.0055, 0.088, 1.0, 32, 1, true);
    this.optTofConeMat = createOptTofConeShaderMaterial();
    this.optTofConeMesh = new THREE.Mesh(coneGeo, this.optTofConeMat);
    this.optTofConeMesh.visible = false;
    this.optTofConeMesh.renderOrder = 6;
    this.scene.add(this.optTofConeMesh);

    // Coaxial laser rangefinder core beam line
    const coreGeo = new THREE.BufferGeometry();
    coreGeo.setAttribute(
      'position',
      new THREE.Float32BufferAttribute([0, -0.5, 0, 0, 0.5, 0], 3)
    );
    this.optTofBeamMat = new THREE.LineBasicMaterial({
      color: 0xf59e0b,
      transparent: true,
      opacity: 0.0,
      depthWrite: false,
    });
    this.optTofBeamLine = new THREE.LineSegments(coreGeo, this.optTofBeamMat);
    this.optTofBeamLine.visible = false;
    this.optTofBeamLine.renderOrder = 8;
    this.scene.add(this.optTofBeamLine);

    // 2. OV9281 (-90° Global Shutter) 4 Corner Projection Rays to Floor Capture Grid
    const pyrArr = new Float32Array(8 * 3);
    const pyrGeo = new THREE.BufferGeometry();
    this.optPyramidPosAttr = new THREE.BufferAttribute(pyrArr, 3);
    pyrGeo.setAttribute('position', this.optPyramidPosAttr);
    this.optPyramidLineMat = new THREE.LineBasicMaterial({
      color: 0x38bdf8,
      transparent: true,
      opacity: 0.0,
      depthWrite: false,
    });
    this.optPyramidLines = new THREE.LineSegments(pyrGeo, this.optPyramidLineMat);
    this.optPyramidLines.frustumCulled = false;
    this.optPyramidLines.visible = false;
    this.optPyramidLines.renderOrder = 7;
    this.scene.add(this.optPyramidLines);

    // 3. Projected Floor Waste-Capture Matrix Grid (8x8 NPU grid + orthogonal sweeps + ToF pings)
    this.optFloorGridMat = createOptFloorGridShaderMaterial();
    this.optFloorGridMesh = new THREE.Mesh(
      new THREE.PlaneGeometry(1.0, 1.0),
      this.optFloorGridMat
    );
    this.optFloorGridMesh.rotation.x = -Math.PI / 2;
    this.optFloorGridMesh.position.y = 0.0034;
    this.optFloorGridMesh.visible = false;
    this.optFloorGridMesh.renderOrder = 5;
    this.scene.add(this.optFloorGridMesh);

    // Оранжевые метки «отсканированного мусора» — точно на 3D-моделях предметов.
    // В шейдере p.y соответствует мировой оси -Z, поэтому Z меняет знак.
    if (this.trash && this.optFloorGridMat.uniforms.uTrash) {
      const n = Math.min(this.trash.items.length, 12);
      for (let i = 0; i < n; i++) {
        const it = this.trash.items[i];
        this.optFloorGridMat.uniforms.uTrash.value[i].set(it.x / 1.5, -it.z / 1.5);
      }
      this.optFloorGridMat.uniforms.uTrashCount.value = n;
    }
  }

  /* ---------------- Public Choreography, Theme & Skin Control API ---------------- */

  setTheme(theme) {
    const raw = String(theme || '').toLowerCase().trim();
    const normalized = (raw === 'cyclorama' || raw === 'light') ? 'cyclorama' : 'tactical';
    this.theme = normalized;
    this._themeGoal = normalized === 'cyclorama' ? 1.0 : 0.0;
    if (typeof document !== 'undefined' && document.documentElement) {
      document.documentElement.dataset.sceneTheme = normalized;
    }
    this._markShadowDirty(10);
    return this.theme;
  }

  getTheme() {
    return this.theme;
  }

  setShellSkin(skin) {
    this.shellSkin = skin;
    this.droneModel?.setShellSkin?.(skin);
    this._markShadowDirty(8);
    return skin;
  }

  replayLanding() {
    this._landingStartMs = performance.now();
    this.landingElapsed = 0;
    this.landingActive = true;
    this.landed = false;
    this._landedNotified = false;
    this.focusedHotspot = null;
    this.orbit.az = 0.34;
    this.orbit.el = 0.22;
    this.orbit.dist = 1.02;
    this.orbit.velAz = 0.0;
    this.orbit.velEl = 0.0;
    this.orbit.targetAz = CAMERA_PRESETS.overview.az;
    this.orbit.targetEl = CAMERA_PRESETS.overview.el;
    this.orbit.targetDist = CAMERA_PRESETS.overview.dist;
    this.camLookGoal.set(...CAMERA_PRESETS.overview.target);
    if (this.droneModel) {
      this.droneModel.setFlightMode('IN_SKY');
      this.droneModel.setSpringCompression(0);
    }
    this._markShadowDirty(10);
  }

  focusHotspot(idOrNull) {
    const key = idOrNull && CAMERA_PRESETS[idOrNull] ? idOrNull : null;
    this.focusedHotspot = key;
    this.frameCameraForViewport();
    const preset = CAMERA_PRESETS[key || 'overview'];
    this.orbit.velAz = 0.0;
    this.orbit.velEl = 0.0;
    this.orbit.targetAz = nearestAngle(this.orbit.az, preset.az);
    this.orbit.targetEl = preset.el;
    // Keep the whole aircraft readable next to the task sheet. A close-up
    // makes the safety cage and controls disappear behind the panel.
    this.orbit.targetDist = key ? Math.max(0.9, preset.dist) : preset.dist;
    const sideShift = key && window.innerWidth > 700 ? 0.1 : 0;
    this.camLookGoal.set(
      CAMERA_PRESETS.overview.target[0] + Math.cos(preset.az) * sideShift,
      CAMERA_PRESETS.overview.target[1],
      CAMERA_PRESETS.overview.target[2] - Math.sin(preset.az) * sideShift,
    );
    if (this.droneModel) {
      this.droneModel.setHotspotState(null, null);
    }
    this._markShadowDirty(6);
  }

  setHoveredHotspot(idOrNull) {
    this._externalHoverId = idOrNull || null;
    const next = this._externalHoverId || this._raycastHoverId || null;
    if (next !== this.hoveredHotspot) {
      this.hoveredHotspot = next;
      if (this.droneModel) {
        this.droneModel.setHotspotState(null, null);
      }
      this._markShadowDirty(4);
    }
  }

  setGimbalAngle(deg) {
    if (this.droneModel) {
      this.droneModel.setGimbalAngle(deg);
      this._markShadowDirty(6);
    }
  }

  setLedColor(r, g, b) {
    if (this.droneModel) {
      this.droneModel.setLedColor(r, g, b);
    }
  }

  setLiveSync(enabled) {
    this.liveSyncEnabled = Boolean(enabled);
    this._markShadowDirty(4);
  }

  syncTelemetry(storeState) {
    if (!storeState) return;
    const d = storeState.drone;
    const v = storeState.vision;

    if (d) {
      if (typeof d.gimbal_deg === 'number' && Number.isFinite(d.gimbal_deg)) {
        this.setGimbalAngle(d.gimbal_deg);
      }
      const fs = String(d.fly_state || 'ON_LAND').toUpperCase();
      this.telemetryAirborne = this.liveSyncEnabled && (fs === 'IN_SKY' || fs === 'TAKING_OFF' || fs === 'LANDING' || Boolean(d.mission_active));
      this.telemetryArmed = this.liveSyncEnabled && (fs === 'ARMED' || this.telemetryAirborne);

      if (this.droneModel) {
        this.droneModel.setFlightMode(this.telemetryAirborne ? 'IN_SKY' : (this.telemetryArmed ? 'ARMED' : 'ON_LAND'));
      }

      if (Array.isArray(d.nose_position) && d.nose_position.length >= 3) {
        const fwd = clamp(Number(d.nose_position[0]) || 0, -1.35, 1.35);
        const right = clamp(Number(d.nose_position[1]) || 0, -1.35, 1.35);
        const alt = clamp(Number(d.nose_position[2]) || 0, 0, 2.25);
        this.telemetryPos.set(-right * 0.88, alt * 0.80, fwd * 0.88);
      } else if (typeof d.dist_m === 'number' && this.telemetryAirborne) {
        this.telemetryPos.set(0, clamp(d.dist_m, 0, 2.2) * 0.80, 0);
      } else if (!this.telemetryAirborne) {
        this.telemetryPos.set(0, 0, 0);
      }

      const relYaw = Number.isFinite(Number(d.rel_heading_deg))
        ? Number(d.rel_heading_deg)
        : (Number(d.yaw_deg) || 0) - (Number(d.yaw0_deg) || 0);
      this.telemetryYawRad = THREE.MathUtils.degToRad(relYaw);

      if (Array.isArray(d.orientation) && d.orientation.length >= 2) {
        this.telemetryRollRad = THREE.MathUtils.degToRad(clamp(Number(d.orientation[0]) || 0, -25, 25));
        this.telemetryPitchRad = THREE.MathUtils.degToRad(clamp(Number(d.orientation[1]) || 0, -25, 25));
      } else {
        this.telemetryRollRad = 0;
        this.telemetryPitchRad = 0;
      }
    } else {
      this.telemetryAirborne = false;
      this.telemetryArmed = false;
      this.telemetryPos.set(0, 0, 0);
    }

    const items = (v && Array.isArray(v.live_map_items)) ? v.live_map_items : [];
    this._sync3dWasteMarkers(items);
  }

  _sync3dWasteMarkers(items) {
    if (!this.wasteMarkersGroup) return;
    // Показываем тонкие технические уголки точек только при открытой «Карте» или в полёте,
    // чтобы на главном экране вокруг дрона лежали чистые 3D-модели мусора без цветных мишеней.
    const showPins = this.focusedHotspot === 'rk3576_core' || this.telemetryAirborne;
    this.wasteMarkersGroup.visible = showPins;
    const maxCount = Math.min(items.length, 40);
    while (this._wasteMarkerPool.length < maxCount) {
      const s = 0.042;
      const b = 0.018;
      const pts = [];
      for (const sx of [-1, 1]) {
        for (const sz of [-1, 1]) {
          pts.push(sx * s, 0, sz * s, sx * (s - b), 0, sz * s);
          pts.push(sx * s, 0, sz * s, sx * s, 0, sz * (s - b));
        }
      }
      const geo = new THREE.BufferGeometry();
      geo.setAttribute('position', new THREE.Float32BufferAttribute(pts, 3));
      const frame = new THREE.LineSegments(
        geo,
        new THREE.LineBasicMaterial({
          color: 0xe05a1e,
          transparent: true,
          opacity: 0.72,
          depthWrite: false,
        })
      );
      this.wasteMarkersGroup.add(frame);
      this._wasteMarkerPool.push(frame);
    }
    for (let i = 0; i < this._wasteMarkerPool.length; i++) {
      const marker = this._wasteMarkerPool[i];
      if (i < maxCount) {
        const it = items[i];
        const fwd = Number(it.fwd_m ?? it.y_m ?? 0) || 0;
        const right = Number(it.right_m ?? it.x_m ?? 0) || 0;
        marker.visible = showPins;
        marker.position.set(
          clamp(-right * 0.88, -1.42, 1.42),
          0.0046,
          clamp(fwd * 0.88, -1.42, 1.42)
        );
      } else {
        marker.visible = false;
      }
    }
  }

  setScrollExplode(progress01) {
    const p = clamp01(Number(progress01) || 0);
    if (Math.abs(p - this.explodeProgress) > 1e-5) {
      this.explodeProgress = p;
      if (this.droneModel) {
        this.droneModel.setExplodeFactor(p);
      }
      this._markShadowDirty(3);
    }
  }

  /* ---------------- Adaptive Performance Governor & Shadow Sleep ---------------- */

  _markShadowDirty(frames = 3) {
    if (frames > this._shadowDirtyFrames) {
      this._shadowDirtyFrames = frames;
    }
  }

  _updatePerformanceGovernor(rawMs, dt) {
    if (!this.renderer) return;
    if (typeof document !== 'undefined' && document.hidden) return;
    if (rawMs <= 0 || rawMs > 250) return;

    if (this._perfWarmupSec > 0) {
      this._perfWarmupSec -= dt;
      return;
    }

    this._perfWindowSec += dt;
    this._perfWindowRawMs += rawMs;
    this._perfWindowFrames += 1;

    if (this._perfWindowSec >= 1.5 && this._perfWindowFrames >= 12) {
      const avgFrameMs = this._perfWindowRawMs / this._perfWindowFrames;
      this._currentFps = Math.round(1000 / Math.max(1, avgFrameMs));

      if (avgFrameMs > 24.0 && this._currentDpr > this._lowDpr + 0.01) {
        this._currentDpr = this._lowDpr;
        this.renderer.setPixelRatio(this._currentDpr);
        this.resize();
        this._markShadowDirty(4);
      }

      this._perfWindowSec = 0;
      this._perfWindowRawMs = 0;
      this._perfWindowFrames = 0;
    }
  }

  _evaluateShadowUpdate(rpmNorm) {
    if (!this.renderer) return;

    const pos = this.droneRig.position;
    const rot = this.droneRig.rotation;
    const posMoved = pos.distanceToSquared(this._lastShadowPos) > 1e-7;
    const rotMoved =
      Math.abs(rot.x - this._lastShadowRot.x) +
      Math.abs(rot.y - this._lastShadowRot.y) +
      Math.abs(rot.z - this._lastShadowRot.z) > 3e-4;
    const explodeMoved = Math.abs(this.explodeProgress - this._lastShadowExplode) > 1e-4;
    const gimbalNow = this.droneModel ? this.droneModel.gimbalDeg : 10;
    const gimbalMoved = Math.abs(gimbalNow - this._lastShadowGimbal) > 0.08;
    const themeMoving = Math.abs(this._themeGoal - this._themeBlend) > 0.002;
    const rotorsSpinning = rpmNorm > 0.004;

    let shouldUpdate = false;
    if (
      this.landingActive ||
      this.telemetryAirborne ||
      rotorsSpinning ||
      posMoved ||
      rotMoved ||
      explodeMoved ||
      gimbalMoved ||
      themeMoving ||
      this._shadowDirtyFrames > 0
    ) {
      shouldUpdate = true;
      if (this._shadowDirtyFrames > 0) this._shadowDirtyFrames -= 1;
    } else if (this._frameCount % 60 === 0) {
      // Periodic low-cost idle refresh in case async textures/skin settled
      shouldUpdate = true;
    }

    if (shouldUpdate) {
      this.renderer.shadowMap.needsUpdate = true;
      this._lastShadowPos.copy(pos);
      this._lastShadowRot.set(rot.x, rot.y, rot.z);
      this._lastShadowExplode = this.explodeProgress;
      this._lastShadowGimbal = gimbalNow;
    }
  }

  /* ---------------- Seamless Studio Theme Interpolation ---------------- */

  _applyStudioThemeImmediate(b) {
    const tac = STUDIO_THEMES.tactical;
    const cyc = STUDIO_THEMES.cyclorama;

    this._tmpColor.copy(tac.bg).lerp(cyc.bg, b);
    this.scene.background.copy(this._tmpColor);
    this.scene.fog.color.copy(this._tmpColor);
    this.scene.fog.density = lerp(tac.fogDensity, cyc.fogDensity, b);
    this.renderer.toneMappingExposure = lerp(tac.exposure, cyc.exposure, b);

    const wantMode = b >= 0.5 ? 'cyclorama' : 'tactical';
    if (this._activeEnvMode !== wantMode) {
      this._activeEnvMode = wantMode;
      this.scene.environment = wantMode === 'cyclorama' ? this._envCyclorama : this._envTactical;
    }

    if (this.floorMat) {
      this.floorMat.color.copy(tac.floorColor).lerp(cyc.floorColor, b);
      this.floorMat.roughness = lerp(tac.floorRoughness, cyc.floorRoughness, b);
      this.floorMat.metalness = lerp(tac.floorMetalness, cyc.floorMetalness, b);
      this.floorMat.envMapIntensity = lerp(tac.floorEnvIntensity, cyc.floorEnvIntensity, b);
    }

    if (this.spotPoolMesh) {
      const poolOp = lerp(tac.spotPoolOpacity, cyc.spotPoolOpacity, b);
      this.spotPoolMesh.visible = poolOp > 0.005;
      this.spotPoolMesh.material.opacity = poolOp;
    }

    if (this.padDecalTactical && this.padDecalCyclorama) {
      this.padDecalTactical.visible = false;
      this.padDecalCyclorama.visible = false;
    }

    if (this.hemiLight) {
      this.hemiLight.color.copy(tac.hemiSky).lerp(cyc.hemiSky, b);
      this.hemiLight.groundColor.copy(tac.hemiGround).lerp(cyc.hemiGround, b);
      this.hemiLight.intensity = lerp(tac.hemiIntensity, cyc.hemiIntensity, b);
    }
    if (this.keyLight) {
      this.keyLight.color.copy(tac.keyColor).lerp(cyc.keyColor, b);
      this.keyLight.intensity = lerp(tac.keyIntensity, cyc.keyIntensity, b);
    }
    if (this.stageSpotLight) {
      this.stageSpotLight.color.copy(tac.spotColor).lerp(cyc.spotColor, b);
      this.stageSpotLight.intensity = lerp(tac.spotIntensity, cyc.spotIntensity, b);
    }
    if (this.rimLight) {
      this.rimLight.color.copy(tac.rimColor).lerp(cyc.rimColor, b);
      this.rimLight.intensity = lerp(tac.rimIntensity, cyc.rimIntensity, b);
    }
    if (this.kickLight) {
      this.kickLight.color.copy(tac.kickColor).lerp(cyc.kickColor, b);
      this.kickLight.intensity = lerp(tac.kickIntensity, cyc.kickIntensity, b);
    }
    if (this.cageMat) {
      this.cageMat.color.copy(tac.cageColor).lerp(cyc.cageColor, b);
      this.cageMat.opacity = lerp(tac.cageOpacity, cyc.cageOpacity, b);
    }
    if (this.dustMat) {
      this.dustMat.color.copy(tac.dustColor).lerp(cyc.dustColor, b);
    }

    // Sync shader theme uniforms & wire line palettes
    if (this.downwashMat) this.downwashMat.uniforms.uThemeBlend.value = b;
    if (this.mainFrustumWallMat) this.mainFrustumWallMat.uniforms.uThemeBlend.value = b;
    if (this.mainScanSliceMat) this.mainScanSliceMat.uniforms.uThemeBlend.value = b;
    if (this.mainFloorHitMat) this.mainFloorHitMat.uniforms.uThemeBlend.value = b;
    if (this.optTofConeMat) this.optTofConeMat.uniforms.uThemeBlend.value = b;
    if (this.optFloorGridMat) this.optFloorGridMat.uniforms.uThemeBlend.value = b;

    if (this.mainFrustumWireMat) this.mainFrustumWireMat.color.copy(tac.wireCyan).lerp(cyc.wireCyan, b);
    if (this.mainFrustumAccentMat) this.mainFrustumAccentMat.color.copy(tac.wireAmber).lerp(cyc.wireAmber, b);
    if (this.optPyramidLineMat) this.optPyramidLineMat.color.copy(tac.wireCyan).lerp(cyc.wireCyan, b);
    if (this.optTofBeamMat) this.optTofBeamMat.color.copy(tac.wireAmber).lerp(cyc.wireAmber, b);
  }

  /* ---------------- Main Frame Loop & Kinematics ---------------- */

  _step(dt) {
    this._frameCount += 1;
    this.timeSec += dt;

    // 1. RAF-throttled pointer raycast (at most once per rendered frame!)
    if (this._raycastDirty) {
      this._raycastDirty = false;
      this._processPendingRaycast();
    }

    // 2. Smooth theme blend transition
    if (Math.abs(this._themeGoal - this._themeBlend) > 0.0005) {
      this._themeBlend = damp(this._themeBlend, this._themeGoal, 10.5, dt);
      if (Math.abs(this._themeGoal - this._themeBlend) <= 0.0005) {
        this._themeBlend = this._themeGoal;
      }
      this._applyStudioThemeImmediate(this._themeBlend);
    }

    let posX = this.droneRig.position.x;
    let posY = this.droneRig.position.y;
    let posZ = this.droneRig.position.z;
    let rotX = this.droneRig.rotation.x;
    let rotY = this.droneRig.rotation.y;
    let rotZ = this.droneRig.rotation.z;
    let rpmNorm = this.droneModel ? this.droneModel.rpmNorm : 0;
    let springComp = 0.12;
    let landingProgress = 1.0;

    if (this.landingActive) {
      this.landingElapsed = Math.max(0, (performance.now() - (this._landingStartMs || performance.now())) / 1000);
      const t = this.landingElapsed;
      landingProgress = clamp01(t / 3.25);

      if (t < 1.65) {
        // Stage 1: Controlled descent from ceiling to 0.55 m hover stage (Y: 1.32 -> 0.25)
        const u = easeOutCubic(t / 1.65);
        posY = lerp(1.32, 0.25, u);
        const sway = 1 - u * 0.72;
        posX = Math.sin(t * 1.9) * 0.022 * sway;
        posZ = Math.cos(t * 1.5) * 0.018 * sway;
        rotZ = -Math.cos(t * 1.9) * 0.038 * sway;
        rotX = Math.sin(t * 1.6) * 0.032 * sway;
        rotY = 0;
        rpmNorm = 0.96;
        springComp = 0.0;
        this.droneModel.setFlightMode('IN_SKY');
      } else if (t < 2.28) {
        // Stage 2: V3 Soft-Land micro-hover & attitude leveling at 0.55 m
        const u = easeInOutCubic((t - 1.65) / 0.63);
        posY = lerp(0.25, 0.225, u) + Math.sin(t * 5.0) * 0.003 * (1 - u);
        posX = lerp(Math.sin(1.65 * 1.9) * 0.006, 0, u);
        posZ = lerp(Math.cos(1.65 * 1.5) * 0.005, 0, u);
        rotZ = lerp(-0.01, 0, u);
        rotX = lerp(0.01, 0, u);
        rotY = 0;
        rpmNorm = lerp(0.95, 0.88, u);
        springComp = 0.0;
      } else if (t < 2.98) {
        // Stage 3: Final cushioned touchdown (Y: 0.225 -> 0.000)
        const u = easeInOutCubic((t - 2.28) / 0.70);
        posX = 0;
        posZ = 0;
        posY = lerp(0.225, 0.0, u);
        rotX = 0;
        rotY = 0;
        rotZ = 0;
        rpmNorm = lerp(0.88, 0.76, u);
        springComp = smoothstep(0.82, 1.0, u) * 0.52;
      } else {
        // Touchdown spring damper settle & inertial rotor spindown
        const s = t - 2.98;
        posX = 0;
        posY = 0.0;
        posZ = 0;
        rotX = 0;
        rotY = 0;
        rotZ = 0;
        springComp = 0.12 + 0.44 * Math.exp(-6.5 * s) * Math.cos(s * 21.0);
        rpmNorm = Math.max(0, 0.76 * Math.pow(Math.max(0, 1 - s / 1.05), 2.1));

        if (!this.landed && s >= 0.16) {
          this.landed = true;
          this.droneModel.setFlightMode('ON_LAND');
          if (!this._landedNotified) {
            this._landedNotified = true;
            if (typeof this.callbacks.onLanded === 'function') {
              this.callbacks.onLanded();
            }
          }
        }
        if (s >= 1.15) {
          this.landingActive = false;
          rpmNorm = 0;
          springComp = 0.12;
        }
      }
    } else {
      // Post-landing interactive / live telemetry / magnetic cushion / exploded mode
      const preset = CAMERA_PRESETS[this.focusedHotspot || 'overview'];
      const isOptHovered = this.hoveredHotspot === 'cam_opt';
      const isOptFocused = this.focusedHotspot === 'cam_opt';
      const hoverOptLift = isOptFocused ? (preset.lift || 0.155) : (isOptHovered ? 0.142 : (preset.lift || 0));
      const wantLift = (!this.telemetryAirborne && this.explodeProgress < 0.05) ? hoverOptLift : 0;
      const explodeLift = this.explodeProgress * 0.16;
      const targetLift = Math.max(wantLift, explodeLift);

      this.inspectionLift = damp(this.inspectionLift, targetLift, 7.5, dt);
      const magBreathing = (isOptHovered || isOptFocused) && !this.telemetryAirborne
        ? Math.sin(this.timeSec * 3.6) * 0.0032 * clamp01(this.inspectionLift / 0.12)
        : 0;

      if (this.telemetryAirborne) {
        posX = damp(this.droneRig.position.x, this.telemetryPos.x, 6.5, dt);
        posY = damp(this.droneRig.position.y, Math.max(0.08, this.telemetryPos.y) + Math.sin(this.timeSec * 3.1) * 0.003, 6.5, dt);
        posZ = damp(this.droneRig.position.z, this.telemetryPos.z, 6.5, dt);
        rotY = damp(this.droneRig.rotation.y, nearestAngle(this.droneRig.rotation.y, this.telemetryYawRad), 6.5, dt);
        rotZ = damp(this.droneRig.rotation.z, -this.telemetryRollRad, 8.5, dt);
        rotX = damp(this.droneRig.rotation.x, this.telemetryPitchRad, 8.5, dt);
        rpmNorm = damp(this.droneModel.rpmNorm, 0.94, 5.5, dt);
        springComp = 0.0;
      } else if (this.telemetryArmed) {
        posX = damp(this.droneRig.position.x, 0, 7.5, dt);
        posY = damp(this.droneRig.position.y, this.inspectionLift + magBreathing, 8.0, dt);
        posZ = damp(this.droneRig.position.z, 0, 7.5, dt);
        rpmNorm = damp(this.droneModel.rpmNorm, 0.52, 4.5, dt);
        springComp = posY > 0.01 ? 0.0 : 0.12;
      } else {
        posX = damp(this.droneRig.position.x, 0, 8.0, dt);
        posY = damp(this.droneRig.position.y, this.inspectionLift + magBreathing, 8.2, dt);
        posZ = damp(this.droneRig.position.z, 0, 8.0, dt);
        rotY = damp(this.droneRig.rotation.y, this.explodeProgress * 0.55, 5.5, dt);
        rotX = damp(this.droneRig.rotation.x, 0, 8.0, dt);
        rotZ = damp(this.droneRig.rotation.z, 0, 8.0, dt);
        rpmNorm = damp(this.droneModel.rpmNorm, 0.0, 4.0, dt);
        if (rpmNorm < 0.001) rpmNorm = 0;
        springComp = posY > 0.008 ? 0.0 : 0.12;
      }
    }

    this.droneRig.position.set(posX, posY, posZ);
    this.droneRig.rotation.set(rotX, rotY, rotZ);
    this.droneModel.setSpringCompression(springComp);
    this.droneModel.update(dt, this.timeSec, rpmNorm);

    // Update world matrices once before reading exact sensor rays & anchors
    this.droneRig.updateMatrixWorld(true);

    // 3. Update 3D Camera Scanning FX (OV13B10 Frustum & OV9281/VI5300 Nadir Laser Cone + Grid)
    this._updateMainCameraLaserFrustum(dt);
    this._updateBellyOpticalScannerFX(dt);
    this._updateScanEffect(dt);

    // Under-belly inspection fill light tracks drone & boosts during cam_opt hover/focus
    if (this.bellyLight) {
      this.bellyLight.position.set(posX, Math.max(0.02, posY * 0.55 + 0.018), posZ + 0.02);
      const targetBellyInt = 0.55 + this._optScanProgress * 1.15;
      this.bellyLight.intensity = damp(this.bellyLight.intensity, targetBellyInt, 8.0, dt);
    }

    // 4. Contact shadow tightening as altitude -> 0 (theme-calibrated opacity)
    if (this.contactShadow) {
      this.contactShadow.position.x = posX;
      this.contactShadow.position.z = posZ;
      const altFactor = clamp01(posY / 1.35);
      const sScale = lerp(0.84, 1.68, altFactor);
      this.contactShadow.scale.set(sScale, sScale, 1);
      const baseShadowOp = lerp(
        STUDIO_THEMES.tactical.shadowOpacity,
        STUDIO_THEMES.cyclorama.shadowOpacity,
        this._themeBlend
      );
      this.contactShadow.material.opacity = lerp(baseShadowOp, baseShadowOp * 0.24, altFactor);
    }

    // 5. Downwash shockwave ring (plus subtle magnetic cushion pulse during cam_opt levitation)
    const cushionWash = this._optScanProgress * 0.32;
    const washStrength = Math.max(
      rpmNorm * (1.0 - smoothstep(0.05, 1.25, posY)),
      cushionWash
    );
    if (this.downwashMat && this.downwashMesh) {
      this.downwashMesh.position.x = posX;
      this.downwashMesh.position.z = posZ;
      this.downwashMesh.visible = washStrength > 0.002;
      if (this.downwashMesh.visible) {
        this.downwashMat.uniforms.uTime.value = this.timeSec;
        this.downwashMat.uniforms.uIntensity.value = washStrength;
        this.downwashMat.uniforms.uRadius.value = lerp(0.45, 0.85, clamp01(posY * 1.4));
      }
    }
    this._updateDustParticles(dt, posX, posZ, rpmNorm * (1.0 - smoothstep(0.05, 1.25, posY)));

    // 6. Frame-rate-independent damped camera orbit + inertia + parallax
    this._updateCamera(dt);

    // 7. Smart Shadow Map Sleep Governor
    this._evaluateShadowUpdate(rpmNorm);

    // 8. Render scene
    this.renderer.render(this.scene, this.camera);

    // 9. Project all 6 3D hotspot anchors into CSS viewport coordinates
    if (typeof this.callbacks.onFrame === 'function') {
      const projected = this._projectHotspots();
      this.callbacks.onFrame(projected, {
        landed: this.landed,
        landingProgress,
        airborne: this.telemetryAirborne,
        altitudeM: Number((posY / 0.42).toFixed(2)),
        gimbalDeg: Math.round(this.droneModel.gimbalDeg),
        rpmNorm: Number(rpmNorm.toFixed(3)),
        focusedHotspot: this.focusedHotspot,
        explodeProgress: this.explodeProgress,
        theme: this.theme,
        fps: this._currentFps,
      });
    }
  }

  /* Чистые оптические пирамиды сканирования для курсовой (cam_main) и нижней (cam_opt) камер */
  _updateScanEffect(dt) {
    const fx = this.scanEffect;
    if (!fx || !this.droneModel || this.landingActive) {
      if (fx) fx.setMode(null);
      return;
    }
    const hovered = this.hoveredHotspot;
    const focused = this.focusedHotspot;
    let mode = null;
    let intensity = 1.0;

    if (hovered === 'cam_main') {
      mode = 'main';
      intensity = 1.0;
    } else if (hovered === 'cam_opt') {
      mode = 'opt';
      intensity = 1.0;
    } else if (focused === 'cam_main') {
      mode = 'main';
      intensity = 0.84;
    } else if (focused === 'cam_opt') {
      mode = 'opt';
      intensity = 0.90;
    } else if (this.telemetryAirborne) {
      mode = 'main';
      intensity = 0.62;
    }

    fx.setMode(mode);
    fx.setIntensity(intensity);

    const mainOrigin = this._scanMainOrigin || (this._scanMainOrigin = new THREE.Vector3());
    const mainDir = this._scanMainDir || (this._scanMainDir = new THREE.Vector3(0, 0, 1));
    const optOrigin = this._scanOptOrigin || (this._scanOptOrigin = new THREE.Vector3());

    this.droneModel.getMainCameraWorldRay(mainOrigin, mainDir);
    this.droneModel.getBellyOpticsWorldPos(optOrigin);

    fx.update(
      dt,
      mainOrigin,
      mainDir,
      optOrigin,
      this.droneRig.quaternion,
      this.droneRig.rotation.y,
      this.trash ? this.trash.items : null
    );
  }

  _updateMainCameraLaserFrustum(dt) {
    if (!this.mainFrustumGroup || !this.droneModel) return;

    const isDirectCamMain = this.focusedHotspot === 'cam_main';
    const wantScan = this.showSensorVolumes && !this.landingActive && (isDirectCamMain || this.telemetryAirborne);
    const targetProgress = wantScan ? (isDirectCamMain ? 1.0 : 0.62) : 0.0;

    this._mainScanProgress = damp(
      this._mainScanProgress,
      targetProgress,
      wantScan ? 11.0 : 9.0,
      dt
    );

    if (this._mainScanProgress <= 0.004) {
      this.mainFrustumGroup.visible = false;
      if (this.mainFloorHitMesh) this.mainFloorHitMesh.visible = false;
      return;
    }

    this.mainFrustumGroup.visible = true;

    // Exact world origin & optical ray from OV13B10 servo gimbal
    if (typeof this.droneModel.getMainCameraWorldRay === 'function') {
      this.droneModel.getMainCameraWorldRay(this._camRayOrigin, this._camRayDir);
    } else {
      this._camRayOrigin.copy(this.droneRig.position).add(this._tmpVec3.set(0, 0.056, 0.145));
      this._camRayDir.set(0, 0, 1).applyQuaternion(this.droneRig.quaternion).normalize();
    }

    this.mainFrustumGroup.position.copy(this._camRayOrigin);

    // Gimbal-lock-free orthonormal basis keeping sensor horizon aligned with drone roll/yaw
    this._frustumLocalX.set(1, 0, 0).applyQuaternion(this.droneRig.quaternion);
    this._frustumLocalX.addScaledVector(this._camRayDir, -this._frustumLocalX.dot(this._camRayDir));
    if (this._frustumLocalX.lengthSq() < 1e-6) {
      this._frustumLocalX.set(1, 0, 0);
    } else {
      this._frustumLocalX.normalize();
    }
    this._frustumLocalY.crossVectors(this._camRayDir, this._frustumLocalX).normalize();
    this._frustumBasisMat.makeBasis(this._frustumLocalX, this._frustumLocalY, this._camRayDir);
    this.mainFrustumGroup.quaternion.setFromRotationMatrix(this._frustumBasisMat);

    // Clip frustum length cleanly if gimbal pitches down toward pad floor
    let maxRayLen = 0.84;
    let hitsFloor = false;
    let floorDist = 99;
    if (this._camRayDir.y < -0.06 && this._camRayOrigin.y > 0.01) {
      floorDist = (0.0038 - this._camRayOrigin.y) / this._camRayDir.y;
      if (floorDist > 0.08 && floorDist < 1.85) {
        hitsFloor = true;
        maxRayLen = Math.min(maxRayLen, floorDist);
      }
    }

    const unfold = easeOutCubic(clamp01(this._mainScanProgress * 1.15));
    const beamLen = Math.max(0.08, maxRayLen * unfold);
    this.mainFrustumScaleGroup.scale.set(beamLen, beamLen, beamLen);

    // Synchronized traveling laser scan plane (z = 0.08 -> 1.0)
    const scanCycle = (this.timeSec * 0.72) % 1.0;
    const scanZ = 0.08 + 0.92 * scanCycle;

    this.mainFrustumWallMat.uniforms.uTime.value = this.timeSec;
    this.mainFrustumWallMat.uniforms.uScanPhase.value = scanZ;
    this.mainFrustumWallMat.uniforms.uOpacity.value = this._mainScanProgress * 0.92;

    this.mainFrustumWireMat.opacity = this._mainScanProgress * 0.56;
    this.mainFrustumAccentMat.opacity = this._mainScanProgress * 0.86;

    if (this.mainScanSliceMesh) {
      this.mainScanSliceMesh.position.z = scanZ;
      this.mainScanSliceMesh.scale.set(scanZ, scanZ, 1);
      const sliceFade = smoothstep(0.08, 0.20, scanZ) * (1.0 - smoothstep(0.88, 1.0, scanZ) * 0.65);
      this.mainScanSliceMat.uniforms.uTime.value = this.timeSec;
      this.mainScanSliceMat.uniforms.uOpacity.value = this._mainScanProgress * sliceFade * 0.95;
    }

    // Projected floor target reticle when OV13B10 ray intersects the arena pad
    if (this.mainFloorHitMesh) {
      const hitX = this._camRayOrigin.x + this._camRayDir.x * floorDist;
      const hitZ = this._camRayOrigin.z + this._camRayDir.z * floorDist;
      if (hitsFloor && Math.abs(hitX) < 1.55 && Math.abs(hitZ) < 1.55) {
        this.mainFloorHitMesh.visible = true;
        this.mainFloorHitMesh.position.set(hitX, 0.0038, hitZ);
        const hitScale = clamp(0.65 + floorDist * 0.55, 0.65, 1.6);
        this.mainFloorHitMesh.scale.set(hitScale, hitScale, 1);
        this.mainFloorHitMat.uniforms.uTime.value = this.timeSec;
        this.mainFloorHitMat.uniforms.uOpacity.value = this._mainScanProgress * 0.88;
      } else {
        this.mainFloorHitMesh.visible = false;
      }
    }
  }

  _updateBellyOpticalScannerFX(dt) {
    if (!this.optTofConeMesh || !this.optFloorGridMesh || !this.droneModel) return;

    const wantOpt = this.showSensorVolumes && !this.landingActive &&
      (this.focusedHotspot === 'cam_opt' || this.focusedHotspot === 'cam_opt');

    this._optScanProgress = damp(
      this._optScanProgress,
      wantOpt ? 1.0 : 0.0,
      wantOpt ? 10.5 : 8.5,
      dt
    );

    if (this._optScanProgress <= 0.004) {
      this.optTofConeMesh.visible = false;
      this.optTofBeamLine.visible = false;
      this.optPyramidLines.visible = false;
      this.optFloorGridMesh.visible = false;
      return;
    }

    // Exact belly sensor origin in world space
    if (typeof this.droneModel.getBellyOpticsWorldPos === 'function') {
      this.droneModel.getBellyOpticsWorldPos(this._bellyOrigin);
    } else {
      this._bellyOrigin.set(0, 0.016, 0.010).applyMatrix4(this.droneRig.matrixWorld);
    }

    const yaw = this.droneRig.rotation.y;
    const sinY = Math.sin(yaw);
    const cosY = Math.cos(yaw);
    this._fwdHoriz.set(sinY, 0, cosY);
    this._rightHoriz.set(cosY, 0, -sinY);

    // OV9281 sits +10mm forward on belly plate; VI5300 ToF sits -18mm aft on belly plate
    this._ovWorldPos.copy(this._bellyOrigin).addScaledVector(this._fwdHoriz, 0.010);
    this._tofWorldPos.copy(this._bellyOrigin).addScaledVector(this._fwdHoriz, -0.018);

    const floorY = 0.0034;
    const unfold = easeOutCubic(clamp01(this._optScanProgress * 1.12));
    const tofHeight = Math.max(0.018, (this._tofWorldPos.y - floorY) * unfold);
    const coneCenterY = this._tofWorldPos.y - tofHeight * 0.5;

    // 1. VI5300 Laser ToF Cone & Coaxial Core Beam
    this.optTofConeMesh.visible = true;
    this.optTofConeMesh.position.set(this._tofWorldPos.x, coneCenterY, this._tofWorldPos.z);
    const coneSpread = clamp(0.68 + tofHeight * 1.6, 0.68, 1.45);
    this.optTofConeMesh.scale.set(coneSpread, tofHeight, coneSpread);
    this.optTofConeMat.uniforms.uTime.value = this.timeSec;
    this.optTofConeMat.uniforms.uOpacity.value = this._optScanProgress * 0.94;

    this.optTofBeamLine.visible = true;
    this.optTofBeamLine.position.set(this._tofWorldPos.x, coneCenterY, this._tofWorldPos.z);
    this.optTofBeamLine.scale.set(1, tofHeight, 1);
    this.optTofBeamMat.opacity = this._optScanProgress * 0.90;

    // 2. Projected Floor Waste-Capture Matrix Grid
    const gridSpan = clamp(0.46 + Math.max(0, this._ovWorldPos.y) * 1.05, 0.46, 0.86) * unfold;
    this.optFloorGridMesh.visible = true;
    this.optFloorGridMesh.position.set(this._ovWorldPos.x, floorY, this._ovWorldPos.z);
    this.optFloorGridMesh.rotation.set(-Math.PI / 2, 0, -yaw);
    this.optFloorGridMesh.scale.set(gridSpan, gridSpan, 1);
    this.optFloorGridMat.uniforms.uTime.value = this.timeSec;
    // Сетка захвата на полу — лёгкая проекция, а не синий ковёр
    this.optFloorGridMat.uniforms.uOpacity.value = this._optScanProgress * 0.32;

    // 3. OV9281 4 Corner Frustum Rays tethering belly lens to floor grid corners
    this.optPyramidLines.visible = true;
    this.optPyramidLineMat.opacity = this._optScanProgress * 0.48;
    const halfSpan = gridSpan * 0.5;
    const arr = this.optPyramidPosAttr.array;
    const signs = [[-1, -1], [1, -1], [1, 1], [-1, 1]];
    for (let i = 0; i < 4; i++) {
      const sx = signs[i][0] * halfSpan;
      const sz = signs[i][1] * halfSpan;
      const cx = this._ovWorldPos.x + this._rightHoriz.x * sx + this._fwdHoriz.x * sz;
      const cz = this._ovWorldPos.z + this._rightHoriz.z * sx + this._fwdHoriz.z * sz;
      const idx = i * 6;
      arr[idx] = this._ovWorldPos.x;
      arr[idx + 1] = this._ovWorldPos.y;
      arr[idx + 2] = this._ovWorldPos.z;
      arr[idx + 3] = cx;
      arr[idx + 4] = floorY;
      arr[idx + 5] = cz;
    }
    this.optPyramidPosAttr.needsUpdate = true;
  }

  _updateDustParticles(dt, cx, cz, washStrength) {
    if (!this.dustPoints) return;
    this.dustMat.opacity = washStrength * 0.42;
    this.dustPoints.visible = washStrength > 0.01;
    if (!this.dustPoints.visible) return;

    const arr = this.dustPositions;
    const seeds = this.dustSeeds;
    const count = seeds.length / 3;
    for (let i = 0; i < count; i++) {
      const ang = seeds[i * 3] + dt * 1.6 * washStrength;
      const phase = (seeds[i * 3 + 1] + dt * seeds[i * 3 + 2] * (0.4 + washStrength)) % 1.0;
      seeds[i * 3] = ang;
      seeds[i * 3 + 1] = phase;

      const rad = 0.10 + phase * 0.62;
      const lift = Math.sin(phase * Math.PI) * 0.09 * washStrength;
      arr[i * 3] = cx + Math.cos(ang) * rad;
      arr[i * 3 + 1] = 0.005 + lift;
      arr[i * 3 + 2] = cz + Math.sin(ang) * rad;
    }
    this.dustPoints.geometry.attributes.position.needsUpdate = true;
  }

  _updateCamera(dt) {
    // Apply inertial angular momentum after pointer release
    if (!this._isPointerDown) {
      if (Math.abs(this.orbit.velAz) > 1e-4 || Math.abs(this.orbit.velEl) > 1e-4) {
        this.orbit.targetAz += this.orbit.velAz * dt;
        this.orbit.targetEl = clamp(this.orbit.targetEl + this.orbit.velEl * dt, -0.25, 1.24);
        this.orbit.velAz = damp(this.orbit.velAz, 0, 5.4, dt);
        this.orbit.velEl = damp(this.orbit.velEl, 0, 6.2, dt);
      } else {
        this.orbit.velAz = 0;
        this.orbit.velEl = 0;
      }
    }

    this.mouseParallax.x = damp(this.mouseParallax.x, this.mouseParallax.tx, 4.5, dt);
    this.mouseParallax.y = damp(this.mouseParallax.y, this.mouseParallax.ty, 4.5, dt);

    // Gentle editorial orbit offset when user scrolls through showcase
    const scrollAzOffset = this.explodeProgress * 0.65;
    const scrollDistBoost = 1.0 + this.explodeProgress * 0.24;

    const orbitLambda = this._isPointerDown ? 15.0 : 3.8;
    this.orbit.az = damp(this.orbit.az, this.orbit.targetAz + scrollAzOffset, orbitLambda, dt);
    this.orbit.el = damp(this.orbit.el, this.orbit.targetEl, orbitLambda, dt);
    const viewportAspect = Math.max(0.2, this.camera.aspect || 1);
    const viewportDistanceScale = this.focusedHotspot ? 1 : clamp(1.02 / viewportAspect, 0.60, 1);
    this.orbit.dist = damp(this.orbit.dist, this.orbit.targetDist * scrollDistBoost * viewportDistanceScale, 4.4, dt);

    const explodeShiftX = this.explodeProgress * 0.16;
    const goalX = this.camLookGoal.x + explodeShiftX + (this.telemetryAirborne ? this.droneRig.position.x * 0.7 : 0);
    const goalY = this.camLookGoal.y + (this.telemetryAirborne ? this.droneRig.position.y * 0.85 : 0);
    const goalZ = this.camLookGoal.z + (this.telemetryAirborne ? this.droneRig.position.z * 0.7 : 0);

    this.camLookTarget.x = damp(this.camLookTarget.x, goalX, 6.6, dt);
    this.camLookTarget.y = damp(this.camLookTarget.y, goalY, 6.6, dt);
    this.camLookTarget.z = damp(this.camLookTarget.z, goalZ, 6.6, dt);

    const az = this.orbit.az + this.mouseParallax.x * 0.052;
    const el = clamp(this.orbit.el + this.mouseParallax.y * 0.032, -0.26, 1.28);
    /* На вытянутых экранах горизонтальный угол обзора уже —
       отходим дальше, чтобы дрон целиком помещался в кадр. */
    const asp = this.camera.aspect || 1;
    const fit = asp < 1 ? Math.min(2.6, 0.70 / asp) : 1;
    const r = this.orbit.dist * fit;

    const camX = this.camLookTarget.x + Math.sin(az) * Math.cos(el) * r;
    const camY = Math.max(0.022, this.camLookTarget.y + Math.sin(el) * r);
    const camZ = this.camLookTarget.z + Math.cos(az) * Math.cos(el) * r;

    this.camera.position.set(camX, camY, camZ);
    this.camera.lookAt(this.camLookTarget);
  }

  _projectHotspots() {
    const w = this.canvas.clientWidth || window.innerWidth;
    const h = this.canvas.clientHeight || window.innerHeight;
    const out = [];

    for (const def of HOTSPOT_DEFS) {
      const anchor = this.droneModel.getHotspotAnchor(def.id);
      if (!anchor) continue;
      anchor.getWorldPosition(this._tmpVec3);
      this._tmpVec3.project(this.camera);

      const visible = this._tmpVec3.z > -1 && this._tmpVec3.z < 1;
      const sx = (this._tmpVec3.x * 0.5 + 0.5) * w;
      const sy = (-this._tmpVec3.y * 0.5 + 0.5) * h;
      const side = sx < w * 0.49 ? 'left' : (sx > w * 0.51 ? 'right' : def.defaultSide);

      out.push({
        id: def.id,
        x: sx,
        y: sy,
        visible,
        ndcZ: this._tmpVec3.z,
        side,
        hovered: this.hoveredHotspot === def.id,
        active: this.focusedHotspot === def.id,
      });
    }
    return out;
  }

  /* ---------------- Pointer, Inertial Orbit, Wheel Zoom & RAF Raycast ---------------- */

  resize() {
    if (!this.canvas || !this.renderer || !this.camera) return;
    const w = window.innerWidth;
    const h = window.innerHeight;
    this.renderer.setSize(w, h, false);
    this.frameCameraForViewport();
    this._markShadowDirty(2);
  }

  frameCameraForViewport() {
    const width = window.innerWidth;
    const height = window.innerHeight;
    const overviewOffset = width > 700 && !this.focusedHotspot ? width * 0.14 : 0;
    this.camera.setViewOffset(width, height, -overviewOffset, 0, width, height);
  }

  _isCursorOverDroneCenter(clientX, clientY) {
    if (!this.camera || !this.droneRig || !this.canvas) return false;
    if (this._raycastHoverId !== null) return true;
    const w = this.canvas.clientWidth || window.innerWidth;
    const h = this.canvas.clientHeight || window.innerHeight;
    this._tmpDroneCenter.copy(this.droneRig.position);
    this._tmpDroneCenter.y += 0.065;
    this._tmpDroneCenter.project(this.camera);
    if (this._tmpDroneCenter.z <= -1 || this._tmpDroneCenter.z >= 1) return false;

    const sx = (this._tmpDroneCenter.x * 0.5 + 0.5) * w;
    const sy = (-this._tmpDroneCenter.y * 0.5 + 0.5) * h;
    const radiusPx = Math.min(w, h) * clamp(0.22 / Math.max(0.35, this.orbit.dist), 0.16, 0.34);
    return Math.hypot(clientX - sx, clientY - sy) <= radiusPx;
  }

  _bindEvents() {
    window.addEventListener('resize', () => this.resize());

    let prevX = 0;
    let prevY = 0;
    let movedDist = 0;
    let lastDragTimeMs = 0;

    this.canvas.addEventListener('pointerdown', (e) => {
      if (e.button !== undefined && e.button !== 0) return;
      this._isPointerDown = true;
      prevX = e.clientX;
      prevY = e.clientY;
      movedDist = 0;
      lastDragTimeMs = performance.now();
      this.orbit.velAz = 0;
      this.orbit.velEl = 0;
      this.canvas.style.cursor = 'grabbing';
      try {
        this.canvas.setPointerCapture(e.pointerId);
      } catch (_) { /* ignore */ }
    });

    window.addEventListener('pointermove', (e) => {
      const vw = Math.max(1, window.innerWidth);
      const vh = Math.max(1, window.innerHeight);
      this.mouseParallax.tx = (e.clientX / vw) * 2 - 1;
      this.mouseParallax.ty = (e.clientY / vh) * 2 - 1;

      if (this._isPointerDown) {
        const now = performance.now();
        const moveDt = clamp((now - lastDragTimeMs) / 1000, 0.004, 0.08);
        lastDragTimeMs = now;

        const dx = e.clientX - prevX;
        const dy = e.clientY - prevY;
        prevX = e.clientX;
        prevY = e.clientY;
        movedDist += Math.hypot(dx, dy);

        const dAz = -dx * 0.0056;
        const dEl = dy * 0.0043;
        this.orbit.targetAz += dAz;
        this.orbit.targetEl = clamp(this.orbit.targetEl + dEl, -0.24, 1.22);

        // Smooth instantaneous angular velocity for inertial release
        const instVelAz = clamp(dAz / moveDt, -7.5, 7.5);
        const instVelEl = clamp(dEl / moveDt, -5.0, 5.0);
        this.orbit.velAz = lerp(this.orbit.velAz, instVelAz, 0.55);
        this.orbit.velEl = lerp(this.orbit.velEl, instVelEl, 0.55);
        return;
      }

      // Queue raycast for next requestAnimationFrame (throttled to <= 1 raycast/frame)
      this._pendingPointerX = e.clientX;
      this._pendingPointerY = e.clientY;
      this._pendingPointerOnCanvas = e.target === this.canvas;
      this._raycastDirty = true;
    });

    const finishPointer = (e) => {
      if (!this._isPointerDown) return;
      this._isPointerDown = false;

      // Cancel fling if user paused finger/mouse for >75ms before lifting
      if (performance.now() - lastDragTimeMs > 75) {
        this.orbit.velAz = 0;
        this.orbit.velEl = 0;
      }

      this.canvas.style.cursor = this._raycastHoverId ? 'pointer' : 'grab';

      if (this.landed && movedDist < 6 && e && e.target === this.canvas) {
        this.orbit.velAz = 0;
        this.orbit.velEl = 0;
        const hitId = this._pickHotspotAt(e.clientX, e.clientY)
          || this._pickNearestProjected(e.clientX, e.clientY, 34);
        if (hitId && typeof this.callbacks.onHotspotClick === 'function') {
          this.callbacks.onHotspotClick(hitId);
        }
      }
    };

    window.addEventListener('pointerup', finishPointer);
    window.addEventListener('pointercancel', () => {
      this._isPointerDown = false;
      this.orbit.velAz = 0;
      this.orbit.velEl = 0;
      this.canvas.style.cursor = 'grab';
    });

    this.canvas.addEventListener(
      'wheel',
      (e) => {
        const scrollY = window.scrollY || window.pageYOffset || 0;
        if (scrollY >= 10 || e.shiftKey) return;

        const pinchZoom = Boolean(e.ctrlKey || e.metaKey);
        const overDrone = this.landed && this._isCursorOverDroneCenter(e.clientX, e.clientY);

        if (!pinchZoom && !overDrone) return;

        // If user is already zoomed out near max and scrolls downward without ctrlKey, let page scroll smoothly to Showcase
        if (!pinchZoom && e.deltaY > 0 && this.orbit.targetDist >= 1.38) {
          return;
        }

        if (Math.abs(e.deltaY) > 0) {
          e.preventDefault();
          const unitScale = e.deltaMode === 1 ? 16 : (e.deltaMode === 2 ? 120 : 1);
          const normDelta = clamp(e.deltaY * unitScale, -140, 140);
          const zoomSpeed = pinchZoom ? 0.0018 : 0.00105;
          this.orbit.targetDist = clamp(this.orbit.targetDist + normDelta * zoomSpeed, 0.28, 1.52);
        }
      },
      { passive: false }
    );
  }

  _processPendingRaycast() {
    if (this._isPointerDown) return;
    if (!this.landed || !this._pendingPointerOnCanvas) {
      if (this._raycastHoverId !== null) {
        this._raycastHoverId = null;
        if (this.canvas) this.canvas.style.cursor = 'grab';
        this._syncHover();
      }
      return;
    }

    const hitId = this._pickHotspotAt(this._pendingPointerX, this._pendingPointerY);
    if (hitId !== this._raycastHoverId) {
      this._raycastHoverId = hitId;
      if (this.canvas) this.canvas.style.cursor = hitId ? 'pointer' : 'grab';
      this._syncHover();
    }
  }

  _syncHover() {
    const next = this._externalHoverId || this._raycastHoverId || null;
    if (next !== this.hoveredHotspot) {
      this.hoveredHotspot = next;
      if (this.droneModel) {
        this.droneModel.setHotspotState(null, null);
      }
      this._markShadowDirty(4);
      if (typeof this.callbacks.onHotspotHover === 'function') {
        this.callbacks.onHotspotHover(this.hoveredHotspot);
      }
    }
  }

  _pickHotspotAt(clientX, clientY) {
    if (!this.droneModel || !this.camera) return null;
    const rect = this.canvas.getBoundingClientRect();
    this.pointerNdc.x = ((clientX - rect.left) / Math.max(1, rect.width)) * 2 - 1;
    this.pointerNdc.y = -((clientY - rect.top) / Math.max(1, rect.height)) * 2 + 1;
    this.raycaster.setFromCamera(this.pointerNdc, this.camera);
    const hits = this.raycaster.intersectObjects(this.droneModel.raycastTargets, true);
    if (hits.length > 0) {
      let obj = hits[0].object;
      while (obj) {
        if (obj.userData && (obj.userData.hotspotId || obj.userData.hotspotGroup)) {
          const hid = obj.userData.hotspotId || obj.userData.hotspotGroup;
          if (CAMERA_PRESETS[hid]) return hid;
        }
        obj = obj.parent;
      }
    }
    return null;
  }

  _pickNearestProjected(clientX, clientY, maxPx = 32) {
    const pts = this._projectHotspots();
    let bestId = null;
    let bestD = maxPx;
    for (const p of pts) {
      if (!p.visible) continue;
      const d = Math.hypot(p.x - clientX, p.y - clientY);
      if (d < bestD) {
        bestD = d;
        bestId = p.id;
      }
    }
    return bestId;
  }
}

export const sceneController = new DroneScene();
