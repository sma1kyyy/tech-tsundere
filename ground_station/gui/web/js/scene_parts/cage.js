import THREE from '../three_loader.js';

/* ============================================================================
   ЗАЩИТНАЯ ПОЛЁТНАЯ КЛЕТКА ГЕОСКАН 3.0 × 3.0 × 2.5 М (ПО ФОТО СТЕНДА КОМАНДЫ)
   - Чёрный трубчатый каркас с угловыми фитингами, верхней обвязкой и центральной балкой
   - Белые нейлоновые стяжки с хвостиками через каждые ~36 см и шильдик GEOSCAN 3×3×2.5
   - Узловая чёрная защитная сетка ~7.2 см (задняя, левая, правая стены + потолок с провисом);
     передний проём (+Z) открыт выше нижней трубы для чистого обзора дрона
   - Серый выставочный иглопробивной ковролин (#9d9c97) + 12 полос малярного скотча
     с неровным оторванным краем по раскладке реального стенда (19_17_23.jpg)
   ============================================================================ */

const CAGE_HALF = 1.5;       // половина стороны клетки (3.0 м / 2)
const CAGE_HEIGHT = 2.5;     // высота клетки, м
const CELL = 0.072;          // шаг ячейки сетки (~7.2 см по фото 16_46_38.jpg)
const POLE_R = 0.023;        // радиус вертикальных стоек, м
const RAIL_R = 0.025;        // радиус горизонтальных труб каркаса, м

/* Высокодетализированный тайл одной ячейки плетёной чёрной сетки с узелком */
function makeKnottedNetTexture() {
  const px = 128;
  const c = document.createElement('canvas');
  c.width = px;
  c.height = px;
  const ctx = c.getContext('2d');
  ctx.clearRect(0, 0, px, px);

  const mid = px * 0.5;

  // Основной витой капроновый шнур (~3.2 мм в масштабе ячейки 72 мм)
  ctx.lineCap = 'butt';
  ctx.strokeStyle = '#121418';
  ctx.lineWidth = 6.2;
  ctx.beginPath();
  ctx.moveTo(mid, 0);
  ctx.lineTo(mid, px);
  ctx.moveTo(0, mid);
  ctx.lineTo(px, mid);
  ctx.stroke();

  // Тонкий блик плетения шнура, чтобы сетка читалась объёмной, а не плоской заливкой
  ctx.strokeStyle = '#292e36';
  ctx.lineWidth = 1.6;
  ctx.setLineDash([7, 5]);
  ctx.beginPath();
  ctx.moveTo(mid - 1.1, 0);
  ctx.lineTo(mid - 1.1, px);
  ctx.moveTo(0, mid - 1.1);
  ctx.lineTo(px, mid - 1.1);
  ctx.stroke();
  ctx.setLineDash([]);

  // Узелок на перекрестии нитей
  ctx.fillStyle = '#0f1115';
  ctx.beginPath();
  ctx.arc(mid, mid, 5.2, 0, Math.PI * 2);
  ctx.fill();

  ctx.fillStyle = '#2e343d';
  ctx.beginPath();
  ctx.arc(mid - 1.3, mid - 1.3, 1.8, 0, Math.PI * 2);
  ctx.fill();

  const tex = new THREE.CanvasTexture(c);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 8;
  return tex;
}

