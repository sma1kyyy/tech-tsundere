import * as THREE from '../vendor/three.module.min.js';

/* ============================================================================
   GEOSCAN PIONEER MINI 2 — ENGINEERING CAD DIGITAL TWIN
   Proportions: 170 × 222 × 55 mm (scaled to ~0.46u span in 3.0×3.0×3.0m cage)
   Offline-first Three.js r160 procedural CAD geometry + PBR + GLSL rotor blur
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
      // Micro carbon-polymer weave + bead-blasted grain
      const wx = ((x >> 1) + (y >> 1)) & 1;
      const twill = ((x + y * 2) % 8 < 4) ? 10 : -10;
      const grain = ((Math.sin(x * 12.9898 + y * 78.233) * 43758.5453) % 1) * 20 - 10;
      const v = clamp(142 + (wx ? 7 : -7) + twill * 0.45 + grain, 90, 215);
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

function createTopDeckDecalTexture() {
  const w = 512;
  const h = 512;
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d');

  ctx.clearRect(0, 0, w, h);

  // Technical border lines
  ctx.strokeStyle = 'rgba(186, 198, 214, 0.24)';
  ctx.lineWidth = 2;
  ctx.strokeRect(48, 36, w - 96, h - 72);

  // Corner registration ticks
  ctx.strokeStyle = 'rgba(56, 189, 248, 0.55)';
  ctx.lineWidth = 3;
  const corners = [
    [48, 36, 1, 1],
    [w - 48, 36, -1, 1],
    [48, h - 36, 1, -1],
    [w - 48, h - 36, -1, -1],
  ];
  for (const [cx, cy, sx, sy] of corners) {
    ctx.beginPath();
    ctx.moveTo(cx, cy + sy * 18);
    ctx.lineTo(cx, cy);
    ctx.lineTo(cx + sx * 18, cy);
    ctx.stroke();
  }

  // Forward heading chevron (+X FLU)
  ctx.fillStyle = 'rgba(217, 119, 54, 0.88)';
  ctx.beginPath();
  ctx.moveTo(w / 2, 62);
  ctx.lineTo(w / 2 + 18, 90);
  ctx.lineTo(w / 2, 82);
  ctx.lineTo(w / 2 - 18, 90);
  ctx.closePath();
  ctx.fill();

  // Brand silkscreen
  ctx.textAlign = 'center';
  ctx.fillStyle = 'rgba(232, 238, 246, 0.88)';
  ctx.font = '700 26px ui-monospace, SFMono-Regular, Menlo, monospace';
  ctx.fillText('GEOSCAN', w / 2, 136);

  ctx.fillStyle = 'rgba(164, 178, 196, 0.78)';
  ctx.font = '600 18px ui-monospace, SFMono-Regular, Menlo, monospace';
  ctx.fillText('PIONEER MINI 2', w / 2, 162);

  // Compute badge near middle-lower section
  ctx.fillStyle = 'rgba(56, 189, 248, 0.14)';
  ctx.fillRect(116, 364, w - 232, 54);
  ctx.strokeStyle = 'rgba(56, 189, 248, 0.42)';
  ctx.lineWidth = 1.5;
  ctx.strokeRect(116, 364, w - 232, 54);

  ctx.fillStyle = 'rgba(224, 236, 248, 0.84)';
  ctx.font = '600 17px ui-monospace, SFMono-Regular, Menlo, monospace';
  ctx.fillText('RK3576 · 6 TOPS NPU', w / 2, 388);
  ctx.fillStyle = 'rgba(148, 163, 184, 0.72)';
  ctx.font = '500 13px ui-monospace, SFMono-Regular, Menlo, monospace';
  ctx.fillText('ARM64 · DUAL CSI · FLU +X', w / 2, 408);

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}

function createSocDieTexture() {
  const s = 256;
  const canvas = document.createElement('canvas');
  canvas.width = s;
  canvas.height = s;
  const ctx = canvas.getContext('2d');

  ctx.fillStyle = '#14171c';
  ctx.fillRect(0, 0, s, s);
  ctx.strokeStyle = 'rgba(212, 175, 55, 0.45)';
  ctx.lineWidth = 3;
  ctx.strokeRect(10, 10, s - 20, s - 20);

  ctx.fillStyle = '#cbd5e1';
  ctx.textAlign = 'center';
  ctx.font = '700 28px ui-monospace, monospace';
  ctx.fillText('ROCKCHIP', s / 2, 92);
  ctx.fillStyle = '#38bdf8';
  ctx.font = '700 34px ui-monospace, monospace';
  ctx.fillText('RK3576', s / 2, 138);
  ctx.fillStyle = '#94a3b8';
  ctx.font = '600 18px ui-monospace, monospace';
  ctx.fillText('NPU 6.0 TOPS · INT8', s / 2, 178);
  ctx.fillStyle = '#d97706';
  ctx.beginPath();
  ctx.arc(34, 34, 7, 0, Math.PI * 2);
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
  ctx.strokeStyle = 'rgba(148, 163, 184, 0.28)';
  ctx.lineWidth = 2;
  ctx.strokeRect(16, 16, w - 32, h - 32);

  ctx.fillStyle = 'rgba(226, 232, 240, 0.78)';
  ctx.textAlign = 'center';
  ctx.font = '700 15px ui-monospace, monospace';
  ctx.fillText('OPT · OV9281 -90°', w / 2, 46);
  ctx.fillStyle = 'rgba(56, 189, 248, 0.78)';
  ctx.font = '600 13px ui-monospace, monospace';
  ctx.fillText('GLOBAL SHUTTER 1280×800', w / 2, 66);

  ctx.fillStyle = 'rgba(245, 158, 11, 0.85)';
  ctx.font = '700 14px ui-monospace, monospace';
  ctx.fillText('VI5300 LASER ToF · CLASS 1', w / 2, h - 34);

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

/* ---------------- Precision CAD Geometry Builders ---------------- */

