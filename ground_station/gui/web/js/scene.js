import * as THREE from '../vendor/three.module.min.js';
import { PioneerMini2Model, HOTSPOT_DEFS } from './drone_model.js';

/* ============================================================================
   TECH-TSUNDERE // GEOSCAN PIONEER MINI 2 — 3D TACTICAL STUDIO & CHOREOGRAPHY
   - 3.0 × 3.0 × 3.0 m GPS-denied safety cage & calibrated landing pad
   - Two-stage soft-landing entry (descent -> 0.55m micro-hover -> spring touchdown)
   - GLSL ground downwash shockwave ring + dust particles + contact shadow
   - 6 anatomical camera presets (including under-belly optical dive for OV9281/VI5300)
   - Live telemetry flight mirroring & scroll-driven CAD exploded view
   ============================================================================ */

const clamp = (v, lo, hi) => (v < lo ? lo : v > hi ? hi : v);
const clamp01 = (v) => (v < 0 ? 0 : v > 1 ? 1 : v);
const lerp = (a, b, t) => a + (b - a) * t;
const smoothstep = (e0, e1, x) => {
  const t = clamp01((x - e0) / Math.max(1e-6, e1 - e0));
  return t * t * (3 - 2 * t);
};
const easeOutCubic = (t) => 1 - Math.pow(1 - clamp01(t), 3);
const easeInOutCubic = (t) => {
  const x = clamp01(t);
  return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2;
};

/* ---------------- Studio Environment & Pad Procedural Textures ---------------- */

function createStudioEnvironment(renderer) {
  const w = 512;
  const h = 256;
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d');

  const bg = ctx.createLinearGradient(0, 0, 0, h);
  bg.addColorStop(0.0, '#1c2430');
  bg.addColorStop(0.45, '#11161e');
  bg.addColorStop(0.55, '#0a0d12');
  bg.addColorStop(1.0, '#05070a');
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, w, h);

  // Soft overhead industrial key strip
  const drawStrip = (x, y, sw, sh, col) => {
    const g = ctx.createRadialGradient(x + sw / 2, y + sh / 2, 2, x + sw / 2, y + sh / 2, Math.max(sw, sh) * 0.75);
    g.addColorStop(0, col);
    g.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = g;
    ctx.fillRect(x - sw * 0.25, y - sh * 0.25, sw * 1.5, sh * 1.5);
  };
  drawStrip(w * 0.14, h * 0.08, w * 0.24, h * 0.16, 'rgba(235, 244, 255, 0.92)');
  drawStrip(w * 0.58, h * 0.12, w * 0.26, h * 0.14, 'rgba(186, 220, 255, 0.65)');
  drawStrip(w * 0.82, h * 0.30, w * 0.14, h * 0.20, 'rgba(232, 93, 36, 0.28)');

  const tex = new THREE.CanvasTexture(canvas);
  tex.mapping = THREE.EquirectangularReflectionMapping;
  tex.colorSpace = THREE.SRGBColorSpace;
  const pmrem = new THREE.PMREMGenerator(renderer);
  const env = pmrem.fromEquirectangular(tex).texture;
  pmrem.dispose();
  tex.dispose();
  return env;
}