/* Текстура и микрорельеф серого выставочного ковролина */
function makeCarpetTextures() {
  const px = 512;
  const colCanvas = document.createElement('canvas');
  colCanvas.width = px;
  colCanvas.height = px;
  const cctx = colCanvas.getContext('2d');

  const bumpCanvas = document.createElement('canvas');
  bumpCanvas.width = px;
  bumpCanvas.height = px;
  const bctx = bumpCanvas.getContext('2d');

  const colImg = cctx.createImageData(px, px);
  const bumpImg = bctx.createImageData(px, px);

  // Детерминированный генератор ворса ковролина
  let seed = 1337;
  const rand = () => {
    seed = (seed * 1664525 + 1013904223) >>> 0;
    return seed / 4294967296;
  };

  for (let y = 0; y < px; y++) {
    const rib = Math.sin(y * 0.65) * 3.2;
    for (let x = 0; x < px; x++) {
      const i = (y * px + x) * 4;
      const n1 = (rand() - 0.5) * 18;
      const n2 = Math.sin(x * 0.045 + y * 0.03) * 3.5 + Math.cos(x * 0.02 - y * 0.05) * 2.8;
      const base = Math.max(115, Math.min(188, 156 + n1 * 0.62 + n2 + rib * 0.35));

      colImg.data[i] = base + 1;
      colImg.data[i + 1] = base;
      colImg.data[i + 2] = base - 3;
      colImg.data[i + 3] = 255;

      const bv = Math.max(0, Math.min(255, 128 + n1 * 2.4 + rib * 3.5));
      bumpImg.data[i] = bv;
      bumpImg.data[i + 1] = bv;
      bumpImg.data[i + 2] = bv;
      bumpImg.data[i + 3] = 255;
    }
  }
  cctx.putImageData(colImg, 0, 0);
  bctx.putImageData(bumpImg, 0, 0);

  // Тонкий стыковочный шов рулона ковролина (как на реальном полу стенда)
  cctx.strokeStyle = 'rgba(112, 111, 107, 0.34)';
  cctx.lineWidth = 1.5;
  cctx.beginPath();
  cctx.moveTo(0, px * 0.52);
  cctx.lineTo(px, px * 0.52);
  cctx.stroke();

  const colorMap = new THREE.CanvasTexture(colCanvas);
  colorMap.wrapS = THREE.RepeatWrapping;
  colorMap.wrapT = THREE.RepeatWrapping;
  colorMap.repeat.set(3, 3);
  colorMap.colorSpace = THREE.SRGBColorSpace;
  colorMap.anisotropy = 8;

  const bumpMap = new THREE.CanvasTexture(bumpCanvas);
  bumpMap.wrapS = THREE.RepeatWrapping;
  bumpMap.wrapT = THREE.RepeatWrapping;
  bumpMap.repeat.set(7, 7);

  return { colorMap, bumpMap };
}

/* Текстура бумажного малярного скотча с неровными оторванными торцами */
function makeMaskingTapeTexture(seedOffset = 1) {
  const w = 128;
  const h = 512;
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  const ctx = c.getContext('2d');
  ctx.clearRect(0, 0, w, h);

  let s = (9187 + seedOffset * 7919) >>> 0;
  const rnd = () => {
    s = (s * 1664525 + 1013904223) >>> 0;
    return s / 4294967296;
  };

  // Контур полосы с чуть оборванным верхним и нижним краем
  ctx.beginPath();
  const topY = (xNorm) => 8 + Math.sin(xNorm * 13 + seedOffset) * 4.5 + (rnd() - 0.5) * 4.5;
  const botY = (xNorm) => h - 8 + Math.cos(xNorm * 11 + seedOffset * 1.7) * 4.5 + (rnd() - 0.5) * 4.5;

  ctx.moveTo(3, topY(0));
  const steps = 20;
  for (let i = 1; i <= steps; i++) {
    const u = i / steps;
    ctx.lineTo(3 + u * (w - 6), topY(u));
  }
  for (let i = steps; i >= 0; i--) {
    const u = i / steps;
    ctx.lineTo(3 + u * (w - 6), botY(u));
  }
  ctx.closePath();

  const grad = ctx.createLinearGradient(0, 0, w, 0);
  grad.addColorStop(0.0, '#dcdad3');
  grad.addColorStop(0.2, '#e8e6df');
  grad.addColorStop(0.55, '#e3e1da');
  grad.addColorStop(1.0, '#d8d6cf');
  ctx.fillStyle = grad;
  ctx.fill();

  // Лёгкие поперечные морщинки крепированной бумаги скотча
  ctx.save();
  ctx.clip();
  for (let k = 0; k < 46; k++) {
    const yy = rnd() * h;
    ctx.strokeStyle = rnd() > 0.5 ? 'rgba(255,255,255,0.22)' : 'rgba(155,152,144,0.18)';
    ctx.lineWidth = 1 + rnd() * 1.6;
    ctx.beginPath();
    ctx.moveTo(0, yy);
    ctx.lineTo(w, yy + (rnd() - 0.5) * 7);
    ctx.stroke();
  }
  ctx.restore();

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}

/* Белый заводской шильдик GEOSCAN на нижней чёрной трубе каркаса (по фото 16_46_38.jpg) */
function makeGeoscanPipeStickerTexture() {
  const w = 512;
  const h = 128;
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  const ctx = c.getContext('2d');

  ctx.fillStyle = '#ecebe6';
  ctx.fillRect(0, 0, w, h);
  ctx.strokeStyle = '#23272e';
  ctx.lineWidth = 4;
  ctx.strokeRect(4, 4, w - 8, h - 8);

  ctx.fillStyle = '#e05a1e';
  ctx.fillRect(16, 16, 12, h - 32);

  ctx.fillStyle = '#15181e';
  ctx.font = '700 38px -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif';
  ctx.fillText('GEOSCAN', 42, 56);

  ctx.fillStyle = '#3a3f47';
  ctx.font = '600 22px ui-monospace, SFMono-Regular, Menlo, monospace';
  ctx.fillText('КАРКАС АРЕНЫ 3×3×2.5-ММ-1500', 42, 96);

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}