function createChamferBoxGeo(w, h, d, radius = 0.008, bevel = 0.0025) {
  const shape = new THREE.Shape();
  const hw = Math.max(0.002, w / 2 - bevel);
  const hd = Math.max(0.002, d / 2 - bevel);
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

function createMonocoqueHullGeo(wFront, wMid, wRear, lenFront, lenRear, height, bevel = 0.004) {
  const shape = new THREE.Shape();
  // 2D planform: X = left/right, Y = forward/rear (mapped to Z after rotateX)
  const hf = wFront / 2;
  const hm = wMid / 2;
  const hr = wRear / 2;

  shape.moveTo(-hf * 0.72, lenFront);
  shape.quadraticCurveTo(0, lenFront + 0.008, hf * 0.72, lenFront);
  shape.lineTo(hf, lenFront * 0.74);
  shape.quadraticCurveTo(hm + 0.005, lenFront * 0.18, hm, -lenRear * 0.15);
  shape.lineTo(hr, -lenRear * 0.86);
  shape.quadraticCurveTo(hr * 0.85, -lenRear, hr * 0.55, -lenRear);
  shape.lineTo(-hr * 0.55, -lenRear);
  shape.quadraticCurveTo(-hr * 0.85, -lenRear, -hr, -lenRear * 0.86);
  shape.lineTo(-hm, -lenRear * 0.15);
  shape.quadraticCurveTo(-hm - 0.005, lenFront * 0.18, -hf, lenFront * 0.74);
  shape.closePath();

  const depth = Math.max(0.002, height - bevel * 2);
  const geo = new THREE.ExtrudeGeometry(shape, {
    depth,
    bevelEnabled: true,
    bevelThickness: bevel,
    bevelSize: bevel * 1.15,
    bevelSegments: 3,
    curveSegments: 10,
  });
  // Rotate so shape +Y points along Three.js +Z (Nose Forward!)
  geo.rotateX(Math.PI / 2);
  geo.translate(0, depth / 2, 0);
  geo.computeVertexNormals();
  return geo;
}

/**
 * Generates a realistic 2-blade sculpted airfoil propeller with continuous
 * root-to-tip pitch twist (крутка шага), camber, and tapered chord.
 */
function createTwistedPropellerGeo(radius = 0.066, spinDir = 1) {
  const radialSegs = 22;
  const chordSegs = 8;
  const positions = [];
  const normals = [];
  const indices = [];

  const addBlade = (azimuthOffset) => {
    const baseVertex = positions.length / 3;
    const rings = [];

    for (let i = 0; i <= radialSegs; i++) {
      const u = i / radialSegs; // 0 at hub -> 1 at tip
      const r = lerp(0.0075, radius, u);

      // Chord profile: narrow neck -> wide mid-blade -> rounded aero tip
      const neck = smoothstep(0.0, 0.24, u);
      const tipTaper = Math.sqrt(Math.max(0.015, 1.0 - Math.pow(Math.max(0, (u - 0.35) / 0.65), 1.85)));
      const chord = 0.0148 * (0.42 + 0.72 * neck) * tipTaper;

      // Swept leading/trailing centerline offset
      const sweep = Math.sin(u * Math.PI) * 0.0024 - Math.pow(u, 2.4) * 0.0028;

      // Pitch twist angle: ~25 deg at root -> ~8.5 deg at tip
      const pitchRad = THREE.MathUtils.degToRad(lerp(25.0, 8.5, Math.pow(u, 0.75))) * spinDir;
      const thickness = lerp(0.0022, 0.00055, u) * tipTaper;

      // Top & bottom airfoil perimeter loop around chord
      const ringVerts = [];
      const loopSteps = chordSegs * 2;
      for (let j = 0; j < loopSteps; j++) {
        const ang = (j / loopSteps) * Math.PI * 2;
        const cNorm = Math.cos(ang) * 0.5; // -0.5 trailing -> +0.5 leading
        const isTop = Math.sin(ang) >= 0;

        // NACA-style thickness distribution + slight positive camber
        const xc = cNorm + 0.5; // 0..1
        const yt = 5.0 * thickness * (
          0.2969 * Math.sqrt(Math.max(0, xc)) -
          0.1260 * xc -
          0.3516 * xc * xc +
          0.2843 * xc * xc * xc -
          0.1015 * xc * xc * xc * xc
        );
        const camber = 0.0008 * Math.sin(xc * Math.PI) * (1 - u * 0.4);
        const localY = camber + (isTop ? yt : -yt * 0.65);
        const localZ = (cNorm * chord + sweep) * spinDir;

        // Apply pitch twist around radial axis
        const cosP = Math.cos(pitchRad);
        const sinP = Math.sin(pitchRad);
        const twistedZ = localZ * cosP - localY * sinP;
        const twistedY = localZ * sinP + localY * cosP;

        // Rotate blade by 0 or PI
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

    const loopSteps = chordSegs * 2;
    for (let i = 0; i < radialSegs; i++) {
      const r0 = rings[i];
      const r1 = rings[i + 1];
      for (let j = 0; j < loopSteps; j++) {
        const jNext = (j + 1) % loopSteps;
        const a = r0[j];
        const b = r1[j];
        const c = r1[jNext];
        const d = r0[jNext];
        indices.push(a, b, c, a, c, d);
      }
    }

    // Cap the tip
    const tipRing = rings[radialSegs];
    const tipCenterIdx = positions.length / 3;
    const cosA = Math.cos(azimuthOffset);
    const sinA = Math.sin(azimuthOffset);
    positions.push(radius * cosA, 0, radius * sinA);
    normals.push(cosA, 0, sinA);
    for (let j = 0; j < loopSteps; j++) {
      const jNext = (j + 1) % loopSteps;
      indices.push(tipRing[j], tipCenterIdx, tipRing[jNext]);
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

/**
 * Creates aerodynamic C-channel duct arc geometry for Pioneer Mini 2's
 * 4 signature integrated rotor guards.
 */
function createPropGuardArcGeo(innerR, outerR, height, startAngle, arcLength) {
  // Profile in XY plane revolved around Y axis via LatheGeometry
  const midR = (innerR + outerR) * 0.5;
  const hh = height * 0.5;
  const bevel = 0.0018;
  const pts = [
    new THREE.Vector2(innerR + bevel, -hh),
    new THREE.Vector2(outerR - bevel, -hh),
    new THREE.Vector2(outerR, -hh + bevel),
    new THREE.Vector2(outerR + 0.0012, 0),
    new THREE.Vector2(outerR, hh - bevel),
    new THREE.Vector2(outerR - bevel, hh),
    new THREE.Vector2(midR, hh + 0.0012),
    new THREE.Vector2(innerR + bevel, hh),
    new THREE.Vector2(innerR, hh - bevel),
    new THREE.Vector2(innerR, -hh + bevel),
    new THREE.Vector2(innerR + bevel, -hh),
  ];
  const segs = Math.max(24, Math.round((arcLength / (Math.PI * 2)) * 56));
  const geo = new THREE.LatheGeometry(pts, segs, startAngle, arcLength);
  geo.computeVertexNormals();
  return geo;
}

/* ---------------- Custom GLSL Radial Motion-Blur Rotor Shader ---------------- */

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
      varying vec3 vWorldPos;
      void main() {
        vUv = uv;
        vec4 wp = modelMatrix * vec4(position, 1.0);
        vWorldPos = wp.xyz;
        gl_Position = projectionMatrix * viewMatrix * wp;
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
      varying vec3 vWorldPos;

      void main() {
        vec2 p = (vUv - 0.5) * 2.0;
        float r = length(p);
        if (r > 1.0 || r < 0.13) discard;

        float vis = smoothstep(0.07, 0.38, uRpm);
        if (vis <= 0.002) discard;

        float theta = atan(p.y, p.x);

        // Dual-blade motion blur harmonic + high-RPM silky fusion
        float rotAngle = theta - uSpinDir * uPhase;
        float twoBlade = 0.5 + 0.5 * cos(2.0 * rotAngle);
        float fourHarmonic = 0.5 + 0.5 * cos(4.0 * rotAngle + r * 2.2 * uSpinDir);

        // Sharpness decreases at max RPM as blades fuse into continuous disc
        float streakSharp = mix(3.2, 0.65, smoothstep(0.2, 0.95, uRpm));
        float bladeDensity = mix(pow(twoBlade, streakSharp), mix(0.62, 0.96, fourHarmonic), smoothstep(0.35, 0.98, uRpm));

        // Anisotropic studio key-light specular bow-tie lobes across spinning disc
        float keyAngle = 0.72;
        float aniso1 = pow(abs(cos(theta - keyAngle)), 7.0);
        float aniso2 = pow(abs(cos(theta + 1.15)), 11.0) * 0.45;

        // Concentric micro-grooves & Mach specular rings
        float rings = 0.76 + 0.24 * sin(r * 58.0 - uTime * 4.0) * sin(r * 23.0);
        float tipRing = smoothstep(0.89, 0.965, r) * (1.0 - smoothstep(0.975, 1.0, r));
        float hubFade = smoothstep(0.13, 0.28, r);
        float outerFade = 1.0 - smoothstep(0.94, 1.0, r);

        vec3 baseCol = vec3(0.16, 0.18, 0.22);
        vec3 specCol = vec3(0.76, 0.84, 0.94) * (aniso1 * 0.78 + aniso2) * rings;
        vec3 tipCol = mix(vec3(0.46, 0.54, 0.64), vec3(0.22, 0.78, 0.96), 0.35 + uHighlight * 0.55) * tipRing * 0.85;
        vec3 hiTint = vec3(0.14, 0.55, 0.75) * uHighlight * 0.32;

        vec3 col = baseCol * rings + specCol + tipCol + hiTint;

        float alpha = vis * hubFade * outerFade * (
          0.14 +
          0.26 * bladeDensity +
          0.24 * aniso1 * rings +
          0.34 * tipRing
        ) * uOpacityBoost;

        gl_FragColor = vec4(col, clamp(alpha, 0.0, 0.78));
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

    // Spring-suspended upper airframe vs ground-contact damper feet
    this.chassisGroup = new THREE.Group();
    this.chassisGroup.name = 'ChassisSuspended';
    this.root.add(this.chassisGroup);

    this.feetRootGroup = new THREE.Group();
    this.feetRootGroup.name = 'LandingFeetRoot';
    this.root.add(this.feetRootGroup);

    // Sub-assemblies for exploded view (setExplodeFactor)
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

    // State
    this.gimbalDeg = 10.0;
    this.targetGimbalDeg = 10.0;
    this.explodeFactor = 0.0;
    this.springCompression = 0.12;
    this.rpmNorm = 0.0;
    this.propPhase = 0.0;

    // LED state
    this.customLedColor = null; // null = automatic state breathing, or THREE.Color
    this.ledCurrentColor = new THREE.Color(0x10b981);
    this.ledTargetColor = new THREE.Color(0x10b981);
    this.flightMode = 'ON_LAND'; // 'ON_LAND' | 'ARMED' | 'IN_SKY'

    // Hotspot highlight tracking
    this.hoveredHotspot = null;
    this.activeHotspot = null;
    this.groupMaterials = new Map(); // groupId -> Array<Material>
    this.groupEdgeLines = new Map(); // groupId -> Array<LineSegments>
    this.groupHighlightState = new Map();
    this.globalDimFactor = 0;

    // Rotors & landing dampers
    this.rotors = [];
    this.dampers = [];
    this.hotspotAnchors = new Map();
    this.raycastTargets = [];

    this._initMaterials();
    this._buildMonocoqueAndPorts();
    this._buildRk3576InternalModule();
    this._buildTopCoverAndPowerLink();
    this._buildBatteryModule();
    this._buildPropGuardsAndArms();
    this._buildMotorsAndPropellers();
    this._buildLandingDampers();
    this._buildNoseGimbalOV13B10();
    this._buildBellyOpticsOV9281AndVI5300();
    this._buildExplodeGuideLines();
    this._buildHotspotAnchorsAndColliders();

    this._applyGimbalRotation(this.gimbalDeg);
    this.setSpringCompression(this.springCompression);
  }

  /* ---------------- PBR Material Factory & Group Registration ---------------- */

  _initMaterials() {
    this.carbonRoughnessTex = createCarbonPolymerRoughnessTexture();
    this.topDecalTex = createTopDeckDecalTexture();
    this.socDieTex = createSocDieTexture();
    this.bellySilkTex = createBellyOpticsSilkscreen();

    // Base PBR templates
    this.baseTemplates = {
      carbonBody: new THREE.MeshStandardMaterial({
        color: 0x1d2128,
        roughness: 0.62,
        metalness: 0.16,
        roughnessMap: this.carbonRoughnessTex,
        envMapIntensity: 1.05,
      }),
      carbonGuard: new THREE.MeshStandardMaterial({
        color: 0x171a20,
        roughness: 0.68,
        metalness: 0.12,
        roughnessMap: this.carbonRoughnessTex,
        envMapIntensity: 0.95,
      }),
      titaniumDark: new THREE.MeshStandardMaterial({
        color: 0x3b424d,
        roughness: 0.28,
        metalness: 0.88,
        envMapIntensity: 1.35,
      }),
      cncSilver: new THREE.MeshStandardMaterial({
        color: 0xa3aebc,
        roughness: 0.22,
        metalness: 0.92,
        envMapIntensity: 1.4,
      }),
      copperStator: new THREE.MeshStandardMaterial({
        color: 0xc96f32,
        roughness: 0.26,
        metalness: 0.92,
        envMapIntensity: 1.45,
      }),
      geoscanAmber: new THREE.MeshStandardMaterial({
        color: 0xd96b27,
        roughness: 0.36,
        metalness: 0.42,
        envMapIntensity: 1.15,
      }),
      pcbMatte: new THREE.MeshStandardMaterial({
        color: 0x111820,
        roughness: 0.48,
        metalness: 0.25,
      }),
      goldPad: new THREE.MeshStandardMaterial({
        color: 0xeab308,
        roughness: 0.22,
        metalness: 0.95,
      }),
      elastomer: new THREE.MeshStandardMaterial({
        color: 0x121418,
        roughness: 0.90,
        metalness: 0.04,
      }),
      propBlade: new THREE.MeshStandardMaterial({
        color: 0x1c2026,
        roughness: 0.38,
        metalness: 0.22,
        roughnessMap: this.carbonRoughnessTex,
        envMapIntensity: 1.2,
      }),
      opticalLens: new THREE.MeshPhysicalMaterial({
        color: 0x06131f,
        roughness: 0.06,
        metalness: 0.10,
        clearcoat: 1.0,
        clearcoatRoughness: 0.04,
        ior: 1.54,
        reflectivity: 0.95,
        envMapIntensity: 1.85,
      }),
      irCoatWindow: new THREE.MeshPhysicalMaterial({
        color: 0x220712,
        roughness: 0.06,
        metalness: 0.12,
        clearcoat: 1.0,
        clearcoatRoughness: 0.05,
        ior: 1.56,
        reflectivity: 0.95,
        envMapIntensity: 1.75,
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

    // Dedicated emissive LED material (never dimmed by generic color multiplier)
    this.ledMaterial = new THREE.MeshStandardMaterial({
      color: 0x10b981,
      emissive: 0x10b981,
      emissiveIntensity: 2.2,
      roughness: 0.18,
      metalness: 0.05,
    });

    // Optional async PBR roughness texture load with seamless offline fallback
    try {
      const loader = new THREE.TextureLoader();
      loader.load(
        '/textures/carbon_polymer_roughness.png',
        (tex) => {
          tex.wrapS = THREE.RepeatWrapping;
          tex.wrapT = THREE.RepeatWrapping;
          tex.repeat.set(5, 5);
          tex.anisotropy = 4;
          for (const list of this.groupMaterials.values()) {
            for (const m of list) {
              if (m.userData && m.userData.usesCarbonRoughness) {
                m.roughnessMap = tex;
                m.needsUpdate = true;
              }
            }
          }
        },
        undefined,
        () => {
          // Offline / 404: procedural canvas roughness texture remains active
        }
      );
    } catch (_) {
      // Ignore in headless/non-DOM environments
    }
  }

  _mat(groupId, key) {
    const bucket = this.materialsByGroup[groupId];
    if (bucket[key]) return bucket[key];

    const src = this.baseTemplates[key];
    const cloned = src.clone();
    cloned.userData = {
      baseColor: cloned.color.clone(),
      baseEmissive: cloned.emissive ? cloned.emissive.clone() : new THREE.Color(0x000000),
      baseEmissiveIntensity: cloned.emissiveIntensity || 0,
      baseEnvIntensity: cloned.envMapIntensity !== undefined ? cloned.envMapIntensity : 1.0,
      usesCarbonRoughness: key === 'carbonBody' || key === 'carbonGuard' || key === 'propBlade',
      groupId,
    };
    bucket[key] = cloned;
    this.groupMaterials.get(groupId).push(cloned);
    return cloned;
  }

  _tagMesh(mesh, groupId, castShadow = true, receiveShadow = true) {
    mesh.castShadow = castShadow;
    mesh.receiveShadow = receiveShadow;
    mesh.userData.hotspotGroup = groupId;
    if (HOTSPOT_DEFS.some((d) => d.id === groupId)) {
      this.raycastTargets.push(mesh);
    }
    return mesh;
  }

  _addCadEdges(parentMesh, groupId, thresholdAngle = 32, baseOpacity = 0.16) {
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
    return lines;
  }

  /* ---------------- 1. Central Monocoque & Side USB Type-C ---------------- */

  _buildMonocoqueAndPorts() {
    const g = this.monocoqueGroup;

    // Main lower-mid sculpted monocoque hull
    const hullGeo = createMonocoqueHullGeo(0.070, 0.094, 0.078, 0.112, 0.108, 0.042, 0.0045);
    const hull = this._tagMesh(new THREE.Mesh(hullGeo, this._mat('chassis', 'carbonBody')), 'chassis');
    hull.position.set(0, 0.044, 0);
    g.add(hull);
    this._addCadEdges(hull, 'chassis', 34, 0.15);

    // Side technical recessed waist channels (left & right)
    for (const side of [-1, 1]) {
      const channel = this._tagMesh(
        new THREE.Mesh(
          createChamferBoxGeo(0.008, 0.014, 0.104, 0.003, 0.0012),
          this._mat('chassis', 'titaniumDark')
        ),
        'chassis'
      );
      channel.position.set(side * 0.0445, 0.064, 0.002);
      g.add(channel);

      // Side cooling intake micro-louvers (4 angled ribs per flank)
      for (let k = 0; k < 4; k++) {
        const fin = this._tagMesh(
          new THREE.Mesh(
            new THREE.BoxGeometry(0.0035, 0.009, 0.0024),
            this._mat('chassis', 'cncSilver')
          ),
          'chassis',
          false
        );
        fin.position.set(side * 0.0472, 0.064, 0.032 - k * 0.0085);
        fin.rotation.x = 0.35;
        g.add(fin);
      }
    }

    // Side USB Type-C Port on right/starboard flank (-X)
    const usbGroup = new THREE.Group();
    usbGroup.position.set(-0.0475, 0.064, -0.022);
    g.add(usbGroup);

    const usbBezel = this._tagMesh(
      new THREE.Mesh(
        createChamferBoxGeo(0.004, 0.0082, 0.0175, 0.0034, 0.0008),
        this._mat('chassis', 'cncSilver')
      ),
      'chassis',
      false
    );
    usbGroup.add(usbBezel);

    const usbCavity = new THREE.Mesh(
      createChamferBoxGeo(0.0044, 0.0052, 0.0142, 0.0022, 0.0004),
      this._mat('chassis', 'elastomer')
    );
    usbCavity.position.x = -0.0004;
    usbGroup.add(usbCavity);

    // Central USB-C contact tongue wafer
    const usbTongue = new THREE.Mesh(
      new THREE.BoxGeometry(0.0036, 0.0014, 0.0108),
      this._mat('chassis', 'goldPad')
    );
    usbTongue.position.x = -0.0005;
    usbGroup.add(usbTongue);

    // Opposite flank (+X): microSD / UART debug port cover
    const sdPort = this._tagMesh(
      new THREE.Mesh(
        createChamferBoxGeo(0.0036, 0.0056, 0.018, 0.0018, 0.0006),
        this._mat('chassis', 'titaniumDark')
      ),
      'chassis',
      false
    );
    sdPort.position.set(0.0475, 0.064, -0.022);
    g.add(sdPort);

    // Nose forward titanium bulkhead collar
    const noseCollar = this._tagMesh(
      new THREE.Mesh(
        createChamferBoxGeo(0.056, 0.022, 0.018, 0.006, 0.002),
        this._mat('chassis', 'titaniumDark')
      ),
      'chassis'
    );
    noseCollar.position.set(0, 0.062, 0.106);
    g.add(noseCollar);

    // Subtle Geoscan tactical copper-amber accent pinstripe on nose flanks
    for (const side of [-1, 1]) {
      const accent = this._tagMesh(
        new THREE.Mesh(
          new THREE.BoxGeometry(0.0026, 0.0032, 0.042),
          this._mat('chassis', 'geoscanAmber')
        ),
        'chassis',
        false
      );
      accent.position.set(side * 0.039, 0.077, 0.072);
      accent.rotation.y = -side * 0.16;
      g.add(accent);
    }
  }

  /* ---------------- 1b. Internal RK3576 NPU Compute Module ---------------- */

  _buildRk3576InternalModule() {
    const g = this.rk3576BoardGroup;
    g.position.set(0, 0.081, 0.008);

    // 6-layer matte dark compute PCB
    const pcb = this._tagMesh(
      new THREE.Mesh(
        createChamferBoxGeo(0.068, 0.0032, 0.108, 0.005, 0.0006),
        this._mat('rk3576_core', 'pcbMatte')
      ),
      'rk3576_core'
    );
    g.add(pcb);

    // Gold ground-plane corner mounting pads & brass standoffs
    for (const [sx, sz] of [[-1, -1], [1, -1], [-1, 1], [1, 1]]) {
      const pad = this._tagMesh(
        new THREE.Mesh(
          new THREE.CylinderGeometry(0.0034, 0.0034, 0.0038, 12),
          this._mat('rk3576_core', 'goldPad')
        ),
        'rk3576_core',
        false
      );
      pad.position.set(sx * 0.027, 0.0005, sz * 0.046);
      g.add(pad);
    }

    // Rockchip RK3576 SoC BGA Package with laser-etched die top
    const socMat = this._mat('rk3576_core', 'titaniumDark').clone();
    socMat.map = this.socDieTex;
    socMat.userData = {
      baseColor: new THREE.Color(0xffffff),
      baseEmissive: new THREE.Color(0x000000),
      baseEmissiveIntensity: 0,
      baseEnvIntensity: 1.2,
    };
    this.groupMaterials.get('rk3576_core').push(socMat);

    const soc = this._tagMesh(
      new THREE.Mesh(new THREE.BoxGeometry(0.024, 0.0032, 0.024), socMat),
      'rk3576_core',
      false
    );
    soc.position.set(0, 0.0032, 0.006);
    g.add(soc);

    // 4GB LPDDR4X & 32GB eMMC packages
    const ram = this._tagMesh(
      new THREE.Mesh(
        new THREE.BoxGeometry(0.015, 0.0024, 0.011),
        this._mat('rk3576_core', 'titaniumDark')
      ),
      'rk3576_core',
      false
    );
    ram.position.set(-0.018, 0.0028, 0.026);
    g.add(ram);

    const emmc = this._tagMesh(
      new THREE.Mesh(
        new THREE.BoxGeometry(0.014, 0.0024, 0.013),
        this._mat('rk3576_core', 'titaniumDark')
      ),
      'rk3576_core',
      false
    );
    emmc.position.set(0.018, 0.0028, 0.026);
    g.add(emmc);

    // Flat copper heatpipe & machined heatsink block bridging SoC to top louvers
    const heatpipe = this._tagMesh(
      new THREE.Mesh(
        createChamferBoxGeo(0.014, 0.0022, 0.068, 0.003, 0.0006),
        this._mat('rk3576_core', 'copperStator')
      ),
      'rk3576_core',
      false
    );
    heatpipe.position.set(0, 0.0054, -0.004);
    g.add(heatpipe);

    // Dual MIPI-CSI ribbon connectors (for OV13B10 + OV9281)
    for (const sx of [-0.016, 0.016]) {
      const csi = this._tagMesh(
        new THREE.Mesh(
          new THREE.BoxGeometry(0.012, 0.0026, 0.0042),
          this._mat('rk3576_core', 'cncSilver')
        ),
        'rk3576_core',
        false
      );
      csi.position.set(sx, 0.0028, 0.043);
      g.add(csi);
    }
  }

  /* ---------------- 1c & 6. Removable RK3576 Top Cover + Power/RGB LED ---------------- */

  _buildTopCoverAndPowerLink() {
    const g = this.topCoverGroup;

    // Removable sculpted upper deck
    const lidGeo = createMonocoqueHullGeo(0.062, 0.084, 0.070, 0.104, 0.098, 0.022, 0.004);
    const lid = this._tagMesh(
      new THREE.Mesh(lidGeo, this._mat('rk3576_core', 'carbonBody')),
      'rk3576_core'
    );
    lid.position.set(0, 0.085, 0.003);
    g.add(lid);
    this._addCadEdges(lid, 'rk3576_core', 30, 0.20);

    // Recessed anodized titanium radiator bay in center of top cover
    const ventFrame = this._tagMesh(
      new THREE.Mesh(
        createChamferBoxGeo(0.048, 0.0045, 0.064, 0.006, 0.0012),
        this._mat('rk3576_core', 'titaniumDark')
      ),
      'rk3576_core'
    );
    ventFrame.position.set(0, 0.1058, 0.014);
    g.add(ventFrame);

    // 8 precision angled radiator louver fins
    for (let i = 0; i < 8; i++) {
      const louver = this._tagMesh(
        new THREE.Mesh(
          new THREE.BoxGeometry(0.039, 0.0032, 0.0032),
          this._mat('rk3576_core', 'cncSilver')
        ),
        'rk3576_core'
      );
      louver.position.set(0, 0.1076, 0.038 - i * 0.0068);
      louver.rotation.x = -0.38;
      g.add(louver);
    }

    // Silkscreen decal overlay on top deck
    const decalMat = new THREE.MeshBasicMaterial({
      map: this.topDecalTex,
      transparent: true,
      opacity: 0.92,
      depthWrite: false,
    });
    const decalPlane = new THREE.Mesh(new THREE.PlaneGeometry(0.074, 0.175), decalMat);
    decalPlane.rotation.x = -Math.PI / 2;
    decalPlane.position.set(0, 0.1074, 0.008);
    g.add(decalPlane);

    // 4 micro hex fasteners holding the removable RK3576 lid
    for (const [sx, sz] of [[-1, 1], [1, 1], [-1, -1], [1, -1]]) {
      const bolt = this._tagMesh(
        new THREE.Mesh(
          new THREE.CylinderGeometry(0.0022, 0.0022, 0.0025, 6),
          this._mat('rk3576_core', 'cncSilver')
        ),
        'rk3576_core',
        false
      );
      bolt.position.set(sx * 0.030, 0.1068, 0.010 + sz * 0.056);
      g.add(bolt);
    }

    /* ---- 6. Top Tactical Power Button & Dual RGB Status Indicator ('power_link') ---- */
    this.powerModuleGroup = new THREE.Group();
    this.powerModuleGroup.position.set(0, 0.1072, -0.052);
    g.add(this.powerModuleGroup);

    // CNC chamfered outer button housing
    const btnHousing = this._tagMesh(
      new THREE.Mesh(
        createChamferBoxGeo(0.034, 0.0052, 0.030, 0.008, 0.0014),
        this._mat('power_link', 'titaniumDark')
      ),
      'power_link'
    );
    this.powerModuleGroup.add(btnHousing);
    this._addCadEdges(btnHousing, 'power_link', 30, 0.24);

    // Anodized bezel ring
    const bezelRing = this._tagMesh(
      new THREE.Mesh(
        new THREE.TorusGeometry(0.0086, 0.0014, 12, 28),
        this._mat('power_link', 'cncSilver')
      ),
      'power_link',
      false
    );
    bezelRing.rotation.x = Math.PI / 2;
    bezelRing.position.y = 0.0028;
    this.powerModuleGroup.add(bezelRing);

    // Tactile concave metallic power button
    const pwrBtn = this._tagMesh(
      new THREE.Mesh(
        new THREE.CylinderGeometry(0.0068, 0.0072, 0.0036, 24),
        this._mat('power_link', 'carbonBody')
      ),
      'power_link',
      false
    );
    pwrBtn.position.y = 0.0024;
    this.powerModuleGroup.add(pwrBtn);

    // Center illuminated power symbol jewel
    const pwrPip = this._tagMesh(
      new THREE.Mesh(new THREE.CylinderGeometry(0.0020, 0.0020, 0.0041, 16), this.ledMaterial),
      'power_link',
      false
    );
    pwrPip.position.y = 0.0026;
    this.powerModuleGroup.add(pwrPip);

    // Dual RGB LED diffuser light-pipes flanking the button
    for (const side of [-1, 1]) {
      const ledBar = this._tagMesh(
        new THREE.Mesh(
          createChamferBoxGeo(0.0032, 0.0028, 0.0175, 0.0014, 0.0005),
          this.ledMaterial
        ),
        'power_link',
        false
      );
      ledBar.position.set(side * 0.0124, 0.0028, 0);
      this.powerModuleGroup.add(ledBar);
    }

    // Rear telemetry link status LED arc
    const rearStatusStrip = this._tagMesh(
      new THREE.Mesh(
        createChamferBoxGeo(0.018, 0.0022, 0.0028, 0.001, 0.0004),
        this.ledMaterial
      ),
      'power_link',
      false
    );
    rearStatusStrip.position.set(0, 0.0026, -0.0118);
    this.powerModuleGroup.add(rearStatusStrip);

    // Local physical PointLight casting subtle RGB glow onto carbon louvers
    this.ledPointLight = new THREE.PointLight(0x10b981, 0.42, 0.36, 2.0);
    this.ledPointLight.position.set(0, 0.014, 0);
    this.powerModuleGroup.add(this.ledPointLight);
  }

  /* ---------------- 1d. Rear 2S Li-Ion Battery Bay & Latch ---------------- */

  _buildBatteryModule() {
    const g = this.batteryGroup;
    g.position.set(0, 0.064, -0.088);

    // 2S Li-Ion modular smart battery cartridge
    const pack = this._tagMesh(
      new THREE.Mesh(
        createChamferBoxGeo(0.056, 0.031, 0.056, 0.007, 0.0022),
        this._mat('chassis', 'carbonBody')
      ),
      'chassis'
    );
    g.add(pack);
    this._addCadEdges(pack, 'chassis', 32, 0.16);

    // Rear tactile release latch with serrated thumb ribs
    const latch = this._tagMesh(
      new THREE.Mesh(
        createChamferBoxGeo(0.028, 0.014, 0.010, 0.003, 0.0012),
        this._mat('chassis', 'geoscanAmber')
      ),
      'chassis'
    );
    latch.position.set(0, 0.002, -0.027);
    g.add(latch);

    for (let i = -1; i <= 1; i++) {
      const grip = this._tagMesh(
        new THREE.Mesh(
          new THREE.BoxGeometry(0.018, 0.0016, 0.0016),
          this._mat('chassis', 'titaniumDark')
        ),
        'chassis',
        false
      );
      grip.position.set(0, 0.002 + i * 0.0032, -0.0322);
      g.add(grip);
    }

    // Internal gold XT/blade contacts on front of battery (revealed during explode!)
    const connectorBlock = this._tagMesh(
      new THREE.Mesh(
        new THREE.BoxGeometry(0.022, 0.010, 0.006),
        this._mat('chassis', 'elastomer')
      ),
      'chassis',
      false
    );
    connectorBlock.position.set(0, -0.003, 0.029);
    g.add(connectorBlock);

    for (let p = -1.5; p <= 1.5; p += 1.0) {
      const pin = new THREE.Mesh(
        new THREE.BoxGeometry(0.0022, 0.0055, 0.0045),
        this._mat('chassis', 'goldPad')
      );
      pin.position.set(p * 0.0042, -0.003, 0.0315);
      g.add(pin);
    }
  }

  /* ---------------- 2. Integrated Ring Prop Guards & Arms ---------------- */

  _buildPropGuardsAndArms() {
    // Rotor coordinates: [x, z, hotspotGroup, startAngleDeg, arcSpanDeg]
    // Remember Three.js LatheGeometry angle: 0 = +X, 90° = -Z or +Z?
    // Let's verify LatheGeometry: x = r * sin(phi), z = r * cos(phi)!
    // Wait: in Three.js LatheGeometry:
    // phi = 0 -> (0, y, +r) (+Z, Forward!)
    // phi = PI/2 -> (+r, y, 0) (+X, Port/Left!)
    // phi = PI -> (0, y, -r) (-Z, Rear!)
    // phi = 3*PI/2 -> (-r, y, 0) (-X, Starboard/Right!)
    this.rotorCoords = [
      // Front-Left (+X, +Z): outward bisector = +45°, 240° arc = [-75° .. +165°]
      {
        name: 'FL',
        x: 0.105,
        z: 0.118,
        spinDir: -1,
        groupId: 'motors_front',
        arcStart: THREE.MathUtils.degToRad(-75),
        arcLen: THREE.MathUtils.degToRad(240),
      },
      // Front-Right (-X, +Z): outward bisector = +315°, 240° arc = [+195° .. +435°]
      {
        name: 'FR',
        x: -0.105,
        z: 0.118,
        spinDir: 1,
        groupId: 'motors_front',
        arcStart: THREE.MathUtils.degToRad(195),
        arcLen: THREE.MathUtils.degToRad(240),
      },
      // Rear-Left (+X, -Z): outward bisector = +135°, 240° arc = [+15° .. +255°]
      {
        name: 'RL',
        x: 0.105,
        z: -0.118,
        spinDir: 1,
        groupId: 'motors_rear',
        arcStart: THREE.MathUtils.degToRad(15),
        arcLen: THREE.MathUtils.degToRad(240),
      },
      // Rear-Right (-X, -Z): outward bisector = +225°, 240° arc = [+105° .. +345°]
      {
        name: 'RR',
        x: -0.105,
        z: -0.118,
        spinDir: -1,
        groupId: 'motors_rear',
        arcStart: THREE.MathUtils.degToRad(105),
        arcLen: THREE.MathUtils.degToRad(240),
      },
    ];

    const guardY = 0.072;
    const innerR = 0.072;
    const outerR = 0.0805;
    const ductH = 0.0185;

    for (const rc of this.rotorCoords) {
      const targetParent = this.propGuardsGroup;
      const gId = rc.groupId;

      // 1. Primary aerodynamic protective ring arc
      const arcGeo = createPropGuardArcGeo(innerR, outerR, ductH, rc.arcStart, rc.arcLen);
      const arcMesh = this._tagMesh(
        new THREE.Mesh(arcGeo, this._mat(gId, 'carbonGuard')),
        gId
      );
      arcMesh.position.set(rc.x, guardY, rc.z);
      targetParent.add(arcMesh);

      // Complete 360 thin lower safety rim completing the shrouded rotor ring
      const fullLowerRim = this._tagMesh(
        new THREE.Mesh(
          new THREE.TorusGeometry((innerR + outerR) * 0.5, 0.0022, 8, 48),
          this._mat(gId, 'carbonGuard')
        ),
        gId
      );
      fullLowerRim.rotation.x = Math.PI / 2;
      fullLowerRim.position.set(rc.x, guardY - ductH * 0.42, rc.z);
      targetParent.add(fullLowerRim);

      // 2. Outer impact bumper vertical stiffening ribs (4 per guard arc)
      for (let k = 0; k < 4; k++) {
        const phi = rc.arcStart + rc.arcLen * (0.16 + k * 0.225);
        const bx = rc.x + Math.sin(phi) * (outerR + 0.0012);
        const bz = rc.z + Math.cos(phi) * (outerR + 0.0012);
        const bumperRib = this._tagMesh(
          new THREE.Mesh(
            createChamferBoxGeo(0.0036, ductH + 0.0045, 0.0065, 0.0012, 0.0006),
            this._mat(gId, 'titaniumDark')
          ),
          gId,
          false
        );
        bumperRib.position.set(bx, guardY, bz);
        bumperRib.rotation.y = phi;
        targetParent.add(bumperRib);
      }

      // 3. Structural diagonal motor arm from central fuselage to motor hub
      const startX = Math.sign(rc.x) * 0.036;
      const startZ = Math.sign(rc.z) * 0.046;
      const dx = rc.x - startX;
      const dz = rc.z - startZ;
      const armLen = Math.hypot(dx, dz);
      const armYaw = Math.atan2(dx, dz);

      const armMesh = this._tagMesh(
        new THREE.Mesh(
          createChamferBoxGeo(0.0145, 0.0135, armLen + 0.012, 0.0035, 0.0015),
          this._mat(gId, 'carbonBody')
        ),
        gId
      );
      armMesh.position.set((startX + rc.x) * 0.5, 0.056, (startZ + rc.z) * 0.5);
      armMesh.rotation.y = armYaw;
      targetParent.add(armMesh);
      this._addCadEdges(armMesh, gId, 35, 0.16);

      // Under-arm aerodynamic I-beam stiffening web
      const armKeel = this._tagMesh(
        new THREE.Mesh(
          new THREE.BoxGeometry(0.0045, 0.007, armLen * 0.85),
          this._mat(gId, 'titaniumDark')
        ),
        gId,
        false
      );
      armKeel.position.set((startX + rc.x) * 0.5, 0.0475, (startZ + rc.z) * 0.5);
      armKeel.rotation.y = armYaw;
      targetParent.add(armKeel);

      // 4. Four radial stator-to-duct stiffening struts under each rotor
      for (let s = 0; s < 4; s++) {
        const sPhi = rc.arcStart + rc.arcLen * (0.12 + s * 0.25);
        const rMid = (0.015 + innerR) * 0.5;
        const strutLen = innerR - 0.014;
        const strut = this._tagMesh(
          new THREE.Mesh(
            new THREE.BoxGeometry(0.0032, 0.0055, strutLen),
            this._mat(gId, 'carbonGuard')
          ),
          gId
        );
        strut.position.set(
          rc.x + Math.sin(sPhi) * rMid,
          0.060,
          rc.z + Math.cos(sPhi) * rMid
        );
        strut.rotation.y = sPhi;
        targetParent.add(strut);
      }
    }

    // 5. Longitudinal side truss beams bridging front & rear guard rings (signature Pioneer Mini 2 waist!)
    for (const side of [-1, 1]) {
      const bridgeOuter = this._tagMesh(
        new THREE.Mesh(
          createChamferBoxGeo(0.0068, 0.015, 0.098, 0.002, 0.001),
          this._mat('chassis', 'carbonGuard')
        ),
        'chassis'
      );
      bridgeOuter.position.set(side * (0.105 + outerR - 0.004), guardY, 0);
      this.propGuardsGroup.add(bridgeOuter);

      // Inner diagonal truss braces tying side beam into central monocoque
      for (const fSign of [-1, 1]) {
        const braceGroupId = fSign > 0 ? 'motors_front' : 'motors_rear';
        const brace = this._tagMesh(
          new THREE.Mesh(
            new THREE.BoxGeometry(0.0042, 0.009, 0.046),
            this._mat(braceGroupId, 'carbonGuard')
          ),
          braceGroupId,
          false
        );
        brace.position.set(side * 0.164, guardY - 0.002, fSign * 0.024);
        brace.rotation.y = side * fSign * 0.42;
        this.propGuardsGroup.add(brace);
      }
    }

    // Rear bumper cross-tie bar protecting battery bay between RL & RR guards
    const rearTie = this._tagMesh(
      new THREE.Mesh(
        createChamferBoxGeo(0.068, 0.011, 0.0065, 0.002, 0.0008),
        this._mat('motors_rear', 'carbonGuard')
      ),
      'motors_rear'
    );
    rearTie.position.set(0, guardY - 0.001, -0.146);
    this.propGuardsGroup.add(rearTie);
  }

  /* ---------------- 3. 4 Brushless Motors & Dual-Mode Propellers ---------------- */

  _buildMotorsAndPropellers() {
    const bladeGeoCW = createTwistedPropellerGeo(0.066, 1);
    const bladeGeoCCW = createTwistedPropellerGeo(0.066, -1);

    // Turned CNC motor bell profile via LatheGeometry
    const bellPts = [
      new THREE.Vector2(0.0148, 0.0085),
      new THREE.Vector2(0.0156, 0.0095),
      new THREE.Vector2(0.0156, 0.0158),
      new THREE.Vector2(0.0136, 0.0182),
      new THREE.Vector2(0.0052, 0.0186),
      new THREE.Vector2(0.0052, 0.0168),
      new THREE.Vector2(0.0132, 0.0164),
      new THREE.Vector2(0.0142, 0.0085),
    ];
    const bellTopGeo = new THREE.LatheGeometry(bellPts, 32);

    for (const rc of this.rotorCoords) {
      const parentGroup = rc.z > 0 ? this.motorsFrontGroup : this.motorsRearGroup;
      const gId = rc.groupId;

      const motorAssembly = new THREE.Group();
      motorAssembly.position.set(rc.x, 0.056, rc.z);
      parentGroup.add(motorAssembly);

      // CNC motor base mount plate + 4 micro M2 socket bolts
      const mountBase = this._tagMesh(
        new THREE.Mesh(
          new THREE.CylinderGeometry(0.0175, 0.019, 0.0055, 24),
          this._mat(gId, 'titaniumDark')
        ),
        gId
      );
      mountBase.position.y = 0.002;
      motorAssembly.add(mountBase);

      for (let b = 0; b < 4; b++) {
        const ba = (b / 4) * Math.PI * 2 + Math.PI / 4;
        const screw = this._tagMesh(
          new THREE.Mesh(
            new THREE.CylinderGeometry(0.0015, 0.0015, 0.0022, 8),
            this._mat(gId, 'cncSilver')
          ),
          gId,
          false
        );
        screw.position.set(Math.cos(ba) * 0.0135, -0.0012, Math.sin(ba) * 0.0135);
        motorAssembly.add(screw);
      }

      // Internal silicon-steel stator core
      const statorCore = this._tagMesh(
        new THREE.Mesh(
          new THREE.CylinderGeometry(0.0095, 0.0095, 0.012, 18),
          this._mat(gId, 'titaniumDark')
        ),
        gId,
        false
      );
      statorCore.position.y = 0.0105;
      motorAssembly.add(statorCore);

      // 12 individual gleaming copper stator winding bobbins visible inside motor windows!
      for (let c = 0; c < 12; c++) {
        const ca = (c / 12) * Math.PI * 2;
        const coil = this._tagMesh(
          new THREE.Mesh(
            new THREE.CylinderGeometry(0.0023, 0.0023, 0.0096, 10),
            this._mat(gId, 'copperStator')
          ),
          gId,
          false
        );
        coil.position.set(Math.cos(ca) * 0.0114, 0.0106, Math.sin(ca) * 0.0114);
        motorAssembly.add(coil);
      }

      // Lower magnet flux ring of rotor bell
      const lowerRing = this._tagMesh(
        new THREE.Mesh(
          new THREE.CylinderGeometry(0.0156, 0.0156, 0.0032, 28, 1, true),
          this._mat(gId, 'titaniumDark')
        ),
        gId
      );
      lowerRing.position.y = 0.0065;
      motorAssembly.add(lowerRing);

      // Rotating Rotor Group (Bell + Shaft + Spinner + Twisted Blades)
      const spinGroup = new THREE.Group();
      motorAssembly.add(spinGroup);

      // Upper CNC bell housing
      const bellTop = this._tagMesh(
        new THREE.Mesh(bellTopGeo, this._mat(gId, 'titaniumDark')),
        gId
      );
      spinGroup.add(bellTop);

      // 6 vertical bell pillars framing open ventilation cutouts showing copper windings
      for (let p = 0; p < 6; p++) {
        const pa = (p / 6) * Math.PI * 2;
        const pillar = this._tagMesh(
          new THREE.Mesh(
            new THREE.BoxGeometry(0.0028, 0.0072, 0.0018),
            this._mat(gId, 'titaniumDark')
          ),
          gId,
          false
        );
        pillar.position.set(Math.cos(pa) * 0.0148, 0.011, Math.sin(pa) * 0.0148);
        pillar.rotation.y = -pa + Math.PI / 2;
        spinGroup.add(pillar);
      }

      // Machined silver chamfer accent ring on motor shoulder
      const accentCollar = this._tagMesh(
        new THREE.Mesh(
          new THREE.TorusGeometry(0.0146, 0.00075, 8, 28),
          this._mat(gId, 'cncSilver')
        ),
        gId,
        false
      );
      accentCollar.rotation.x = Math.PI / 2;
      accentCollar.position.y = 0.0172;
      spinGroup.add(accentCollar);

      // Center propeller hub & conical anodized spinner nut (гайка-кок)
      const propHub = this._tagMesh(
        new THREE.Mesh(
          new THREE.CylinderGeometry(0.0076, 0.0082, 0.0068, 20),
          this._mat(gId, 'propBlade')
        ),
        gId
      );
      propHub.position.y = 0.022;
      spinGroup.add(propHub);

      const spinnerNut = this._tagMesh(
        new THREE.Mesh(
          new THREE.CylinderGeometry(0.0016, 0.0054, 0.0075, 18),
          this._mat(gId, 'cncSilver')
        ),
        gId
      );
      spinnerNut.position.y = 0.0285;
      spinGroup.add(spinnerNut);

      // Real 2-bladed sculpted propeller with pitch twist (individual material for RPM crossfade)
      const bladeMat = this._mat(gId, 'propBlade').clone();
      bladeMat.userData = Object.assign({}, this._mat(gId, 'propBlade').userData);
      this.groupMaterials.get(gId).push(bladeMat);

      const bladeMesh = this._tagMesh(
        new THREE.Mesh(rc.spinDir > 0 ? bladeGeoCW : bladeGeoCCW, bladeMat),
        gId
      );
      bladeMesh.position.y = 0.0225;
      // Offset parked blade angles aesthetically so all 4 don't look identically cloned
      spinGroup.rotation.y = rc.x > 0 ? (rc.z > 0 ? 0.58 : -0.42) : (rc.z > 0 ? -0.64 : 0.36);
      spinGroup.add(bladeMesh);

      // Custom GLSL radial motion-blur rotor disc (stationary mesh so world specular lobes stay anchored!)
      const blurMat = createRotorBlurShaderMaterial(rc.spinDir);
      const blurDisc = new THREE.Mesh(new THREE.PlaneGeometry(0.136, 0.136), blurMat);
      blurDisc.rotation.x = -Math.PI / 2;
      blurDisc.position.y = 0.023;
      blurDisc.renderOrder = 4;
      motorAssembly.add(blurDisc);

      this.rotors.push({
        name: rc.name,
        groupId: gId,
        spinDir: rc.spinDir,
        spinGroup,
        bladeMesh,
        bladeMat,
        blurDisc,
        blurMat,
      });
    }
  }

  /* ---------------- 2b. 4 Spring-Damped Landing Supports ---------------- */

  _buildLandingDampers() {
    // 4 landing legs under the motor pedestals: upper sleeve on chassisGroup,
    // lower piston + elastomer foot pad on feetRootGroup so touch-down compresses physically!
    for (const rc of this.rotorCoords) {
      const gId = rc.groupId;
      const footX = rc.x * 0.96;
      const footZ = rc.z * 0.96;

      // Upper outer damper cylinder attached to suspended chassis
      const upperSleeve = this._tagMesh(
        new THREE.Mesh(
          new THREE.CylinderGeometry(0.0056, 0.0050, 0.032, 14),
          this._mat(gId, 'titaniumDark')
        ),
        gId
      );
      upperSleeve.position.set(footX, 0.038, footZ);
      this.chassisGroup.add(upperSleeve);

      // Diagonal brace from inner arm to upper damper sleeve
      const brace = this._tagMesh(
        new THREE.Mesh(
          new THREE.CylinderGeometry(0.0022, 0.0026, 0.034, 10),
          this._mat(gId, 'carbonGuard')
        ),
        gId,
        false
      );
      brace.position.set(footX * 0.85, 0.042, footZ * 0.85);
      brace.rotation.z = Math.sign(footX) * 0.46;
      brace.rotation.x = -Math.sign(footZ) * 0.42;
      this.chassisGroup.add(brace);

      // Helical spring / elastomer bellows rings between sleeve & foot (scales vertically on compression!)
      const springGroup = new THREE.Group();
      springGroup.position.set(footX, 0.009, footZ);
      this.feetRootGroup.add(springGroup);

      for (let k = 0; k < 4; k++) {
        const coil = new THREE.Mesh(
          new THREE.TorusGeometry(0.0052, 0.0011, 8, 18),
          this._mat(gId, 'cncSilver')
        );
        coil.rotation.x = Math.PI / 2 + 0.12;
        coil.position.y = 0.003 + k * 0.0045;
        springGroup.add(coil);
      }

      // Telescopic chrome inner piston attached to foot pad
      const lowerPiston = this._tagMesh(
        new THREE.Mesh(
          new THREE.CylinderGeometry(0.0034, 0.0038, 0.034, 12),
          this._mat(gId, 'cncSilver')
        ),
        gId
      );
      lowerPiston.position.set(footX, 0.022, footZ);
      this.feetRootGroup.add(lowerPiston);

      // Splayed shock-absorbing elastomer foot pad resting flush on Y = 0.000
      const footPad = this._tagMesh(
        new THREE.Mesh(
          new THREE.CylinderGeometry(0.0082, 0.0108, 0.0065, 18),
          this._mat(gId, 'elastomer')
        ),
        gId
      );
      footPad.position.set(footX, 0.00325, footZ);
      this.feetRootGroup.add(footPad);

      const footCollar = new THREE.Mesh(
        new THREE.TorusGeometry(0.0084, 0.0010, 8, 18),
        this._mat(gId, 'geoscanAmber')
      );
      footCollar.rotation.x = Math.PI / 2;
      footCollar.position.set(footX, 0.0066, footZ);
      this.feetRootGroup.add(footCollar);

      this.dampers.push({ springGroup });
    }
  }

  /* ---------------- 4. Nose 1-Axis Servo Gimbal OV13B10 (13 MP) ---------------- */

  _buildNoseGimbalOV13B10() {
    const g = this.gimbalAssemblyGroup;
    g.position.set(0, 0.062, 0.114);

    // Upper anti-vibration mounting shelf + 4 micro rubber damper balls
    const upperPlate = this._tagMesh(
      new THREE.Mesh(
        createChamferBoxGeo(0.042, 0.0042, 0.026, 0.004, 0.001),
        this._mat('cam_main', 'carbonBody')
      ),
      'cam_main'
    );
    upperPlate.position.set(0, 0.0135, 0.010);
    g.add(upperPlate);

    for (const [sx, sz] of [[-1, -1], [1, -1], [-1, 1], [1, 1]]) {
      const ball = this._tagMesh(
        new THREE.Mesh(
          new THREE.SphereGeometry(0.0032, 12, 10),
          this._mat('cam_main', 'elastomer')
        ),
        'cam_main',
        false
      );
      ball.scale.y = 0.85;
      ball.position.set(sx * 0.015, 0.0095, 0.010 + sz * 0.0075);
      g.add(ball);
    }

    // Lower U-shaped CNC gimbal yoke bracket (П-образный кронштейн подвеса)
    // Open underneath so camera pitches cleanly from +30 deg down to -80 deg (-90 nadir)!
    const yokeBridge = this._tagMesh(
      new THREE.Mesh(
        createChamferBoxGeo(0.046, 0.0044, 0.024, 0.004, 0.001),
        this._mat('cam_main', 'titaniumDark')
      ),
      'cam_main'
    );
    yokeBridge.position.set(0, 0.0055, 0.014);
    g.add(yokeBridge);

    for (const side of [-1, 1]) {
      const yokeArm = this._tagMesh(
        new THREE.Mesh(
          createChamferBoxGeo(0.0046, 0.022, 0.022, 0.003, 0.001),
          this._mat('cam_main', 'titaniumDark')
        ),
        'cam_main'
      );
      yokeArm.position.set(side * 0.0215, -0.004, 0.024);
      g.add(yokeArm);

      // Pivot bearing cap
      const bearing = this._tagMesh(
        new THREE.Mesh(
          new THREE.CylinderGeometry(0.0042, 0.0042, 0.0032, 16),
          this._mat('cam_main', 'cncSilver')
        ),
        'cam_main',
        false
      );
      bearing.rotation.z = Math.PI / 2;
      bearing.position.set(side * 0.024, -0.008, 0.028);
      g.add(bearing);
    }

    // Micro digital servo actuator block & anodized servo horn linkage (серво-качалка)
    const servoBox = this._tagMesh(
      new THREE.Mesh(
        createChamferBoxGeo(0.0075, 0.014, 0.015, 0.0018, 0.0008),
        this._mat('cam_main', 'carbonBody')
      ),
      'cam_main',
      false
    );
    servoBox.position.set(0.0255, 0.001, 0.014);
    g.add(servoBox);

    this.servoHorn = this._tagMesh(
      new THREE.Mesh(
        createChamferBoxGeo(0.0022, 0.0044, 0.015, 0.0015, 0.0005),
        this._mat('cam_main', 'geoscanAmber')
      ),
      'cam_main',
      false
    );
    this.servoHorn.position.set(0.0278, -0.008, 0.028);
    g.add(this.servoHorn);

    // ---- Pivoting OV13B10 Camera Core (strictly calibrated pitch axis) ----
    this.gimbalPitchGroup = new THREE.Group();
    this.gimbalPitchGroup.position.set(0, -0.008, 0.028);
    g.add(this.gimbalPitchGroup);

    // CNC camera sensor block
    const camHousing = this._tagMesh(
      new THREE.Mesh(
        createChamferBoxGeo(0.035, 0.026, 0.024, 0.005, 0.0016),
        this._mat('cam_main', 'titaniumDark')
      ),
      'cam_main'
    );
    this.gimbalPitchGroup.add(camHousing);
    this._addCadEdges(camHousing, 'cam_main', 32, 0.24);

    // Rear finned aluminum radiator heatsink (ребристый радиатор)
    for (let f = 0; f < 6; f++) {
      const fin = this._tagMesh(
        new THREE.Mesh(
          new THREE.BoxGeometry(0.028, 0.0018, 0.0055),
          this._mat('cam_main', 'cncSilver')
        ),
        'cam_main',
        false
      );
      fin.position.set(0, -0.0085 + f * 0.0034, -0.0135);
      this.gimbalPitchGroup.add(fin);
    }

    // Stepped multi-element CNC lens barrel (pointing strictly along +Z!)
    const barrelPts = [
      new THREE.Vector2(0.0118, 0.010),
      new THREE.Vector2(0.0118, 0.016),
      new THREE.Vector2(0.0106, 0.0172),
      new THREE.Vector2(0.0106, 0.0225),
      new THREE.Vector2(0.0086, 0.0225),
      new THREE.Vector2(0.0076, 0.0185),
      new THREE.Vector2(0.0076, 0.012),
    ];
    const barrelGeo = new THREE.LatheGeometry(barrelPts, 32);
    barrelGeo.rotateX(Math.PI / 2); // Lathe +Y -> +Z forward optical axis
    const lensBarrel = this._tagMesh(
      new THREE.Mesh(barrelGeo, this._mat('cam_main', 'carbonBody')),
      'cam_main'
    );
    this.gimbalPitchGroup.add(lensBarrel);

    // Anodized tactical ring around objective muzzle
    const muzzleRing = this._tagMesh(
      new THREE.Mesh(
        new THREE.TorusGeometry(0.0104, 0.0009, 12, 32),
        this._mat('cam_main', 'geoscanAmber')
      ),
      'cam_main',
      false
    );
    muzzleRing.position.set(0, 0, 0.0222);
    this.gimbalPitchGroup.add(muzzleRing);

    // Internal deep optical iris & secondary AR-coated lens element
    const innerIris = new THREE.Mesh(
      new THREE.CircleGeometry(0.0075, 24),
      new THREE.MeshStandardMaterial({ color: 0x050910, roughness: 0.4, metalness: 0.3 })
    );
    innerIris.position.set(0, 0, 0.0165);
    this.gimbalPitchGroup.add(innerIris);

    const innerElement = new THREE.Mesh(
      new THREE.SphereGeometry(0.0062, 20, 14, 0, Math.PI * 2, 0, 0.58),
      this._mat('cam_main', 'opticalLens')
    );
    innerElement.rotation.x = Math.PI / 2;
    innerElement.position.set(0, 0, 0.0145);
    this.gimbalPitchGroup.add(innerElement);

    // Front convex AR-coated optical glass meniscus lens
    const frontLens = this._tagMesh(
      new THREE.Mesh(
        new THREE.SphereGeometry(0.0092, 24, 16, 0, Math.PI * 2, 0, 0.62),
        this._mat('cam_main', 'opticalLens')
      ),
      'cam_main',
      false
    );
    frontLens.rotation.x = Math.PI / 2;
    frontLens.position.set(0, 0, 0.0156);
    this.gimbalPitchGroup.add(frontLens);

    // Optical ray origin anchor (+Z is optical axis)
    this.camMainLensOrigin = new THREE.Object3D();
    this.camMainLensOrigin.position.set(0, 0, 0.023);
    this.gimbalPitchGroup.add(this.camMainLensOrigin);
  }

  /* ---------------- 5. Belly Optical Module OV9281 (-90°) + VI5300 ToF ---------------- */

  _buildBellyOpticsOV9281AndVI5300() {
    const g = this.bellyOpticsGroup;
    g.position.set(0, 0.0215, 0.010);

    // Detachable CNC bottom optical avionics plate
    const plate = this._tagMesh(
      new THREE.Mesh(
        createChamferBoxGeo(0.064, 0.0065, 0.098, 0.008, 0.0015),
        this._mat('cam_opt', 'titaniumDark')
      ),
      'cam_opt'
    );
    g.add(plate);
    this._addCadEdges(plate, 'cam_opt', 32, 0.24);

    // Silkscreen technical label on underside (-Y face)
    const silk = new THREE.Mesh(
      new THREE.PlaneGeometry(0.056, 0.088),
      new THREE.MeshBasicMaterial({
        map: this.bellySilkTex,
        transparent: true,
        opacity: 0.88,
        depthWrite: false,
      })
    );
    silk.rotation.x = Math.PI / 2;
    silk.position.set(0, -0.0034, 0);
    g.add(silk);

    // Protective raised CNC guard frame around sensors (защитная рамка)
    const frameBars = [
      [0, -0.0046, 0.035, 0.044, 0.0032, 0.0035],
      [0, -0.0046, -0.032, 0.044, 0.0032, 0.0035],
      [-0.0205, -0.0046, 0.0015, 0.0035, 0.0032, 0.070],
      [0.0205, -0.0046, 0.0015, 0.0035, 0.0032, 0.070],
    ];
    for (const [fx, fy, fz, fw, fh, fd] of frameBars) {
      const bar = this._tagMesh(
        new THREE.Mesh(
          new THREE.BoxGeometry(fw, fh, fd),
          this._mat('cam_opt', 'cncSilver')
        ),
        'cam_opt',
        false
      );
      bar.position.set(fx, fy, fz);
      g.add(bar);
    }

    // 4 corner micro Torx screws on bottom plate
    for (const [sx, sz] of [[-1, -1], [1, -1], [-1, 1], [1, 1]]) {
      const bolt = this._tagMesh(
        new THREE.Mesh(
          new THREE.CylinderGeometry(0.0022, 0.0022, 0.002, 8),
          this._mat('cam_opt', 'cncSilver')
        ),
        'cam_opt',
        false
      );
      bolt.position.set(sx * 0.024, -0.0036, sz * 0.040);
      g.add(bolt);
    }

    // ---- OV9281 (-90 deg Nadir) Global-Shutter Optical Flow Camera ----
    const ovGroup = new THREE.Group();
    ovGroup.position.set(0, -0.0032, 0.012);
    g.add(ovGroup);

    const ovBezel = this._tagMesh(
      new THREE.Mesh(
        new THREE.CylinderGeometry(0.0132, 0.0124, 0.0045, 28),
        this._mat('cam_opt', 'carbonBody')
      ),
      'cam_opt',
      false
    );
    ovBezel.position.y = -0.0014;
    ovGroup.add(ovBezel);

    const ovTrimRing = this._tagMesh(
      new THREE.Mesh(
        new THREE.TorusGeometry(0.0112, 0.0008, 10, 28),
        this._mat('cam_opt', 'cncSilver')
      ),
      'cam_opt',
      false
    );
    ovTrimRing.rotation.x = Math.PI / 2;
    ovTrimRing.position.y = -0.0036;
    ovGroup.add(ovTrimRing);

    // Recessed CMOS global-shutter die inside well
    const cmosDie = new THREE.Mesh(
      new THREE.PlaneGeometry(0.0096, 0.0064),
      new THREE.MeshStandardMaterial({ color: 0x0b2530, roughness: 0.25, metalness: 0.7 })
    );
    cmosDie.rotation.x = Math.PI / 2;
    cmosDie.position.y = -0.0015;
    ovGroup.add(cmosDie);

    // Curved AR-coated optical window facing -Y (-90 deg)
    const ovLens = this._tagMesh(
      new THREE.Mesh(
        new THREE.SphereGeometry(0.0102, 24, 16, 0, Math.PI * 2, 0, 0.56),
        this._mat('cam_opt', 'opticalLens')
      ),
      'cam_opt',
      false
    );
    ovLens.rotation.x = Math.PI; // Apex points strictly downward (-Y)
    ovLens.position.y = 0.0048;
    ovGroup.add(ovLens);

    // ---- VI5300 Laser ToF Rangefinder Micro-Module ----
    const tofGroup = new THREE.Group();
    tofGroup.position.set(0, -0.0032, -0.016);
    g.add(tofGroup);

    const tofHousing = this._tagMesh(
      new THREE.Mesh(
        createChamferBoxGeo(0.022, 0.0042, 0.012, 0.004, 0.0008),
        this._mat('cam_opt', 'carbonBody')
      ),
      'cam_opt',
      false
    );
    tofHousing.position.y = -0.0014;
    tofGroup.add(tofHousing);

    // Twin IR laser emitter + SPAD receiver micro-eyes behind ruby-IR coated window
    for (const sx of [-0.0046, 0.0046]) {
      const eyeRim = new THREE.Mesh(
        new THREE.TorusGeometry(0.0028, 0.00045, 8, 18),
        this._mat('cam_opt', 'goldPad')
      );
      eyeRim.rotation.x = Math.PI / 2;
      eyeRim.position.set(sx, -0.0036, 0);
      tofGroup.add(eyeRim);

      const irEye = this._tagMesh(
        new THREE.Mesh(
          new THREE.SphereGeometry(0.0026, 16, 12, 0, Math.PI * 2, 0, 0.65),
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
      // Vertical core stack axis (top cover <-> RK3576 <-> monocoque <-> belly optics)
      0, 0.11, 0.008, 0, -0.08, 0.008,
      // Forward gimbal axis
      0, 0.062, 0.11, 0, 0.062, 0.22,
      // Rear battery axis
      0, 0.064, -0.08, 0, 0.064, -0.20,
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

  /* ---------------- 6 Exact 3D Hotspots & Enlarged Raycast Colliders ---------------- */

  _buildHotspotAnchorsAndColliders() {
    const colliderMat = new THREE.MeshBasicMaterial({ visible: false });

    const registerHotspot = (id, parentGroup, localPos, colliderGeo, colliderOffset = null) => {
      const anchor = new THREE.Object3D();
      anchor.position.copy(localPos);
      anchor.name = `HotspotAnchor_${id}`;
      parentGroup.add(anchor);
      this.hotspotAnchors.set(id, anchor);

      const collider = new THREE.Mesh(colliderGeo, colliderMat);
      if (colliderOffset) collider.position.copy(colliderOffset);
      collider.userData.hotspotId = id;
      collider.userData.isHotspotCollider = true;
      anchor.add(collider);
      this.raycastTargets.push(collider);
    };

    // 1. 'power_link' — top tactical power button & dual RGB indicator
    registerHotspot(
      'power_link',
      this.topCoverGroup,
      new THREE.Vector3(0, 0.112, -0.052),
      new THREE.BoxGeometry(0.058, 0.032, 0.048)
    );

    // 2. 'cam_main' — front OV13B10 13MP camera on servo gimbal
    registerHotspot(
      'cam_main',
      this.gimbalAssemblyGroup,
      new THREE.Vector3(0, -0.006, 0.044),
      new THREE.BoxGeometry(0.068, 0.054, 0.062),
      new THREE.Vector3(0, 0.0, -0.012)
    );

    // 3. 'cam_opt' — bottom OV9281 (-90°) + VI5300 ToF module on belly
    registerHotspot(
      'cam_opt',
      this.bellyOpticsGroup,
      new THREE.Vector3(0, -0.008, 0.002),
      new THREE.BoxGeometry(0.086, 0.034, 0.116)
    );

    // 4. 'motors_front' — front left/right brushless motors & propellers
    // Anchor sits on front-left motor bell for crisp leader-line attachment,
    // plus a second collider covering front-right motor!
    registerHotspot(
      'motors_front',
      this.motorsFrontGroup,
      new THREE.Vector3(0.105, 0.080, 0.118),
      new THREE.BoxGeometry(0.145, 0.055, 0.145)
    );
    const frCollider = new THREE.Mesh(new THREE.BoxGeometry(0.145, 0.055, 0.145), colliderMat);
    frCollider.position.set(-0.105, 0.080, 0.118);
    frCollider.userData.hotspotId = 'motors_front';
    frCollider.userData.isHotspotCollider = true;
    this.motorsFrontGroup.add(frCollider);
    this.raycastTargets.push(frCollider);

    // 5. 'motors_rear' — rear left/right brushless motors & propellers
    registerHotspot(
      'motors_rear',
      this.motorsRearGroup,
      new THREE.Vector3(0.105, 0.080, -0.118),
      new THREE.BoxGeometry(0.145, 0.055, 0.145)
    );
    const rrCollider = new THREE.Mesh(new THREE.BoxGeometry(0.145, 0.055, 0.145), colliderMat);
    rrCollider.position.set(-0.105, 0.080, -0.118);
    rrCollider.userData.hotspotId = 'motors_rear';
    rrCollider.userData.isHotspotCollider = true;
    this.motorsRearGroup.add(rrCollider);
    this.raycastTargets.push(rrCollider);

    // 6. 'rk3576_core' — central RK3576 NPU compute block on top deck
    registerHotspot(
      'rk3576_core',
      this.topCoverGroup,
      new THREE.Vector3(0, 0.109, 0.016),
      new THREE.BoxGeometry(0.076, 0.030, 0.076)
    );
  }

  /* ---------------- Public Controls ---------------- */

  /**
   * Calibrated Geoscan Pioneer Mini 2 servo gimbal pitch:
   *  +10° ->  0° horizontal forward (+Z)
   *  -45° -> 55° pitched downward
   *  -80° -> 90° strictly downward into nadir (-90°)
   *  +30° -> 20° pitched above horizon
   */
  setGimbalAngle(deg) {
    this.targetGimbalDeg = clamp(Number.isFinite(Number(deg)) ? Number(deg) : 10, -80, 30);
  }

  _applyGimbalRotation(deg) {
    const depressionRad = THREE.MathUtils.degToRad(10.0 - deg);
    this.gimbalPitchGroup.rotation.x = depressionRad;
    if (this.servoHorn) {
      this.servoHorn.rotation.x = depressionRad * 0.65;
    }
  }

  /**
   * Sets user RGB color (0..1, or auto-normalizes 0..255 if > 1).
   * Passing null restores automatic flight-state breathing colors.
   */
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

  /**
   * Physical spring compression of the 4 landing damper legs (0..1).
   * Feet stay planted at local Y = 0 while suspended chassis dips downward.
   */
  setSpringCompression(compression01) {
    const c = clamp(compression01, 0, 1);
    this.springCompression = c;
    const travel = c * 0.017; // up to 17mm scaled stroke
    this.chassisGroup.position.y = -travel;
    const springScaleY = Math.max(0.38, 1.0 - c * 0.52);
    const springBulge = 1.0 + c * 0.14;
    for (const d of this.dampers) {
      d.springGroup.scale.set(springBulge, springScaleY, springBulge);
    }
  }

  /**
   * Exploded CAD architecture showcase (t in 0..1):
   * Smoothly separates top RK3576 cover, internal RK3576 PCB, prop guard frame,
   * front/rear motor groups, nose OV13B10 gimbal, rear 2S battery, and bottom OV9281+VI5300 plate.
   */
  setExplodeFactor(t) {
    const raw = clamp(Number(t) || 0, 0, 1);
    this.explodeFactor = raw;
    const e = raw * raw * (3 - 2 * raw); // smoothstep

    // Top cover lifts high to expose internal RK3576 NPU module
    this.topCoverGroup.position.set(0, e * 0.118, 0);
    // Internal RK3576 PCB floats halfway above monocoque
    this.rk3576BoardGroup.position.set(0, 0.081 + e * 0.054, 0.008);
    // Prop guard frame lifts upward off monocoque
    this.propGuardsGroup.position.set(0, e * 0.026, 0);
    // Front & rear motor assemblies lift coaxially out of rotor pedestals
    this.motorsFrontGroup.position.set(0, e * 0.068, 0);
    this.motorsRearGroup.position.set(0, e * 0.068, 0);
    // Nose OV13B10 servo gimbal slides forward along +Z
    this.gimbalAssemblyGroup.position.set(0, 0.062 - e * 0.010, 0.114 + e * 0.092);
    // Rear 2S Li-Ion battery slides aft out of bay along -Z
    this.batteryGroup.position.set(0, 0.064, -0.088 - e * 0.098);
    // Bottom OV9281 + VI5300 optical plate drops downward along -Y
    this.bellyOpticsGroup.position.set(0, 0.0215 - e * 0.082, 0.010);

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
    const q = new THREE.Quaternion();
    this.camMainLensOrigin.getWorldQuaternion(q);
    dirOut.set(0, 0, 1).applyQuaternion(q).normalize();
  }

  getBellyOpticsWorldPos(posOut) {
    this.camOptOrigin.getWorldPosition(posOut);
    return posOut;
  }

  /* ---------------- Per-Frame Animation Update ---------------- */

  update(dt, timeSec, targetRpmNorm = 0) {
    const safeDt = Math.min(0.05, Math.max(0.0001, dt));

    // 1. Smooth gimbal servo tracking (~180 deg/s physical response)
    this.gimbalDeg += (this.targetGimbalDeg - this.gimbalDeg) * Math.min(1, safeDt * 11.0);
    this._applyGimbalRotation(this.gimbalDeg);

    // 2. Dual-mode Propeller Physics & GLSL Radial Motion-Blur Crossfade
    this.rpmNorm = clamp(targetRpmNorm, 0, 1);
    const omega = this.rpmNorm * 58.0; // rad/s visual spin rate
    this.propPhase = (this.propPhase + omega * safeDt) % (Math.PI * 200);

    const focusedId = this.hoveredHotspot || this.activeHotspot;

    for (let i = 0; i < this.rotors.length; i++) {
      const r = this.rotors[i];
      if (this.rpmNorm > 0.002) {
        r.spinGroup.rotation.y += omega * safeDt * r.spinDir * (1.0 + (i % 2) * 0.03);
      }

      // Fade physical 2-blade mesh smoothly as motion-blur shader takes over
      const bladeAlpha = 1.0 - smoothstep(0.16, 0.72, this.rpmNorm) * 0.84;
      const useTrans = bladeAlpha < 0.995;
      if (r.bladeMat.transparent !== useTrans) {
        r.bladeMat.transparent = useTrans;
        r.bladeMat.depthWrite = !useTrans;
        r.bladeMat.needsUpdate = true;
      }
      r.bladeMat.opacity = bladeAlpha;
      r.bladeMesh.castShadow = this.rpmNorm < 0.55;

      // Update GLSL radial blur disc uniforms
      r.blurDisc.visible = this.rpmNorm > 0.06;
      r.blurMat.uniforms.uRpm.value = this.rpmNorm;
      r.blurMat.uniforms.uPhase.value = this.propPhase + i * 1.1;
      r.blurMat.uniforms.uTime.value = timeSec;
      r.blurMat.uniforms.uHighlight.value = this.groupHighlightState.get(r.groupId) || 0;
      const isOtherFocused = focusedId && focusedId !== r.groupId;
      r.blurMat.uniforms.uOpacityBoost.value = isOtherFocused ? 0.45 : 1.0;
    }

    // 3. Tactical RGB Status LED & Local PointLight Choreography
    let pulse = 1.0;
    if (this.customLedColor) {
      this.ledTargetColor.copy(this.customLedColor);
      pulse = 0.88 + 0.18 * Math.sin(timeSec * 3.2);
    } else if (this.flightMode === 'IN_SKY' || this.flightMode === 'ARMED') {
      // Tactical cyan/amber aviation double-strobe + breathing in flight
      const cycle = (timeSec * 1.35) % 1.0;
      const isAmberFlash = cycle > 0.82 && cycle < 0.92;
      if (isAmberFlash) {
        this.ledTargetColor.setHex(0xf59e0b);
        pulse = 1.45;
      } else {
        this.ledTargetColor.setHex(0x22d3ee);
        pulse = 0.82 + 0.28 * Math.sin(timeSec * 4.5);
      }
    } else {
      // Calm emerald breathing ON_LAND
      this.ledTargetColor.setHex(0x10b981);
      pulse = 0.68 + 0.34 * (0.5 + 0.5 * Math.sin(timeSec * 2.4));
    }

    this.ledCurrentColor.lerp(this.ledTargetColor, Math.min(1, safeDt * 12.0));
    this.ledMaterial.color.copy(this.ledCurrentColor);
    this.ledMaterial.emissive.copy(this.ledCurrentColor);
    this.ledMaterial.emissiveIntensity = 1.85 * pulse;
    if (this.ledPointLight) {
      this.ledPointLight.color.copy(this.ledCurrentColor);
      this.ledPointLight.intensity = 0.36 * pulse;
    }

    // 4. Hotspot Subsystem Highlight & Delicate Non-Target Dimming
    const hasSelection = Boolean(focusedId);
    const targetDim = hasSelection ? 1.0 : 0.0;
    this.globalDimFactor += (targetDim - this.globalDimFactor) * Math.min(1, safeDt * 10.0);

    const accentEmissive = new THREE.Color(0x2898c8);
    const activeEmissive = new THREE.Color(0x38bdf8);

    for (const [gid, matList] of this.groupMaterials.entries()) {
      const isHovered = this.hoveredHotspot === gid;
      const isActive = this.activeHotspot === gid;
      const targetHi = isHovered ? 1.0 : (isActive ? 0.85 : 0.0);
      const prevHi = this.groupHighlightState.get(gid) || 0;
      const hi = prevHi + (targetHi - prevHi) * Math.min(1, safeDt * 12.0);
      this.groupHighlightState.set(gid, hi);

      // Non-highlighted modules gently dim to ~50% brightness when a hotspot is active/hovered
      const dimAtten = lerp(1.0, 0.48, this.globalDimFactor * (1.0 - hi));

      for (const m of matList) {
        const ud = m.userData;
        if (!ud || !ud.baseColor) continue;
        m.color.copy(ud.baseColor).multiplyScalar(dimAtten * (1.0 + hi * 0.14));
        if (m.emissive) {
          m.emissive.copy(ud.baseEmissive).lerp(isActive ? activeEmissive : accentEmissive, hi);
          m.emissiveIntensity = lerp(ud.baseEmissiveIntensity, isHovered ? 0.32 : 0.24, hi);
        }
        if (m.envMapIntensity !== undefined) {
          m.envMapIntensity = ud.baseEnvIntensity * dimAtten * (1.0 + hi * 0.38);
        }
      }

      const lines = this.groupEdgeLines.get(gid) || [];
      for (const ln of lines) {
        const lud = ln.material.userData;
        ln.material.opacity = lerp(
          lud.baseOpacity * lerp(1.0, 0.38, this.globalDimFactor),
          0.74,
          hi
        );
        ln.material.color.copy(lud.baseColor).lerp(activeEmissive, hi * 0.85);
      }
    }
  }
}