function createFallbackFloorTexture() {
  const s = 512;
  const c = document.createElement('canvas');
  c.width = s;
  c.height = s;
  const ctx = c.getContext('2d');
  ctx.fillStyle = '#12161c';
  ctx.fillRect(0, 0, s, s);
  const img = ctx.getImageData(0, 0, s, s);
  const d = img.data;
  for (let i = 0; i < d.length; i += 4) {
    const n = ((Math.sin(i * 12.9898) * 43758.5453) % 1) * 10 - 5;
    d[i] = clamp(18 + n, 8, 36);
    d[i + 1] = clamp(22 + n, 10, 40);
    d[i + 2] = clamp(28 + n, 12, 46);
    d[i + 3] = 255;
  }
  ctx.putImageData(img, 0, 0);
  const tex = new THREE.CanvasTexture(c);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(8, 8);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

function createTacticalPadDecalTexture() {
  const s = 1024;
  const c = document.createElement('canvas');
  c.width = s;
  c.height = s;
  const ctx = c.getContext('2d');
  ctx.clearRect(0, 0, s, s);

  const half = s / 2;
  const pxPerMeter = s / 3.0; // full 3.0 x 3.0 m pad

  ctx.save();
  ctx.translate(half, half);

  // Subtle sub-grid (0.25 m intervals)
  ctx.strokeStyle = 'rgba(148, 163, 184, 0.075)';
  ctx.lineWidth = 1;
  for (let m = -1.5; m <= 1.501; m += 0.25) {
    const p = m * pxPerMeter;
    ctx.beginPath();
    ctx.moveTo(p, -half);
    ctx.lineTo(p, half);
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(-half, p);
    ctx.lineTo(half, p);
    ctx.stroke();
  }

  // Primary 0.50 m tactical grid
  ctx.strokeStyle = 'rgba(148, 163, 184, 0.14)';
  ctx.lineWidth = 1.5;
  for (let m = -1.5; m <= 1.501; m += 0.5) {
    const p = m * pxPerMeter;
    ctx.beginPath();
    ctx.moveTo(p, -half);
    ctx.lineTo(p, half);
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(-half, p);
    ctx.lineTo(half, p);
    ctx.stroke();
  }

  // Outer 3.0 x 3.0 m cage boundary
  const outer = 1.485 * pxPerMeter;
  ctx.strokeStyle = 'rgba(203, 213, 225, 0.30)';
  ctx.lineWidth = 2.5;
  ctx.strokeRect(-outer, -outer, outer * 2, outer * 2);

  // Software geofence boundary (±1.05 m)
  const geo = 1.05 * pxPerMeter;
  ctx.strokeStyle = 'rgba(232, 93, 36, 0.55)';
  ctx.lineWidth = 2;
  ctx.setLineDash([14, 10]);
  ctx.strokeRect(-geo, -geo, geo * 2, geo * 2);
  ctx.setLineDash([]);

  // Corner brackets on geofence
  const bk = 28;
  ctx.strokeStyle = 'rgba(232, 93, 36, 0.90)';
  ctx.lineWidth = 3;
  for (const [sx, sy] of [[-1, -1], [1, -1], [-1, 1], [1, 1]]) {
    ctx.beginPath();
    ctx.moveTo(sx * geo, sy * geo - sy * bk);
    ctx.lineTo(sx * geo, sy * geo);
    ctx.lineTo(sx * geo - sx * bk, sy * geo);
    ctx.stroke();
  }

  // Central landing helipad rings
  const r1 = 0.34 * pxPerMeter;
  const r2 = 0.24 * pxPerMeter;
  ctx.strokeStyle = 'rgba(226, 232, 240, 0.36)';
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.arc(0, 0, r1, 0, Math.PI * 2);
  ctx.stroke();

  ctx.strokeStyle = 'rgba(56, 189, 248, 0.36)';
  ctx.lineWidth = 1.5;
  ctx.setLineDash([10, 12]);
  ctx.beginPath();
  ctx.arc(0, 0, r2, 0, Math.PI * 2);
  ctx.stroke();
  ctx.setLineDash([]);

  // Precision center reticle
  ctx.strokeStyle = 'rgba(226, 232, 240, 0.42)';
  ctx.lineWidth = 1.8;
  ctx.beginPath();
  ctx.moveTo(-26, 0);
  ctx.lineTo(-8, 0);
  ctx.moveTo(8, 0);
  ctx.lineTo(26, 0);
  ctx.moveTo(0, -26);
  ctx.lineTo(0, -8);
  ctx.moveTo(0, 8);
  ctx.lineTo(0, 26);
  ctx.stroke();

  // Forward heading arrow (+Z in 3D corresponds to +Y on unrotated UV if mapped cleanly; let's place heading toward +Z = canvas +Y)
  ctx.fillStyle = 'rgba(232, 93, 36, 0.86)';
  ctx.beginPath();
  ctx.moveTo(0, r1 + 26);
  ctx.lineTo(-11, r1 + 6);
  ctx.lineTo(11, r1 + 6);
  ctx.closePath();
  ctx.fill();

  // Stencil technical typography
  ctx.fillStyle = 'rgba(203, 213, 225, 0.52)';
  ctx.font = '600 16px "IBM Plex Mono", ui-monospace, monospace';
  ctx.textAlign = 'center';
  ctx.fillText('GEOSCAN PIONEER MINI 2 // PAD 01', 0, -r1 - 24);
  ctx.fillStyle = 'rgba(148, 163, 184, 0.42)';
  ctx.font = '500 13px "IBM Plex Mono", ui-monospace, monospace';
  ctx.fillText('CAGE 3.0 × 3.0 × 3.0 M · GEOFENCE ±1.05 M · FLU +X', 0, -r1 - 6);

  ctx.restore();

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 8;
  return tex;
}

function createContactShadowTexture() {
  const s = 256;
  const c = document.createElement('canvas');
  c.width = s;
  c.height = s;
  const ctx = c.getContext('2d');
  const g = ctx.createRadialGradient(s / 2, s / 2, s * 0.04, s / 2, s / 2, s * 0.48);
  g.addColorStop(0.0, 'rgba(0, 0, 0, 0.88)');
  g.addColorStop(0.45, 'rgba(0, 0, 0, 0.48)');
  g.addColorStop(0.78, 'rgba(0, 0, 0, 0.12)');
  g.addColorStop(1.0, 'rgba(0, 0, 0, 0.0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, s, s);
  return new THREE.CanvasTexture(c);
}

function createDownwashShaderMaterial() {
  return new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    uniforms: {
      uTime: { value: 0 },
      uIntensity: { value: 0 },
      uRadius: { value: 0.35 },
    },
    vertexShader: `
      varying vec2 vUv;
      void main() {
        vUv = uv * 2.0 - 1.0;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: `
      uniform float uTime;
      uniform float uIntensity;
      uniform float uRadius;
      varying vec2 vUv;
      void main() {
        float r = length(vUv);
        if (r > 1.0 || uIntensity <= 0.001) discard;
        float angle = atan(vUv.y, vUv.x);
        float wave1 = fract(r * 2.4 - uTime * 1.45);
        float ring1 = smoothstep(0.0, 0.18, wave1) * (1.0 - smoothstep(0.18, 0.62, wave1));
        float swirl = 0.5 + 0.5 * sin(angle * 6.0 - uTime * 8.0 + r * 10.0);
        float env = smoothstep(0.10, 0.28, r) * (1.0 - smoothstep(uRadius, 1.0, r));
        float alpha = (ring1 * 0.75 + 0.25 * swirl) * env * uIntensity * 0.34;
        vec3 col = mix(vec3(0.22, 0.74, 0.97), vec3(0.91, 0.36, 0.14), r * 0.55);
        gl_FragColor = vec4(col, alpha);
      }
    `,
  });
}

/* ---------------- Camera Focus Presets for All 6 Hotspots ---------------- */

const CAMERA_PRESETS = {
  overview: {
    az: 0.58,
    el: 0.33,
    dist: 0.78,
    target: [0.0, 0.065, 0.01],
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
    az: 0.34,
    el: 0.15,
    dist: 0.36,
    target: [-0.045, 0.056, 0.125],
    lift: 0.0,
  },
  cam_opt: {
    // Signature under-belly dive: drone lifts onto an inspection cushion while camera dives low and angles up at OV9281 + VI5300!
    az: 0.36,
    el: -0.22,
    dist: 0.32,
    target: [-0.03, 0.162, 0.012],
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

    // Landing timeline (~3.35 s to touchdown + 0.75 s rotor spindown)
    this.timeSec = 0;
    this.landingElapsed = 0;
    this.landingActive = true;
    this.landed = false;
    this._landedNotified = false;

    // Interactive orbit & focus state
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

    // Dynamic stage elements
    this.contactShadow = null;
    this.downwashMesh = null;
    this.downwashMat = null;
    this.dustPoints = null;
    this.dustPositions = null;
    this.dustSeeds = null;
    this.forwardConeMesh = null;
    this.wasteMarkersGroup = null;
    this._wasteMarkerPool = [];

    this.raycaster = new THREE.Raycaster();
    this.pointerNdc = new THREE.Vector2(-5, -5);
    this._tmpVec3 = new THREE.Vector3();
    this._rafId = 0;
    this._lastNow = 0;
  }

  init(canvasEl, callbacks = {}) {
    this.canvas = canvasEl;
    this.callbacks = { ...this.callbacks, ...callbacks };

    const renderer = new THREE.WebGLRenderer({
      canvas: canvasEl,
      antialias: true,
      alpha: false,
      powerPreference: 'high-performance',
    });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.08;
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer = renderer;

    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0x0b0e13);
    scene.fog = new THREE.FogExp2(0x0b0e13, 0.22);
    scene.environment = createStudioEnvironment(renderer);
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
    this.droneRig.add(this.droneModel.root);
    scene.add(this.droneRig);

    this._buildForwardCourseFrustum();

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
      const dt = Math.min(0.05, Math.max(0.001, (now - this._lastNow) / 1000));
      this._lastNow = now;
      this._step(dt);
    };
    this._rafId = requestAnimationFrame(tick);
    return this;
  }

  _buildStudioLights() {
    const hemi = new THREE.HemisphereLight(0xdbeafe, 0x1e293b, 0.72);
    this.scene.add(hemi);

    const key = new THREE.DirectionalLight(0xf8fafc, 2.55);
    key.position.set(1.4, 2.6, 1.5);
    key.castShadow = true;
    key.shadow.mapSize.set(2048, 2048);
    key.shadow.camera.near = 0.2;
    key.shadow.camera.far = 7.5;
    const d = 1.25;
    key.shadow.camera.left = -d;
    key.shadow.camera.right = d;
    key.shadow.camera.top = d;
    key.shadow.camera.bottom = -d;
    key.shadow.bias = -0.0004;
    key.shadow.normalBias = 0.008;
    this.scene.add(key);

    // Cool tactical rim light
    const rim = new THREE.DirectionalLight(0x38bdf8, 1.05);
    rim.position.set(-1.6, 1.1, -1.8);
    this.scene.add(rim);

    // Subtle industrial warm edge kick
    const kick = new THREE.DirectionalLight(0xe85d24, 0.42);
    kick.position.set(1.8, 0.55, -1.2);
    this.scene.add(kick);

    // Under-belly optical inspection fill light (illuminates OV9281 & VI5300 when camera dives low!)
    this.bellyLight = new THREE.PointLight(0xbae6fd, 0.55, 1.2);
    this.bellyLight.position.set(0, 0.02, 0.04);
    this.scene.add(this.bellyLight);
  }

  _buildArenaAndCage() {
    // Extended studio floor
    const fallbackTex = createFallbackFloorTexture();
    const floorMat = new THREE.MeshStandardMaterial({
      color: 0xffffff,
      map: fallbackTex,
      roughness: 0.78,
      metalness: 0.14,
      envMapIntensity: 0.45,
    });

    const loader = new THREE.TextureLoader();
    loader.load(
      'textures/tactical_floor_grain.png',
      (tex) => {
        tex.wrapS = THREE.RepeatWrapping;
        tex.wrapT = THREE.RepeatWrapping;
        tex.repeat.set(9, 9);
        tex.colorSpace = THREE.SRGBColorSpace;
        tex.anisotropy = Math.min(8, this.renderer.capabilities.getMaxAnisotropy());
        floorMat.map = tex;
        floorMat.needsUpdate = true;
      },
      undefined,
      () => { /* fallback stays active offline */ }
    );

    const floor = new THREE.Mesh(new THREE.PlaneGeometry(16, 16), floorMat);
    floor.rotation.x = -Math.PI / 2;
    floor.receiveShadow = true;
    this.scene.add(floor);

    // 3.0 x 3.0 m Tactical Stencil Decal Plane
    const padDecal = new THREE.Mesh(
      new THREE.PlaneGeometry(3.0, 3.0),
      new THREE.MeshBasicMaterial({
        map: createTacticalPadDecalTexture(),
        transparent: true,
        opacity: 0.94,
        depthWrite: false,
      })
    );
    padDecal.rotation.x = -Math.PI / 2;
    padDecal.position.y = 0.0012;
    this.scene.add(padDecal);

    // 3.0 x 3.0 x 2.5 m Protective Net Cage Volume Frame
    const cageGroup = new THREE.Group();
    const half = 1.5;
    const height = 2.5;
    const framePts = [
      // 4 vertical corner posts
      -half, 0, -half, -half, height, -half,
      half, 0, -half, half, height, -half,
      half, 0, half, half, height, half,
      -half, 0, half, -half, height, half,
      // Top perimeter
      -half, height, -half, half, height, -half,
      half, height, -half, half, height, half,
      half, height, half, -half, height, half,
      -half, height, half, -half, height, -half,
    ];
    // Subtle horizontal net strands on back walls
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
    const cageLines = new THREE.LineSegments(
      cageGeo,
      new THREE.LineBasicMaterial({ color: 0x64748b, transparent: true, opacity: 0.16, depthWrite: false })
    );
    cageGroup.add(cageLines);
    this.scene.add(cageGroup);

    // Dynamic Contact Shadow directly beneath the drone
    this.contactShadow = new THREE.Mesh(
      new THREE.PlaneGeometry(0.56, 0.56),
      new THREE.MeshBasicMaterial({
        map: createContactShadowTexture(),
        transparent: true,
        opacity: 0.72,
        depthWrite: false,
      })
    );
    this.contactShadow.rotation.x = -Math.PI / 2;
    this.contactShadow.position.y = 0.0022;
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
      this.dustSeeds[i * 3] = Math.random() * Math.PI * 2; // angle
      this.dustSeeds[i * 3 + 1] = Math.random(); // radial phase
      this.dustSeeds[i * 3 + 2] = 0.4 + Math.random() * 0.8; // speed
    }
    const pGeo = new THREE.BufferGeometry();
    pGeo.setAttribute('position', new THREE.BufferAttribute(this.dustPositions, 3));
    this.dustMat = new THREE.PointsMaterial({
      color: 0x94a3b8,
      size: 0.007,
      transparent: true,
      opacity: 0.0,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    });
    this.dustPoints = new THREE.Points(pGeo, this.dustMat);
    this.scene.add(this.dustPoints);
  }

  _buildForwardCourseFrustum() {
    // Subtle volumetric forward radar cone attached to nose camera (+10° course)
    const coneGeo = new THREE.ConeGeometry(0.18, 0.52, 4, 1, true);
    coneGeo.rotateY(Math.PI / 4);
    coneGeo.rotateX(Math.PI / 2);
    coneGeo.translate(0, 0, 0.28);
    const edges = new THREE.EdgesGeometry(coneGeo);
    this.forwardConeMesh = new THREE.LineSegments(
      edges,
      new THREE.LineBasicMaterial({ color: 0x38bdf8, transparent: true, opacity: 0.0, depthWrite: false })
    );
    this.forwardConeMesh.position.set(0, 0.056, 0.14);
    this.droneRig.add(this.forwardConeMesh);
  }

  /* ---------------- Public Choreography & Control API ---------------- */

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
    this.orbit.targetAz = CAMERA_PRESETS.overview.az;
    this.orbit.targetEl = CAMERA_PRESETS.overview.el;
    this.orbit.targetDist = CAMERA_PRESETS.overview.dist;
    this.camLookGoal.set(...CAMERA_PRESETS.overview.target);
    if (this.droneModel) {
      this.droneModel.setFlightMode('IN_SKY');
      this.droneModel.setSpringCompression(0);
    }
  }

  focusHotspot(idOrNull) {
    const key = idOrNull && CAMERA_PRESETS[idOrNull] ? idOrNull : null;
    this.focusedHotspot = key;
    const preset = CAMERA_PRESETS[key || 'overview'];
    this.orbit.targetAz = preset.az;
    this.orbit.targetEl = preset.el;
    this.orbit.targetDist = preset.dist;
    this.camLookGoal.set(...preset.target);
    if (this.droneModel) {
      this.droneModel.setHotspotState(this.hoveredHotspot, this.focusedHotspot);
    }
  }

  setHoveredHotspot(idOrNull) {
    this._externalHoverId = idOrNull || null;
    this.hoveredHotspot = this._externalHoverId || this._raycastHoverId || null;
    if (this.droneModel) {
      this.droneModel.setHotspotState(this.hoveredHotspot, this.focusedHotspot);
    }
  }

  setGimbalAngle(deg) {
    if (this.droneModel) {
      this.droneModel.setGimbalAngle(deg);
    }
  }

  setLedColor(r, g, b) {
    if (this.droneModel) {
      this.droneModel.setLedColor(r, g, b);
    }
  }

  setLiveSync(enabled) {
    this.liveSyncEnabled = Boolean(enabled);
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
        // Model +Z is forward (+fwd); right of +Z when +Y is up is -X
        this.telemetryPos.set(-right * 0.65, alt * 0.42, fwd * 0.65);
      } else if (typeof d.dist_m === 'number' && this.telemetryAirborne) {
        this.telemetryPos.set(0, clamp(d.dist_m, 0, 2.2) * 0.42, 0);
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

    // Update 3D waste markers on arena floor
    const items = (v && Array.isArray(v.live_map_items)) ? v.live_map_items : [];
    this._sync3dWasteMarkers(items);
  }

  _sync3dWasteMarkers(items) {
    if (!this.wasteMarkersGroup) return;
    const maxCount = Math.min(items.length, 40);
    while (this._wasteMarkerPool.length < maxCount) {
      const grp = new THREE.Group();
      const ring = new THREE.Mesh(
        new THREE.RingGeometry(0.022, 0.028, 24),
        new THREE.MeshBasicMaterial({ color: 0xe85d24, side: THREE.DoubleSide, transparent: true, opacity: 0.88 })
      );
      ring.rotation.x = -Math.PI / 2;
      const core = new THREE.Mesh(
        new THREE.CircleGeometry(0.008, 16),
        new THREE.MeshBasicMaterial({ color: 0x38bdf8, side: THREE.DoubleSide })
      );
      core.rotation.x = -Math.PI / 2;
      core.position.y = 0.0005;
      grp.add(ring, core);
      this.wasteMarkersGroup.add(grp);
      this._wasteMarkerPool.push(grp);
    }
    for (let i = 0; i < this._wasteMarkerPool.length; i++) {
      const marker = this._wasteMarkerPool[i];
      if (i < maxCount) {
        const it = items[i];
        const fwd = Number(it.fwd_m ?? it.y_m ?? 0) || 0;
        const right = Number(it.right_m ?? it.x_m ?? 0) || 0;
        marker.visible = true;
        marker.position.set(-right * 0.65, 0.0035, fwd * 0.65);
      } else {
        marker.visible = false;
      }
    }
  }

  setScrollExplode(progress01) {
    const p = clamp01(Number(progress01) || 0);
    this.explodeProgress = p;
    if (this.droneModel) {
      this.droneModel.setExplodeFactor(p);
    }
  }

  /* ---------------- Main Frame Loop & Kinematics ---------------- */

  _step(dt) {
    this.timeSec += dt;

    let posX = 0;
    let posY = 0;
    let posZ = 0;
    let rotX = 0;
    let rotY = 0;
    let rotZ = 0;
    let rpmNorm = 0;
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
        rpmNorm = lerp(0.95, 0.88, u);
        springComp = 0.0;
      } else if (t < 2.98) {
        // Stage 3: Final cushioned touchdown (Y: 0.225 -> 0.000)
        const u = easeInOutCubic((t - 2.28) / 0.70);
        posY = lerp(0.225, 0.0, u);
        rpmNorm = lerp(0.88, 0.76, u);
        springComp = smoothstep(0.82, 1.0, u) * 0.52;
      } else {
        // Touchdown spring damper settle & inertial rotor spindown
        const s = t - 2.98;
        posY = 0.0;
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
      // Post-landing interactive / live telemetry / exploded mode
      const preset = CAMERA_PRESETS[this.focusedHotspot || 'overview'];
      const wantLift = (!this.telemetryAirborne && this.explodeProgress < 0.05) ? (preset.lift || 0) : 0;
      const explodeLift = this.explodeProgress * 0.16;
      const targetLift = Math.max(wantLift, explodeLift);
      this.inspectionLift += (targetLift - this.inspectionLift) * Math.min(1, dt * 6.5);

      if (this.telemetryAirborne) {
        posX = lerp(this.droneRig.position.x, this.telemetryPos.x, Math.min(1, dt * 6.0));
        posY = lerp(this.droneRig.position.y, Math.max(0.08, this.telemetryPos.y), Math.min(1, dt * 6.0))
          + Math.sin(this.timeSec * 3.1) * 0.003;
        posZ = lerp(this.droneRig.position.z, this.telemetryPos.z, Math.min(1, dt * 6.0));
        rotY = lerp(this.droneRig.rotation.y, this.telemetryYawRad, Math.min(1, dt * 6.0));
        rotZ = lerp(this.droneRig.rotation.z, -this.telemetryRollRad, Math.min(1, dt * 8.0));
        rotX = lerp(this.droneRig.rotation.x, this.telemetryPitchRad, Math.min(1, dt * 8.0));
        rpmNorm = lerp(this.droneModel.rpmNorm, 0.94, Math.min(1, dt * 5.0));
        springComp = 0.0;
      } else if (this.telemetryArmed) {
        posY = this.inspectionLift;
        rpmNorm = lerp(this.droneModel.rpmNorm, 0.52, Math.min(1, dt * 4.0));
        springComp = this.inspectionLift > 0.01 ? 0.0 : 0.12;
      } else {
        posX = lerp(this.droneRig.position.x, 0, Math.min(1, dt * 7.0));
        posY = lerp(this.droneRig.position.y, this.inspectionLift, Math.min(1, dt * 7.0));
        posZ = lerp(this.droneRig.position.z, 0, Math.min(1, dt * 7.0));
        rotY = lerp(this.droneRig.rotation.y, this.explodeProgress * 0.55, Math.min(1, dt * 5.0));
        rotX = lerp(this.droneRig.rotation.x, 0, Math.min(1, dt * 7.0));
        rotZ = lerp(this.droneRig.rotation.z, 0, Math.min(1, dt * 7.0));
        rpmNorm = lerp(this.droneModel.rpmNorm, 0.0, Math.min(1, dt * 3.5));
        springComp = posY > 0.008 ? 0.0 : 0.12;
      }
    }

    this.droneRig.position.set(posX, posY, posZ);
    this.droneRig.rotation.set(rotX, rotY, rotZ);
    this.droneModel.setSpringCompression(springComp);
    this.droneModel.update(dt, this.timeSec, rpmNorm);

    // Forward course cone visibility
    if (this.forwardConeMesh) {
      const showCone = (this.telemetryAirborne || this.focusedHotspot === 'cam_main' || this.focusedHotspot === 'motors_rear')
        && this.droneModel.gimbalDeg >= -20;
      const targetConeOp = showCone ? 0.28 : 0.0;
      this.forwardConeMesh.material.opacity += (targetConeOp - this.forwardConeMesh.material.opacity) * Math.min(1, dt * 8.0);
    }

    // Contact shadow tightening as altitude -> 0
    if (this.contactShadow) {
      this.contactShadow.position.x = posX;
      this.contactShadow.position.z = posZ;
      const altFactor = clamp01(posY / 1.35);
      const sScale = lerp(0.84, 1.68, altFactor);
      this.contactShadow.scale.set(sScale, sScale, 1);
      this.contactShadow.material.opacity = lerp(0.82, 0.20, altFactor);
    }

    // Downwash shockwave ring & dust particles
    const washStrength = rpmNorm * (1.0 - smoothstep(0.05, 1.25, posY));
    if (this.downwashMat && this.downwashMesh) {
      this.downwashMesh.position.x = posX;
      this.downwashMesh.position.z = posZ;
      this.downwashMat.uniforms.uTime.value = this.timeSec;
      this.downwashMat.uniforms.uIntensity.value = washStrength;
      this.downwashMat.uniforms.uRadius.value = lerp(0.45, 0.85, clamp01(posY * 1.4));
    }
    this._updateDustParticles(dt, posX, posZ, washStrength);

    // Smooth damped camera orbit + parallax
    this._updateCamera(dt);

    // Render scene
    this.renderer.render(this.scene, this.camera);

    // Project all 6 3D hotspot anchors into CSS viewport coordinates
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
      });
    }
  }

  _updateDustParticles(dt, cx, cz, washStrength) {
    if (!this.dustPoints) return;
    this.dustMat.opacity = washStrength * 0.42;
    if (washStrength <= 0.01) return;

    const arr = this.dustPositions;
    const seeds = this.dustSeeds;
    const count = seeds.length / 3;
    for (let i = 0; i < count; i++) {
      let ang = seeds[i * 3] + dt * 1.6 * washStrength;
      let phase = (seeds[i * 3 + 1] + dt * seeds[i * 3 + 2] * (0.4 + washStrength)) % 1.0;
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
    const k = Math.min(1, dt * 5.2);
    this.mouseParallax.x += (this.mouseParallax.tx - this.mouseParallax.x) * Math.min(1, dt * 4.0);
    this.mouseParallax.y += (this.mouseParallax.ty - this.mouseParallax.y) * Math.min(1, dt * 4.0);

    // Add gentle editorial orbit offset when user scrolls through showcase
    const scrollAzOffset = this.explodeProgress * 0.65;
    const scrollDistBoost = 1.0 + this.explodeProgress * 0.24;

    this.orbit.az += (this.orbit.targetAz + scrollAzOffset - this.orbit.az) * k;
    this.orbit.el += (this.orbit.targetEl - this.orbit.el) * k;
    this.orbit.dist += (this.orbit.targetDist * scrollDistBoost - this.orbit.dist) * k;

    // Follow drone if airborne, or shift left cleanly during Editorial Showcase so 3D exploded CAD sits beside the right column!
    const explodeShiftX = this.explodeProgress * 0.16;
    const goalX = this.camLookGoal.x + explodeShiftX + (this.telemetryAirborne ? this.droneRig.position.x * 0.7 : 0);
    const goalY = this.camLookGoal.y + (this.telemetryAirborne ? this.droneRig.position.y * 0.85 : 0);
    const goalZ = this.camLookGoal.z + (this.telemetryAirborne ? this.droneRig.position.z * 0.7 : 0);

    this.camLookTarget.x += (goalX - this.camLookTarget.x) * k;
    this.camLookTarget.y += (goalY - this.camLookTarget.y) * k;
    this.camLookTarget.z += (goalZ - this.camLookTarget.z) * k;

    const az = this.orbit.az + this.mouseParallax.x * 0.055;
    const el = clamp(this.orbit.el + this.mouseParallax.y * 0.035, -0.26, 1.28);
    const r = this.orbit.dist;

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

  /* ---------------- Pointer, Orbit & Raycast Interaction ---------------- */

  resize() {
    if (!this.canvas || !this.renderer || !this.camera) return;
    const w = window.innerWidth;
    const h = window.innerHeight;
    this.renderer.setSize(w, h, false);
    this.camera.aspect = Math.max(0.2, w / Math.max(1, h));
    this.camera.updateProjectionMatrix();
  }

  _bindEvents() {
    window.addEventListener('resize', () => this.resize());

    let isDown = false;
    let downX = 0;
    let downY = 0;
    let prevX = 0;
    let prevY = 0;
    let movedDist = 0;

    this.canvas.addEventListener('pointerdown', (e) => {
      if (e.button !== undefined && e.button !== 0) return;
      isDown = true;
      downX = prevX = e.clientX;
      downY = prevY = e.clientY;
      movedDist = 0;
      try {
        this.canvas.setPointerCapture(e.pointerId);
      } catch (_) { /* ignore */ }
    });

    window.addEventListener('pointermove', (e) => {
      const vw = Math.max(1, window.innerWidth);
      const vh = Math.max(1, window.innerHeight);
      this.mouseParallax.tx = (e.clientX / vw) * 2 - 1;
      this.mouseParallax.ty = (e.clientY / vh) * 2 - 1;

      if (isDown) {
        const dx = e.clientX - prevX;
        const dy = e.clientY - prevY;
        prevX = e.clientX;
        prevY = e.clientY;
        movedDist += Math.hypot(dx, dy);
        this.orbit.targetAz -= dx * 0.0055;
        this.orbit.targetEl = clamp(this.orbit.targetEl + dy * 0.0042, -0.24, 1.22);
        return;
      }

      // Raycast hover only on canvas once landed
      if (!this.landed || e.target !== this.canvas) {
        if (this._raycastHoverId !== null) {
          this._raycastHoverId = null;
          this._syncHover();
        }
        return;
      }

      const hitId = this._pickHotspotAt(e.clientX, e.clientY);
      if (hitId !== this._raycastHoverId) {
        this._raycastHoverId = hitId;
        this.canvas.style.cursor = hitId ? 'pointer' : 'grab';
        this._syncHover();
      }
    });

    const finishPointer = (e) => {
      if (!isDown) return;
      isDown = false;
      if (this.landed && movedDist < 6 && e && e.target === this.canvas) {
        const hitId = this._pickHotspotAt(e.clientX, e.clientY)
          || this._pickNearestProjected(e.clientX, e.clientY, 34);
        if (hitId && typeof this.callbacks.onHotspotClick === 'function') {
          this.callbacks.onHotspotClick(hitId);
        }
      }
    };

    window.addEventListener('pointerup', finishPointer);
    window.addEventListener('pointercancel', () => { isDown = false; });

    this.canvas.addEventListener(
      'wheel',
      (e) => {
        // Allow page scroll to Editorial Engineering Showcase when holding Shift or near bottom,
        // or zoom camera smoothly when inside stage without scrolling past top
        if (window.scrollY > 16) return;
        if (Math.abs(e.deltaY) > 0 && e.ctrlKey) {
          e.preventDefault();
          this.orbit.targetDist = clamp(this.orbit.targetDist + e.deltaY * 0.0012, 0.28, 1.55);
        }
      },
      { passive: false }
    );
  }

  _syncHover() {
    const next = this._externalHoverId || this._raycastHoverId || null;
    if (next !== this.hoveredHotspot) {
      this.hoveredHotspot = next;
      if (this.droneModel) {
        this.droneModel.setHotspotState(this.hoveredHotspot, this.focusedHotspot);
      }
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
        if (obj.userData && obj.userData.hotspotId) return obj.userData.hotspotId;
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