/* Вертикальная стена сетки с окантовочным шнуром и лёгким естественным провисом */
function buildNetPanel(baseTex, width, height, sagAmp = 0.016) {
  const map = baseTex.clone();
  map.needsUpdate = true;
  map.wrapS = THREE.RepeatWrapping;
  map.wrapT = THREE.RepeatWrapping;
  map.repeat.set(width / CELL, height / CELL);

  const mat = new THREE.MeshBasicMaterial({
    map,
    transparent: true,
    alphaTest: 0.08,
    depthWrite: false,
    side: THREE.DoubleSide,
    color: 0xffffff,
    opacity: 0.9,
  });

  const geo = new THREE.PlaneGeometry(width, height, 24, 20);
  const pos = geo.attributes.position;
  for (let i = 0; i < pos.count; i++) {
    const u = pos.getX(i) / width + 0.5;
    const v = pos.getY(i) / height + 0.5;
    const edgeMask = Math.sin(Math.PI * u) * Math.sin(Math.PI * v);
    const wave = Math.sin(u * 7.4) * Math.cos(v * 5.8) * 0.35 + 0.65;
    pos.setZ(i, sagAmp * edgeMask * wave);
  }
  geo.computeVertexNormals();
  return new THREE.Mesh(geo, mat);
}

/* Белые пластиковые стяжки (хомуты) вдоль трубы каркаса */
function addZipTiesAlongAxis(parent, axis, length, fixedA, fixedB, tieMat, tailDirY = 1) {
  const step = 0.36;
  const count = Math.floor((length - 0.24) / step);
  const ringGeo = new THREE.CylinderGeometry(RAIL_R * 1.09, RAIL_R * 1.09, 0.007, 14, 1, true);
  const tailGeo = new THREE.BoxGeometry(0.0022, 0.022, 0.003);

  for (let i = 0; i <= count; i++) {
    const t = -length * 0.5 + 0.16 + (i / Math.max(1, count)) * (length - 0.32);
    const tie = new THREE.Group();
    const ring = new THREE.Mesh(ringGeo, tieMat);
    const tail = new THREE.Mesh(tailGeo, tieMat);

    if (axis === 'x') {
      ring.rotation.z = Math.PI * 0.5;
      tail.position.set(0, RAIL_R + 0.009 * tailDirY, RAIL_R * 0.45);
      tail.rotation.x = 0.35 * tailDirY;
      tie.position.set(t, fixedA, fixedB);
    } else if (axis === 'z') {
      ring.rotation.x = Math.PI * 0.5;
      tail.position.set(RAIL_R * 0.45, RAIL_R + 0.009 * tailDirY, 0);
      tail.rotation.z = -0.35 * tailDirY;
      tie.position.set(fixedA, fixedB, t);
    } else {
      // вертикальная стойка ('y')
      tail.position.set(POLE_R + 0.009, 0, POLE_R * 0.35);
      tail.rotation.z = -1.25;
      tie.position.set(fixedA, length * 0.5 + t, fixedB);
    }
    tie.add(ring, tail);
    parent.add(tie);
  }
}

