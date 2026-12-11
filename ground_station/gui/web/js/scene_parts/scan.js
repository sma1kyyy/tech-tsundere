import * as THREE from '../../vendor/three.module.min.js';

/* ============================================================================
   ЧИСТЫЕ ОПТИЧЕСКИЕ КОНУСЫ/ПИРАМИДЫ СКАНИРОВАНИЯ КАМЕР OV13B10 (MAIN) И OV9281 + VI5300 (OPT)
   - Никаких «веников» из белых полос и никакого пробивания пола под землю:
     каждый луч пирамиды геометрически обрезается по плоскости ковролина (y = 0.004 м)
     и сеткам клетки (±1.46 м).
   - cam_main (сервокамера OV13B10 -80°..+30°): аккуратная прямоугольная 16:10 пирамида
     поля зрения с мягким полупрозрачным оптическим объёмом, тонкими угловыми гранями,
     бегущим оптическим срезом и проекционной рамкой при наклоне на пол или сетку.
   - cam_opt (нижняя камера OV9281 -90° + лазерный дальномер VI5300 ToF): строго вертикальная
     пирамида от брюшка дрона ровно до ковролина + прямоугольная рамка захвата на полу
     с бегущей линией сканера, тонким лучом ToF и аккуратными угловыми рамками на 3D-мусоре.
   ============================================================================ */

const FLOOR_Y = 0.0040;
const CEIL_Y = 2.46;
const WALL_LIM = 1.46;

const clamp = (v, lo, hi) => (v < lo ? lo : v > hi ? hi : v);
const clamp01 = (v) => (v < 0 ? 0 : v > 1 ? 1 : v);

/* Расстояние от точки origin вдоль единичного луча dir до ближайшей границы клетки/пола */
function clipRayToCage(origin, dir, maxDist) {
  let tMin = maxDist;

  if (dir.y < -1e-4) {
    const tFloor = (FLOOR_Y - origin.y) / dir.y;
    if (tFloor > 0.015 && tFloor < tMin) tMin = tFloor;
  } else if (dir.y > 1e-4) {
    const tCeil = (CEIL_Y - origin.y) / dir.y;
    if (tCeil > 0.02 && tCeil < tMin) tMin = tCeil;
  }

  if (Math.abs(dir.x) > 1e-4) {
    const wx = dir.x > 0 ? WALL_LIM : -WALL_LIM;
    const tX = (wx - origin.x) / dir.x;
    if (tX > 0.04 && tX < tMin) tMin = tX;
  }

  if (Math.abs(dir.z) > 1e-4) {
    const wz = dir.z > 0 ? WALL_LIM : -WALL_LIM;
    const tZ = (wz - origin.z) / dir.z;
    if (tZ > 0.04 && tZ < tMin) tMin = tZ;
  }

  return Math.max(0.04, tMin);
}