export function buildCageWalls() {
  const group = new THREE.Group();
  group.name = 'cage-walls';

  const netTex = makeKnottedNetTexture();
  const span = CAGE_HALF * 2; // 3.0 м

  const poleMat = new THREE.MeshStandardMaterial({
    color: 0x17191e,
    roughness: 0.52,
    metalness: 0.16,
    envMapIntensity: 0.78,
  });

  const fittingMat = new THREE.MeshStandardMaterial({
    color: 0x101216,
    roughness: 0.42,
    metalness: 0.25,
    envMapIntensity: 0.85,
  });

  const zipTieMat = new THREE.MeshStandardMaterial({
    color: 0xf1f0ea,
    roughness: 0.55,
    metalness: 0.02,
  });

  /* 1. Сетчатые панели: задняя (-Z), левая (-X), правая (+X) и потолочная сетка (+Y) */
  const backNet = buildNetPanel(netTex, span, CAGE_HEIGHT, 0.015);
  backNet.position.set(0, CAGE_HEIGHT * 0.5, -CAGE_HALF);
  group.add(backNet);

  const leftNet = buildNetPanel(netTex, span, CAGE_HEIGHT, 0.015);
  leftNet.position.set(-CAGE_HALF, CAGE_HEIGHT * 0.5, 0);
  leftNet.rotation.y = Math.PI * 0.5;
  group.add(leftNet);

  const rightNet = buildNetPanel(netTex, span, CAGE_HEIGHT, -0.015);
  rightNet.position.set(CAGE_HALF, CAGE_HEIGHT * 0.5, 0);
  rightNet.rotation.y = -Math.PI * 0.5;
  group.add(rightNet);

  // Потолочная защитная сетка с естественным провисом вниз (по фото 16_46_17.jpg)
  const roofNet = buildNetPanel(netTex, span, span, -0.036);
  roofNet.rotation.x = Math.PI * 0.5;
  roofNet.position.set(0, CAGE_HEIGHT - RAIL_R * 0.4, 0);
  group.add(roofNet);

  /* 2. Трубчатый каркас 3.0 × 3.0 × 2.5 м */
  const frameGroup = new THREE.Group();
  frameGroup.name = 'cage-frame';

  const vPoleGeo = new THREE.CylinderGeometry(POLE_R, POLE_R, CAGE_HEIGHT, 16);
  const hRailGeo = new THREE.CylinderGeometry(RAIL_R, RAIL_R, span, 16);
  const jointGeo = new THREE.SphereGeometry(RAIL_R * 1.28, 14, 12);

  // 4 угловые вертикальные стойки + 3 средние стойки на сетчатых стенах
  const verticalCoords = [
    [-CAGE_HALF, -CAGE_HALF],
    [CAGE_HALF, -CAGE_HALF],
    [-CAGE_HALF, CAGE_HALF],
    [CAGE_HALF, CAGE_HALF],
    [0, -CAGE_HALF],
    [-CAGE_HALF, 0],
    [CAGE_HALF, 0],
  ];
  for (const [vx, vz] of verticalCoords) {
    const pole = new THREE.Mesh(vPoleGeo, poleMat);
    pole.position.set(vx, CAGE_HEIGHT * 0.5, vz);
    pole.castShadow = true;
    pole.receiveShadow = true;
    frameGroup.add(pole);
    addZipTiesAlongAxis(frameGroup, 'y', CAGE_HEIGHT, vx, vz, zipTieMat);
  }

  // Нижняя обвязка по ВСЕМ 4 сторонам (включая переднюю трубу на полу) + верхняя обвязка
  const yLevels = [RAIL_R, CAGE_HEIGHT - RAIL_R];
  for (const y of yLevels) {
    for (const sz of [-1, 1]) {
      const railX = new THREE.Mesh(hRailGeo, poleMat);
      railX.rotation.z = Math.PI * 0.5;
      railX.position.set(0, y, sz * CAGE_HALF);
      railX.castShadow = y < 0.2;
      railX.receiveShadow = true;
      frameGroup.add(railX);
      // На передней верхней балке стяжки реже, на остальных — штатный шаг
      if (!(y > 1.0 && sz === 1)) {
        addZipTiesAlongAxis(frameGroup, 'x', span, y, sz * CAGE_HALF, zipTieMat, y < 1 ? 1 : -1);
      }
    }
    for (const sx of [-1, 1]) {
      const railZ = new THREE.Mesh(hRailGeo, poleMat);
      railZ.rotation.x = Math.PI * 0.5;
      railZ.position.set(sx * CAGE_HALF, y, 0);
      railZ.castShadow = y < 0.2;
      railZ.receiveShadow = true;
      frameGroup.add(railZ);
      addZipTiesAlongAxis(frameGroup, 'z', span, sx * CAGE_HALF, y, zipTieMat, y < 1 ? 1 : -1);
    }

    // Угловые соединительные фитинги
    for (const sx of [-1, 1]) {
      for (const sz of [-1, 1]) {
        const joint = new THREE.Mesh(jointGeo, fittingMat);
        joint.position.set(sx * CAGE_HALF, y, sz * CAGE_HALF);
        frameGroup.add(joint);
      }
    }
  }

  // Центральная потолочная перекладина жёсткости (видна на 16_46_02.jpg и 16_46_17.jpg)
  const roofRib = new THREE.Mesh(hRailGeo, poleMat);
  roofRib.rotation.z = Math.PI * 0.5;
  roofRib.position.set(0, CAGE_HEIGHT - RAIL_R, 0);
  frameGroup.add(roofRib);

  // Белый заводской шильдик GEOSCAN на нижней чёрной трубе слева-сзади и спереди-слева
  const stickerMat = new THREE.MeshStandardMaterial({
    map: makeGeoscanPipeStickerTexture(),
    roughness: 0.48,
    metalness: 0.02,
  });
  const stickerGeo = new THREE.CylinderGeometry(
    RAIL_R * 1.035,
    RAIL_R * 1.035,
    0.16,
    18,
    1,
    true,
    -Math.PI * 0.42,
    Math.PI * 0.84
  );
  const stickerBack = new THREE.Mesh(stickerGeo, stickerMat);
  stickerBack.rotation.z = Math.PI * 0.5;
  stickerBack.rotation.x = Math.PI * 0.32;
  stickerBack.position.set(-1.12, RAIL_R, -CAGE_HALF);
  frameGroup.add(stickerBack);

  const stickerFront = new THREE.Mesh(stickerGeo, stickerMat);
  stickerFront.rotation.z = Math.PI * 0.5;
  stickerFront.rotation.x = -Math.PI * 0.28;
  stickerFront.position.set(-0.98, RAIL_R, CAGE_HALF);
  frameGroup.add(stickerFront);

  group.add(frameGroup);

  /* 3. Пол клетки: серый матовый иглопробивной ковролин с мягким краевым затенением */
  const floor = new THREE.Group();
  floor.name = 'cage-floor';

  const { colorMap, bumpMap } = makeCarpetTextures();
  const carpet = new THREE.Mesh(
    new THREE.PlaneGeometry(span + 0.04, span + 0.04),
    new THREE.MeshStandardMaterial({
      map: colorMap,
      color: 0xadaca7,
      roughness: 0.96,
      metalness: 0.0,
      envMapIntensity: 0.30,
      bumpMap,
      bumpScale: 0.0032,
    })
  );
  carpet.rotation.x = -Math.PI * 0.5;
  carpet.position.y = 0.0016;
  carpet.receiveShadow = true;
  floor.add(carpet);
  group.add(floor);

  /* 4. Полосы малярного скотча на ковролине (по ортофото 19_17_23.jpg, центр под дроном чист) */
  const stripes = new THREE.Group();
  stripes.name = 'cage-stripes';

  const tapeTextures = [
    makeMaskingTapeTexture(1),
    makeMaskingTapeTexture(2),
    makeMaskingTapeTexture(3),
  ];
  const tapeMats = tapeTextures.map(
    (t) =>
      new THREE.MeshStandardMaterial({
        map: t,
        transparent: true,
        alphaTest: 0.12,
        roughness: 0.90,
        metalness: 0.0,
        envMapIntensity: 0.34,
        polygonOffset: true,
        polygonOffsetFactor: -2,
      })
  );

  const stripeLayout = [
    { x: -0.96, z: -0.92, rot: -0.98, len: 0.72, w: 0.088 },
    { x: -0.18, z: -0.74, rot: -0.26, len: 0.88, w: 0.092 },
    { x: 0.56, z: -0.72, rot: 1.12, len: 0.84, w: 0.088 },
    { x: 0.78, z: -1.02, rot: -0.24, len: 0.44, w: 0.082 },
    { x: -1.02, z: -0.14, rot: 0.14, len: 0.78, w: 0.090 },
    { x: -0.44, z: -0.12, rot: 1.10, len: 0.82, w: 0.088 },
    { x: 0.52, z: -0.06, rot: -0.98, len: 0.88, w: 0.090 },
    { x: -0.92, z: 0.44, rot: -0.94, len: 0.76, w: 0.088 },
    { x: -0.54, z: 0.78, rot: -0.66, len: 0.86, w: 0.090 },
    { x: 0.54, z: 0.76, rot: 0.62, len: 0.86, w: 0.090 },
    { x: -0.92, z: 1.02, rot: 1.08, len: 0.72, w: 0.086 },
    { x: 0.08, z: -1.16, rot: 1.48, len: 0.11, w: 0.082 }, // короткий кусочек скотча
  ];

  stripeLayout.forEach((st, idx) => {
    const s = new THREE.Mesh(
      new THREE.PlaneGeometry(st.w, st.len),
      tapeMats[idx % tapeMats.length]
    );
    s.rotation.x = -Math.PI * 0.5;
    s.rotation.z = st.rot;
    s.position.set(st.x, 0.0023, st.z);
    s.receiveShadow = true;
    stripes.add(s);
  });
  // Разметка малярным скотчем убрана: пол должен быть чистой поверхностью.
  stripes.visible = false;

  return { group, floor, stripes };
}