/* Шейдер мягких полупрозрачных граней оптической пирамиды FOV */
function createPyramidVolumeMaterial() {
  return new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    side: THREE.DoubleSide,
    blending: THREE.NormalBlending,
    uniforms: {
      uOpacity: { value: 0 },
      uPulse: { value: 0 },
      uColorMain: { value: new THREE.Color(0x0284c7) },
      uColorAccent: { value: new THREE.Color(0x38bdf8) },
    },
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      void main() {
        vUv = uv;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      uniform float uOpacity;
      uniform float uPulse;
      uniform vec3 uColorMain;
      uniform vec3 uColorAccent;
      varying vec2 vUv;

      void main() {
        if (uOpacity <= 0.002) discard;
        // vUv.y: 0 у объектива -> 1 у дальней рамки; vUv.x: 0..1 по ширине грани
        float d = vUv.y;
        float edge = pow(abs(vUv.x - 0.5) * 2.0, 2.6);
        float nearBoost = (1.0 - smoothstep(0.0, 0.28, d)) * 0.30;
        float farFade = 1.0 - smoothstep(0.76, 1.0, d) * 0.42;

        float waveDist = d - uPulse;
        float scanWave = exp(-abs(waveDist) * 26.0) * 0.55;
        float wake = (waveDist < 0.0 && waveDist > -0.22)
          ? smoothstep(-0.22, 0.0, waveDist) * 0.16
          : 0.0;

        vec3 col = mix(uColorMain, uColorAccent, clamp(scanWave + edge * 0.45, 0.0, 1.0));
        float alpha = (0.075 + edge * 0.14 + nearBoost + scanWave + wake) * farFade * uOpacity;
        if (alpha <= 0.002) discard;
        gl_FragColor = vec4(col, clamp(alpha, 0.0, 0.55));
      }
    `,
  });
}

/* Шейдер тонкого бегущего оптического среза внутри пирамиды cam_main */
function createScanSliceMaterial() {
  return new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    side: THREE.DoubleSide,
    blending: THREE.NormalBlending,
    uniforms: {
      uOpacity: { value: 0 },
      uTime: { value: 0 },
    },
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      void main() {
        vUv = uv;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      uniform float uOpacity;
      uniform float uTime;
      varying vec2 vUv;

      void main() {
        if (uOpacity <= 0.002) discard;
        vec2 p = vUv * 2.0 - 1.0;
        vec2 ap = abs(p);
        float box = max(ap.x, ap.y);

        float border = smoothstep(0.955, 0.992, box);
        float cornerZone = step(0.76, ap.x) * step(0.72, ap.y);
        float corners = smoothstep(0.92, 0.955, box) * cornerZone;

        // Тонкое центральное перекрестие визира
        float r = length(p * vec2(1.35, 1.0));
        float ring = smoothstep(0.16, 0.18, r) * (1.0 - smoothstep(0.19, 0.21, r));
        float ticks = ((1.0 - smoothstep(0.0, 0.014, ap.x)) * step(ap.y, 0.28) +
                       (1.0 - smoothstep(0.0, 0.018, ap.y)) * step(ap.x, 0.24)) * step(0.07, r);

        float raster = exp(-abs(p.y - sin(uTime * 2.6) * 0.82) * 20.0) * 0.24;

        vec3 cyan = vec3(0.04, 0.54, 0.84);
        vec3 accent = vec3(0.88, 0.36, 0.12);
        vec3 col = mix(cyan, accent, clamp(corners + ring * 0.65, 0.0, 1.0));

        float alpha = (0.035 + border * 0.62 + corners * 0.72 + ring * 0.52 + clamp(ticks, 0.0, 1.0) * 0.42 + raster) * uOpacity;
        if (alpha <= 0.003) discard;
        gl_FragColor = vec4(col, clamp(alpha, 0.0, 0.76));
      }
    `,
  });
}

/* Шейдер проекционной рамки сканирования на полу для нижней камеры OPT (-90° + VI5300 ToF) */
function createNadirFloorFootprintMaterial() {
  return new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    side: THREE.DoubleSide,
    blending: THREE.NormalBlending,
    uniforms: {
      uOpacity: { value: 0 },
      uTime: { value: 0 },
      uTofOffset: { value: new THREE.Vector2(0.0, -0.06) },
    },
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      void main() {
        vUv = uv;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      uniform float uOpacity;
      uniform float uTime;
      uniform vec2 uTofOffset;
      varying vec2 vUv;

      void main() {
        if (uOpacity <= 0.002) discard;
        vec2 p = vUv * 2.0 - 1.0;
        vec2 ap = abs(p);
        float box = max(ap.x, ap.y);
        if (box > 1.0) discard;

        // Чёткая тонкая внешняя рамка кадра OV9281 + угловые L-скобки
        float frame = smoothstep(0.968, 0.992, box);
        float cornerMask = step(0.76, ap.x) * step(0.74, ap.y);
        float brackets = smoothstep(0.935, 0.968, box) * cornerMask;

        // Деликатная сетка 4×4 оптического потока
        vec2 cell = fract(vUv * 4.0);
        vec2 cDist = min(cell, 1.0 - cell);
        float subGrid = (1.0 - smoothstep(0.006, 0.024, min(cDist.x, cDist.y))) * 0.22;

        // Одна спокойная бегущая полоса сканирования по кадру
        float sweep = sin(uTime * 2.1) * 0.90;
        float scanBar = exp(-abs(p.y - sweep) * 24.0) * 0.48;
        float scanTrail = (p.y < sweep && p.y > sweep - 0.28)
          ? smoothstep(sweep - 0.28, sweep, p.y) * 0.10
          : 0.0;

        // Точка и дальномерное кольцо лазерного сенсора высоты VI5300 ToF
        float rTof = length((p - uTofOffset) * vec2(1.25, 1.0));
        float tofDot = 1.0 - smoothstep(0.0, 0.042, rTof);
        float pingWave = fract(rTof * 3.0 - uTime * 1.45);
        float tofRing = smoothstep(0.0, 0.12, pingWave) * (1.0 - smoothstep(0.12, 0.36, pingWave))
          * (1.0 - smoothstep(0.16, 0.62, rTof));

        vec3 cyan = vec3(0.02, 0.50, 0.80);
        vec3 amber = vec3(0.88, 0.33, 0.08);
        float amberMix = clamp(brackets + tofDot + tofRing * 0.85, 0.0, 1.0);
        vec3 col = mix(cyan, amber, amberMix);

        float alpha = (
          0.032 +
          subGrid +
          frame * 0.58 +
          brackets * 0.86 +
          scanBar +
          scanTrail +
          tofRing * 0.44 +
          tofDot * 0.88
        ) * uOpacity;

        if (alpha <= 0.003) discard;
        gl_FragColor = vec4(col, clamp(alpha, 0.0, 0.86));
      }
    `,
  });
}

/* Геометрия плоской угловой 4-скобочной рамки выделения предмета мусора на полу */
function makeCornerBracketGeometry() {
  const s = 0.5;
  const b = 0.24;
  const pts = [];
  for (const sx of [-1, 1]) {
    for (const sy of [-1, 1]) {
      const cx = sx * s;
      const cz = sy * s;
      pts.push(cx, 0, cz, cx - sx * b, 0, cz);
      pts.push(cx, 0, cz, cx, 0, cz - sy * b);
    }
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(pts, 3));
  return geo;
}

const FRACTION_HEX = {
  plastic: 0x0284c7,
  metal: 0xd97706,
  paper: 0x059669,
  other: 0xe05a1e,
};

export function buildScanEffect() {
  const group = new THREE.Group();
  group.name = 'scan-effect';
  group.visible = false;

  /* ---------------- 1. Подсистема курсовой сервокамеры MAIN (OV13B10) ---------------- */
  const mainGroup = new THREE.Group();
  mainGroup.name = 'scan-main';
  mainGroup.visible = false;
  group.add(mainGroup);

  // 4 треугольные грани пирамиды (12 вершин в мировых координатах -> 0 искажений при подрезке о пол)
  const mainWallPos = new Float32Array(12 * 3);
  const mainWallUv = new Float32Array([
    0.5, 0, 0, 1, 1, 1,
    0.5, 0, 0, 1, 1, 1,
    0.5, 0, 0, 1, 1, 1,
    0.5, 0, 0, 1, 1, 1,
  ]);
  const mainWallGeo = new THREE.BufferGeometry();
  const mainWallPosAttr = new THREE.BufferAttribute(mainWallPos, 3);
  mainWallGeo.setAttribute('position', mainWallPosAttr);
  mainWallGeo.setAttribute('uv', new THREE.BufferAttribute(mainWallUv, 2));
  const mainVolMat = createPyramidVolumeMaterial();
  const mainWallMesh = new THREE.Mesh(mainWallGeo, mainVolMat);
  mainWallMesh.frustumCulled = false;
  mainWallMesh.renderOrder = 6;
  mainGroup.add(mainWallMesh);

  // 4 угловых ребра + 4 стороны дальней рамки + 4 стороны промежуточной рамки = 12 отрезков (24 вершины)
  const mainWirePos = new Float32Array(24 * 3);
  const mainWireGeo = new THREE.BufferGeometry();
  const mainWirePosAttr = new THREE.BufferAttribute(mainWirePos, 3);
  mainWireGeo.setAttribute('position', mainWirePosAttr);
  const mainWireMat = new THREE.LineBasicMaterial({
    color: 0x0284c7,
    transparent: true,
    opacity: 0,
    depthWrite: false,
  });
  const mainWireLines = new THREE.LineSegments(mainWireGeo, mainWireMat);
  mainWireLines.frustumCulled = false;
  mainWireLines.renderOrder = 7;
  mainGroup.add(mainWireLines);

  // 4 угловые оранжевые L-скобки на дальней рамке (8 отрезков = 16 вершин)
  const mainBrkPos = new Float32Array(16 * 3);
  const mainBrkGeo = new THREE.BufferGeometry();
  const mainBrkPosAttr = new THREE.BufferAttribute(mainBrkPos, 3);
  mainBrkGeo.setAttribute('position', mainBrkPosAttr);
  const mainBrkMat = new THREE.LineBasicMaterial({
    color: 0xe05a1e,
    transparent: true,
    opacity: 0,
    depthWrite: false,
  });
  const mainBrkLines = new THREE.LineSegments(mainBrkGeo, mainBrkMat);
  mainBrkLines.frustumCulled = false;
  mainBrkLines.renderOrder = 8;
  mainGroup.add(mainBrkLines);

  // Бегущая плоскость оптического среза (4 вершины с динамической подрезкой по полу)
  const slicePos = new Float32Array(4 * 3);
  const sliceUv = new Float32Array([0, 1, 1, 1, 1, 0, 0, 0]);
  const sliceGeo = new THREE.BufferGeometry();
  const slicePosAttr = new THREE.BufferAttribute(slicePos, 3);
  sliceGeo.setAttribute('position', slicePosAttr);
  sliceGeo.setAttribute('uv', new THREE.BufferAttribute(sliceUv, 2));
  sliceGeo.setIndex([0, 2, 1, 0, 3, 2]);
  const sliceMat = createScanSliceMaterial();
  const sliceMesh = new THREE.Mesh(sliceGeo, sliceMat);
  sliceMesh.frustumCulled = false;
  sliceMesh.renderOrder = 9;
  mainGroup.add(sliceMesh);

  /* ---------------- 2. Подсистема нижней камеры OPT (-90° OV9281 + VI5300 ToF) ---------------- */
  const optGroup = new THREE.Group();
  optGroup.name = 'scan-opt';
  optGroup.visible = false;
  group.add(optGroup);

  const optWallPos = new Float32Array(12 * 3);
  const optWallGeo = new THREE.BufferGeometry();
  const optWallPosAttr = new THREE.BufferAttribute(optWallPos, 3);
  optWallGeo.setAttribute('position', optWallPosAttr);
  optWallGeo.setAttribute('uv', new THREE.BufferAttribute(mainWallUv.slice(), 2));
  const optVolMat = createPyramidVolumeMaterial();
  const optWallMesh = new THREE.Mesh(optWallGeo, optVolMat);
  optWallMesh.frustumCulled = false;
  optWallMesh.renderOrder = 6;
  optGroup.add(optWallMesh);

  // 4 угловых луча от объектива OV9281 к углам рамки на ковролине (8 вершин)
  const optRayPos = new Float32Array(8 * 3);
  const optRayGeo = new THREE.BufferGeometry();
  const optRayPosAttr = new THREE.BufferAttribute(optRayPos, 3);
  optRayGeo.setAttribute('position', optRayPosAttr);
  const optRayMat = new THREE.LineBasicMaterial({
    color: 0x0284c7,
    transparent: true,
    opacity: 0,
    depthWrite: false,
  });
  const optRayLines = new THREE.LineSegments(optRayGeo, optRayMat);
  optRayLines.frustumCulled = false;
  optRayLines.renderOrder = 7;
  optGroup.add(optRayLines);

  // Тонкий вертикальный лазерный луч дальномера VI5300 ToF (строго от брюшка до пола)
  const tofPos = new Float32Array(6);
  const tofGeo = new THREE.BufferGeometry();
  const tofPosAttr = new THREE.BufferAttribute(tofPos, 3);
  tofGeo.setAttribute('position', tofPosAttr);
  const tofMat = new THREE.LineBasicMaterial({
    color: 0xe05a1e,
    transparent: true,
    opacity: 0,
    depthWrite: false,
  });
  const tofLine = new THREE.LineSegments(tofGeo, tofMat);
  tofLine.frustumCulled = false;
  tofLine.renderOrder = 8;
  optGroup.add(tofLine);

  // Прямоугольное пятно захвата OV9281 строго на плоскости ковролина
  const optFloorMat = createNadirFloorFootprintMaterial();
  const optFloorMesh = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), optFloorMat);
  optFloorMesh.rotation.x = -Math.PI * 0.5;
  optFloorMesh.position.y = FLOOR_Y;
  optFloorMesh.renderOrder = 5;
  optGroup.add(optFloorMesh);

  /* ---------------- 3. Подсветка обнаруженных 3D-предметов мусора в пятне скана ---------------- */
  const locksGroup = new THREE.Group();
  locksGroup.name = 'scan-target-locks';
  group.add(locksGroup);

  const bracketGeo = makeCornerBracketGeometry();
  const lockPool = [];
  const MAX_LOCKS = 14;
  for (let i = 0; i < MAX_LOCKS; i++) {
    const mat = new THREE.LineBasicMaterial({
      color: 0x0284c7,
      transparent: true,
      opacity: 0,
      depthWrite: false,
    });
    const seg = new THREE.LineSegments(bracketGeo, mat);
    seg.position.y = FLOOR_Y + 0.0012;
    seg.visible = false;
    seg.renderOrder = 8;
    locksGroup.add(seg);
    lockPool.push({ mesh: seg, mat });
  }

  /* ---------------- Состояние и рабочие векторы без аллокаций в кадре ---------------- */
  let activeMode = null; // 'main' | 'opt' | null
  let mainAmt = 0;
  let optAmt = 0;
  let intensityMul = 1.0;
  let timeAcc = 0;

  const vDir = new THREE.Vector3();
  const vRight = new THREE.Vector3();
  const vUp = new THREE.Vector3();
  const vRay = new THREE.Vector3();
  const corners = [
    new THREE.Vector3(),
    new THREE.Vector3(),
    new THREE.Vector3(),
    new THREE.Vector3(),
  ];
  const sliceCorners = [
    new THREE.Vector3(),
    new THREE.Vector3(),
    new THREE.Vector3(),
    new THREE.Vector3(),
  ];
  const vTmpA = new THREE.Vector3();
  const vTmpB = new THREE.Vector3();

  function setMode(next) {
    activeMode = next === 'main' || next === 'opt' ? next : null;
    if (activeMode) group.visible = true;
  }

  function setIntensity(v) {
    intensityMul = clamp01(Number(v) || 0);
    if (intensityMul > 0.01 && activeMode) group.visible = true;
  }

  function setTri(arr, triIdx, a, b, c) {
    const o = triIdx * 9;
    arr[o] = a.x; arr[o + 1] = a.y; arr[o + 2] = a.z;
    arr[o + 3] = b.x; arr[o + 4] = b.y; arr[o + 5] = b.z;
    arr[o + 6] = c.x; arr[o + 7] = c.y; arr[o + 8] = c.z;
  }

  function setSeg(arr, segIdx, a, b) {
    const o = segIdx * 6;
    arr[o] = a.x; arr[o + 1] = a.y; arr[o + 2] = a.z;
    arr[o + 3] = b.x; arr[o + 4] = b.y; arr[o + 5] = b.z;
  }

  function updateMainPyramid(origin, dir, droneQuat, amt) {
    if (amt <= 0.004) {
      mainGroup.visible = false;
      return;
    }
    mainGroup.visible = true;

    vDir.copy(dir).normalize();
    if (vDir.lengthSq() < 1e-6) vDir.set(0, 0, 1);

    // Горизонтальная ось матрицы OV13B10 с учётом крена/курса дрона (без переворотов)
    if (droneQuat) {
      vRight.set(1, 0, 0).applyQuaternion(droneQuat);
    } else {
      vRight.set(1, 0, 0);
    }
    vRight.addScaledVector(vDir, -vRight.dot(vDir));
    if (vRight.lengthSq() < 1e-6) {
      vRight.set(1, 0, 0);
    } else {
      vRight.normalize();
    }
    vUp.crossVectors(vDir, vRight).normalize();

    const unfold = 1 - Math.pow(1 - clamp01(amt * 1.12), 3);
    const nominalLen = 1.12 * Math.max(0.18, unfold);
    const tanX = 0.33; // 16:10 FOV курсовой камеры
    const tanY = 0.21;

    const signs = [
      [-1, 1],  // TL
      [1, 1],   // TR
      [1, -1],  // BR
      [-1, -1], // BL
    ];

    for (let i = 0; i < 4; i++) {
      vRay
        .copy(vDir)
        .addScaledVector(vRight, signs[i][0] * tanX)
        .addScaledVector(vUp, signs[i][1] * tanY)
        .normalize();
      const cosAng = Math.max(0.55, vRay.dot(vDir));
      const desired = nominalLen / cosAng;
      const clipped = clipRayToCage(origin, vRay, desired);
      corners[i].copy(origin).addScaledVector(vRay, clipped);
      if (corners[i].y < FLOOR_Y) corners[i].y = FLOOR_Y;
    }

    // 4 грани объёма пирамиды
    for (let i = 0; i < 4; i++) {
      setTri(mainWallPos, i, origin, corners[i], corners[(i + 1) % 4]);
    }
    mainWallPosAttr.needsUpdate = true;

    // Угловые лучи + дальняя рамка + средняя рамка на 54% длины
    for (let i = 0; i < 4; i++) {
      const c0 = corners[i];
      const c1 = corners[(i + 1) % 4];
      setSeg(mainWirePos, i, origin, c0);
      setSeg(mainWirePos, 4 + i, c0, c1);
      vTmpA.copy(origin).lerp(c0, 0.54);
      vTmpB.copy(origin).lerp(c1, 0.54);
      if (vTmpA.y < FLOOR_Y) vTmpA.y = FLOOR_Y;
      if (vTmpB.y < FLOOR_Y) vTmpB.y = FLOOR_Y;
      setSeg(mainWirePos, 8 + i, vTmpA, vTmpB);
    }
    mainWirePosAttr.needsUpdate = true;

    // Угловые оранжевые L-скобки на дальней рамке
    for (let i = 0; i < 4; i++) {
      const curr = corners[i];
      const next = corners[(i + 1) % 4];
      const prev = corners[(i + 3) % 4];
      vTmpA.copy(curr).lerp(next, 0.22);
      vTmpB.copy(curr).lerp(prev, 0.22);
      setSeg(mainBrkPos, i * 2, curr, vTmpA);
      setSeg(mainBrkPos, i * 2 + 1, curr, vTmpB);
    }
    mainBrkPosAttr.needsUpdate = true;

    // Бегущий оптический срез вдоль луча
    const pulse = 0.14 + 0.84 * ((timeAcc * 0.62) % 1.0);
    for (let i = 0; i < 4; i++) {
      sliceCorners[i].copy(origin).lerp(corners[i], pulse);
      if (sliceCorners[i].y < FLOOR_Y + 0.0005) {
        sliceCorners[i].y = FLOOR_Y + 0.0005;
      }
      const o = i * 3;
      slicePos[o] = sliceCorners[i].x;
      slicePos[o + 1] = sliceCorners[i].y;
      slicePos[o + 2] = sliceCorners[i].z;
    }
    slicePosAttr.needsUpdate = true;

    mainVolMat.uniforms.uPulse.value = pulse;
    mainVolMat.uniforms.uOpacity.value = amt * 0.92;
    mainWireMat.opacity = amt * 0.46;
    mainBrkMat.opacity = amt * 0.82;

    const sliceEnv = Math.sin(clamp01((pulse - 0.14) / 0.84) * Math.PI);
    sliceMat.uniforms.uTime.value = timeAcc;
    sliceMat.uniforms.uOpacity.value = amt * (0.35 + 0.65 * sliceEnv);
  }

  function updateOptNadirPyramid(bellyOrigin, yawRad, amt) {
    if (amt <= 0.004) {
      optGroup.visible = false;
      return null;
    }
    optGroup.visible = true;

    const sinY = Math.sin(yawRad || 0);
    const cosY = Math.cos(yawRad || 0);
    // Вперёд (+Z при yaw=0) и вправо (+X при yaw=0) в мировых осях сцены
    const fwdX = sinY;
    const fwdZ = cosY;
    const rightX = cosY;
    const rightZ = -sinY;

    // Объектив OV9281 чуть спереди на брюшке, VI5300 ToF чуть сзади
    const ovX = bellyOrigin.x + fwdX * 0.010;
    const ovY = Math.max(FLOOR_Y + 0.018, bellyOrigin.y);
    const ovZ = bellyOrigin.z + fwdZ * 0.010;

    const tofX = bellyOrigin.x - fwdX * 0.018;
    const tofZ = bellyOrigin.z - fwdZ * 0.018;

    const unfold = 1 - Math.pow(1 - clamp01(amt * 1.12), 3);
    const h = Math.max(0.018, ovY - FLOOR_Y);

    // Реалистичное 16:10 пятно захвата OV9281 строго на полу (y = FLOOR_Y, 0 мм под землёй!)
    const spanW = clamp(0.42 + h * 1.10, 0.42, 1.38) * Math.max(0.22, unfold);
    const spanD = spanW * 0.72;
    const hw = spanW * 0.5;
    const hd = spanD * 0.5;

    vTmpA.set(ovX, ovY, ovZ);
    const floorSigns = [
      [-1, 1],
      [1, 1],
      [1, -1],
      [-1, -1],
    ];
    for (let i = 0; i < 4; i++) {
      const sx = floorSigns[i][0] * hw;
      const sz = floorSigns[i][1] * hd;
      corners[i].set(
        clamp(ovX + rightX * sx + fwdX * sz, -WALL_LIM, WALL_LIM),
        FLOOR_Y,
        clamp(ovZ + rightZ * sx + fwdZ * sz, -WALL_LIM, WALL_LIM)
      );
      setSeg(optRayPos, i, vTmpA, corners[i]);
    }
    optRayPosAttr.needsUpdate = true;

    for (let i = 0; i < 4; i++) {
      setTri(optWallPos, i, vTmpA, corners[i], corners[(i + 1) % 4]);
    }
    optWallPosAttr.needsUpdate = true;

    // Вертикальный лазерный луч дальномера VI5300 ToF строго до ковролина
    tofPos[0] = tofX; tofPos[1] = ovY; tofPos[2] = tofZ;
    tofPos[3] = tofX; tofPos[4] = FLOOR_Y; tofPos[5] = tofZ;
    tofPosAttr.needsUpdate = true;

    // Прямоугольная проекционная рамка на ковролине
    optFloorMesh.position.set(ovX, FLOOR_Y, ovZ);
    optFloorMesh.rotation.set(-Math.PI * 0.5, 0, -(yawRad || 0));
    optFloorMesh.scale.set(spanW, spanD, 1);

    const pulse = (timeAcc * 0.78) % 1.0;
    optVolMat.uniforms.uPulse.value = pulse;
    optVolMat.uniforms.uOpacity.value = amt * 0.85;
    optRayMat.opacity = amt * 0.48;
    tofMat.opacity = amt * 0.84;

    optFloorMat.uniforms.uTime.value = timeAcc;
    optFloorMat.uniforms.uOpacity.value = amt * 0.94;

    return { cx: ovX, cz: ovZ, radius: Math.hypot(hw, hd) * 1.08 };
  }

  function updateTargetLocks(trashItems, mainOrigin, mainDir, mainWeight, optFootprint, optWeight) {
    if (!Array.isArray(trashItems) || (mainWeight <= 0.02 && optWeight <= 0.02)) {
      for (let i = 0; i < lockPool.length; i++) {
        lockPool[i].mesh.visible = false;
      }
      return;
    }

    let used = 0;
    for (let i = 0; i < trashItems.length && used < lockPool.length; i++) {
      const it = trashItems[i];
      let score = 0;

      if (optWeight > 0.02 && optFootprint) {
        const dOpt = Math.hypot(it.x - optFootprint.cx, it.z - optFootprint.cz);
        if (dOpt < optFootprint.radius) {
          score = Math.max(score, optWeight * (1 - Math.pow(dOpt / optFootprint.radius, 2.2)));
        }
      }

      if (mainWeight > 0.02 && mainOrigin && mainDir) {
        vTmpB.set(it.x - mainOrigin.x, 0.02 - mainOrigin.y, it.z - mainOrigin.z);
        const dist = vTmpB.length();
        if (dist > 0.12 && dist < 1.55) {
          vTmpB.multiplyScalar(1 / dist);
          const cosA = vTmpB.dot(mainDir);
          if (cosA > 0.86) {
            const coneFit = clamp01((cosA - 0.86) / 0.11);
            const distFit = 1.0 - smoothstepLocal(1.15, 1.55, dist);
            score = Math.max(score, mainWeight * coneFit * distFit);
          }
        }
      }

      if (score > 0.05) {
        const slot = lockPool[used++];
        const w = clamp((it.size?.w || 0.10) * 1.25, 0.055, 0.26);
        const d = clamp((it.size?.d || it.size?.h || 0.08) * 1.25, 0.055, 0.26);
        slot.mesh.visible = true;
        slot.mesh.position.set(it.x, FLOOR_Y + 0.0012, it.z);
        slot.mesh.scale.set(w, 1, d);
        slot.mat.color.setHex(FRACTION_HEX[it.fraction] || 0x0284c7);
        const pulse = 0.78 + 0.22 * Math.sin(timeAcc * 3.4 + i * 1.3);
        slot.mat.opacity = clamp01(score * 0.86 * pulse);
      }
    }

    for (let i = used; i < lockPool.length; i++) {
      lockPool[i].mesh.visible = false;
    }
  }

  function smoothstepLocal(e0, e1, x) {
    const t = clamp01((x - e0) / Math.max(1e-5, e1 - e0));
    return t * t * (3 - 2 * t);
  }

  function update(dt, mainOrigin, mainDir, optOrigin, droneQuat, yawRad, trashItems) {
    const step = clamp(Number(dt) || 0.016, 0.0005, 0.08);
    timeAcc += step;

    const wantMain = activeMode === 'main' ? intensityMul : 0;
    const wantOpt = activeMode === 'opt' ? intensityMul : 0;

    mainAmt += (wantMain - mainAmt) * (1 - Math.exp(-11.0 * step));
    optAmt += (wantOpt - optAmt) * (1 - Math.exp(-11.0 * step));

    if (mainAmt <= 0.004 && optAmt <= 0.004 && !activeMode) {
      group.visible = false;
      return;
    }
    group.visible = true;

    if (mainOrigin && mainDir) {
      updateMainPyramid(mainOrigin, mainDir, droneQuat, mainAmt);
    } else {
      mainGroup.visible = false;
    }

    let optFootprint = null;
    if (optOrigin) {
      optFootprint = updateOptNadirPyramid(optOrigin, yawRad, optAmt);
    } else {
      optGroup.visible = false;
    }

    updateTargetLocks(trashItems, mainOrigin, mainDir, mainAmt, optFootprint, optAmt);
  }

  return { group, setMode, setIntensity, update };
}
