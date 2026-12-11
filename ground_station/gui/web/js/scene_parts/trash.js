import * as THREE from '../../vendor/three.module.min.js';

/* ============================================================================
   РЕАЛИСТИЧНЫЕ 3D-МОДЕЛИ МУСОРА ПО ДАТАСЕТУ КОМАНДЫ (4 ФРАКЦИИ: PLASTIC, METAL, PAPER, OTHER)
   Скульптурная геометрия и процедурные литографии по реальным снимкам арены
   (16_46_02.jpg, 16_46_17.jpg, 16_46_38.jpg, 19_17_23.jpg):
   - ПЭТ-бутылки 0.5 л с рёбрами жёсткости, вмятинами сжатия, этикеткой и синей пробкой
   - Алюминиевые банки 0.45–0.5 л (целые и смятые посередине) с ключом-кольцом на крышке
   - Глянцевая синяя туба печенья с зубчатыми запаянными швами (flow-pack)
   - Надутая фольгированная пачка снеков и пакетик чая Greenfield
   - Трапециевидное крыло «17», сложенный бумажный самолётик, комки мятой бумаги и стакан
   - Зелёные печатные платы FR-4 с SMD-чипами и рулетка с вытянутой жёлтой лентой у края клетки
   - Полоски белого малярного скотча поверх предметов и мягкие контактные тени на ковролине
   ============================================================================ */

/* ---------------- Общие текстуры контактной тени и малярного скотча ---------------- */

let _shadowTex = null;
function getContactShadowTex() {
  if (_shadowTex) return _shadowTex;
  const s = 128;
  const c = document.createElement('canvas');
  c.width = s;
  c.height = s;
  const ctx = c.getContext('2d');
  const g = ctx.createRadialGradient(s * 0.5, s * 0.5, s * 0.04, s * 0.5, s * 0.5, s * 0.49);
  g.addColorStop(0.0, 'rgba(18, 19, 22, 0.54)');
  g.addColorStop(0.48, 'rgba(18, 19, 22, 0.26)');
  g.addColorStop(0.82, 'rgba(18, 19, 22, 0.07)');
  g.addColorStop(1.0, 'rgba(18, 19, 22, 0.0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, s, s);
  _shadowTex = new THREE.CanvasTexture(c);
  return _shadowTex;
}

function makeContactPuddle(w, d, opacity = 0.72) {
  const m = new THREE.Mesh(
    new THREE.PlaneGeometry(w, d),
    new THREE.MeshBasicMaterial({
      map: getContactShadowTex(),
      transparent: true,
      opacity,
      depthWrite: false,
    })
  );
  m.rotation.x = -Math.PI * 0.5;
  m.position.y = 0.0024;
  return m;
}

const HOLD_TAPE_MAT = new THREE.MeshStandardMaterial({
  color: 0xe7e5de,
  roughness: 0.88,
  metalness: 0.0,
  side: THREE.DoubleSide,
  polygonOffset: true,
  polygonOffsetFactor: -1,
});

/* Полоска малярного скотча, перекинутая через предмет и приклеенная к ковролину (как на фото 16_46_38.jpg) */
function makeHoldDownTape({ width = 0.021, totalSpan = 0.16, archH = 0.062, bodyW = 0.064, angle = 0.18 } = {}) {
  const segs = 18;
  const geo = new THREE.PlaneGeometry(width, totalSpan, 1, segs);
  geo.rotateX(-Math.PI * 0.5);
  const pos = geo.attributes.position;
  const halfBody = bodyW * 0.54;
  const ramp = Math.max(0.018, (totalSpan * 0.5 - halfBody) * 0.55);

  for (let i = 0; i < pos.count; i++) {
    const z = pos.getZ(i);
    const az = Math.abs(z);
    let y = 0.0028;
    if (az <= halfBody) {
      const u = az / Math.max(1e-4, halfBody);
      y = archH * (1.0 - 0.24 * u * u) + 0.0012;
    } else if (az < halfBody + ramp) {
      const t = 1.0 - (az - halfBody) / ramp;
      const s = t * t * (3 - 2 * t);
      y = 0.0028 + (archH * 0.76 - 0.0016) * s;
    }
    pos.setY(i, y);
  }
  geo.computeVertexNormals();
  const mesh = new THREE.Mesh(geo, HOLD_TAPE_MAT);
  mesh.rotation.y = angle;
  mesh.castShadow = true;
  return mesh;
}

/* ---------------- Процедурные текстуры этикеток и поверхностей ---------------- */

const _texCache = new Map();

function getBottleLabelTexture(variant = 'aqua') {
  const key = `bottle_${variant}`;
  if (_texCache.has(key)) return _texCache.get(key);
  const w = 512;
  const h = 256;
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  const ctx = c.getContext('2d');

  const bg = ctx.createLinearGradient(0, 0, 0, h);
  if (variant === 'sky') {
    bg.addColorStop(0, '#1e64b8');
    bg.addColorStop(0.5, '#3898ec');
    bg.addColorStop(1, '#184e96');
  } else {
    bg.addColorStop(0, '#d8eefc');
    bg.addColorStop(0.5, '#f5fbff');
    bg.addColorStop(1, '#bfe2f8');
  }
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, w, h);

  // Волна и окантовка
  ctx.fillStyle = variant === 'sky' ? 'rgba(255,255,255,0.22)' : '#1d6ec9';
  ctx.fillRect(0, 0, w, 20);
  ctx.fillRect(0, h - 22, w, 22);

  ctx.fillStyle = variant === 'sky' ? '#ffffff' : '#13498a';
  ctx.font = '800 56px -apple-system, BlinkMacSystemFont, sans-serif';
  ctx.fillText(variant === 'sky' ? 'AQUA' : 'LEDI', 44, 134);
  ctx.font = '600 28px ui-monospace, Menlo, monospace';
  ctx.fillText('0.5L · WATER', 230, 132);

  // Штрихкод на этикетке
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(420, 44, 64, 164);
  ctx.fillStyle = '#11161d';
  for (let y = 52; y < 198; y += 7) {
    ctx.fillRect(428, y, ((y * 13) % 3 === 0) ? 48 : 34, ((y * 7) % 5 === 0) ? 4 : 2);
  }

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  _texCache.set(key, tex);
  return tex;
}

function getCanWrapTexture(theme = 'black_gold') {
  const key = `can_${theme}`;
  if (_texCache.has(key)) return _texCache.get(key);
  const w = 512;
  const h = 256;
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  const ctx = c.getContext('2d');

  // Матовый тёмный корпус банки
  ctx.fillStyle = '#16181d';
  ctx.fillRect(0, 0, w, h);

  if (theme === 'black_blue') {
    // Чёрно-синяя банка с серебристым поясом (как справа от дрона на 16_46_17.jpg)
    ctx.fillStyle = '#1d56b8';
    ctx.fillRect(0, h * 0.44, w, h * 0.42);
    ctx.fillStyle = '#d9dee6';
    ctx.fillRect(0, h * 0.38, w, h * 0.07);
    ctx.fillStyle = '#ffffff';
    ctx.font = '800 44px -apple-system, sans-serif';
    ctx.fillText('PULSE', 56, 174);
  } else if (theme === 'black_lime') {
    // Чёрно-лаймовая банка энергетика (как на 16_46_02.jpg)
    ctx.fillStyle = '#84cc16';
    for (let k = 0; k < 3; k++) {
      ctx.beginPath();
      ctx.moveTo(80 + k * 28, 36);
      ctx.lineTo(100 + k * 28, 120);
      ctx.lineTo(86 + k * 28, 214);
      ctx.lineTo(72 + k * 28, 122);
      ctx.closePath();
      ctx.fill();
    }
    ctx.fillStyle = '#e5e7eb';
    ctx.font = '800 36px -apple-system, sans-serif';
    ctx.fillText('ENERGY 500', 190, 140);
  } else {
    // Чёрно-золотистая/серебряная банка (16_46_38.jpg)
    ctx.strokeStyle = '#eab308';
    ctx.lineWidth = 10;
    ctx.beginPath();
    ctx.moveTo(30, 210);
    ctx.lineTo(220, 42);
    ctx.lineTo(360, 210);
    ctx.stroke();

    ctx.fillStyle = '#f3f4f6';
    ctx.font = '800 42px -apple-system, sans-serif';
    ctx.fillText('NITRO', 74, 146);
  }

  // Белый блок состава и штрихкода на обратной стороне банки
  ctx.fillStyle = '#eceef2';
  ctx.fillRect(412, 34, 72, 188);
  ctx.fillStyle = '#181b20';
  for (let y = 44; y < 210; y += 6) {
    ctx.fillRect(420, y, 54, (y % 12 === 0) ? 3.5 : 1.8);
  }

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  _texCache.set(key, tex);
  return tex;
}

function getCookieWrapperTexture() {
  if (_texCache.has('cookie_blue')) return _texCache.get('cookie_blue');
  const w = 512;
  const h = 256;
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  const ctx = c.getContext('2d');

  const g = ctx.createLinearGradient(0, 0, 0, h);
  g.addColorStop(0.0, '#123e9e');
  g.addColorStop(0.45, '#1d5be0');
  g.addColorStop(0.75, '#1547b8');
  g.addColorStop(1.0, '#0e2f7a');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, w, h);

  // Светло-голубые брызги молока и печенья (по синей пачке вверху 19_17_23.jpg)
  ctx.fillStyle = '#bae6fd';
  ctx.beginPath();
  ctx.ellipse(150, 128, 72, 42, -0.15, 0, Math.PI * 2);
  ctx.fill();

  ctx.fillStyle = '#ffffff';
  ctx.font = '900 52px -apple-system, sans-serif';
  ctx.fillText('OREO', 84, 146);

  // Тёмные кружки печенья
  for (const cx of [295, 365]) {
    ctx.fillStyle = '#1e1b18';
    ctx.beginPath();
    ctx.ellipse(cx, 130, 32, 26, 0.25, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = '#f8fafc';
    ctx.lineWidth = 4;
    ctx.stroke();
  }

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  _texCache.set('cookie_blue', tex);
  return tex;
}

function getChipsBagTexture(variant = 'chips') {
  const key = `bag_${variant}`;
  if (_texCache.has(key)) return _texCache.get(key);
  const w = 256;
  const h = 256;
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  const ctx = c.getContext('2d');

  if (variant === 'tea') {
    // Тёмно-зелёный фольгированный пакетик Greenfield (16_46_38.jpg слева внизу)
    ctx.fillStyle = '#124227';
    ctx.fillRect(0, 0, w, h);
    ctx.strokeStyle = '#d4af37';
    ctx.lineWidth = 7;
    ctx.strokeRect(18, 18, w - 36, h - 36);
    ctx.fillStyle = '#f8fafc';
    ctx.font = '700 34px Georgia, serif';
    ctx.fillText('Greenfield', 42, 138);
  } else {
    // Зелёно-бело-красная пачка снеков (19_17_23.jpg внизу по центру)
    const g = ctx.createLinearGradient(0, 0, w, h);
    g.addColorStop(0.0, '#1e8e3e');
    g.addColorStop(0.55, '#2eb857');
    g.addColorStop(1.0, '#156c2e');
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, w, h);

    ctx.fillStyle = '#f8fafc';
    ctx.beginPath();
    ctx.ellipse(128, 126, 86, 54, -0.2, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = '#dc2626';
    ctx.fillRect(44, 96, 168, 52);
    ctx.fillStyle = '#ffffff';
    ctx.font = '900 38px -apple-system, sans-serif';
    ctx.fillText('CRISP', 68, 136);

    // Золотистые чипсы внизу пачки
    ctx.fillStyle = '#facc15';
    ctx.beginPath();
    ctx.ellipse(105, 198, 34, 20, 0.3, 0, Math.PI * 2);
    ctx.ellipse(154, 196, 30, 18, -0.3, 0, Math.PI * 2);
    ctx.fill();
  }

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  _texCache.set(key, tex);
  return tex;
}

function getWing17Texture() {
  if (_texCache.has('wing17')) return _texCache.get('wing17');
  const w = 256;
  const h = 256;
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  const ctx = c.getContext('2d');

  // Белая несущая консоль крыла с чёрной полосой и красным носком + номер «17» (19_17_23.jpg)
  ctx.fillStyle = '#f3f2ed';
  ctx.fillRect(0, 0, w, h);

  ctx.fillStyle = '#c82822';
  ctx.beginPath();
  ctx.moveTo(0, 0);
  ctx.lineTo(w * 0.44, 0);
  ctx.lineTo(w * 0.32, h);
  ctx.lineTo(0, h);
  ctx.closePath();
  ctx.fill();

  ctx.fillStyle = '#1b1d22';
  ctx.beginPath();
  ctx.moveTo(w * 0.42, 0);
  ctx.lineTo(w * 0.62, 0);
  ctx.lineTo(w * 0.50, h);
  ctx.lineTo(w * 0.30, h);
  ctx.closePath();
  ctx.fill();

  ctx.save();
  ctx.translate(w * 0.25, h * 0.56);
  ctx.rotate(Math.PI * 0.48);
  ctx.fillStyle = '#ffffff';
  ctx.font = '900 58px -apple-system, BlinkMacSystemFont, sans-serif';
  ctx.fillText('17', -36, 18);
  ctx.restore();

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  _texCache.set('wing17', tex);
  return tex;
}

function getPcbTexture() {
  if (_texCache.has('pcb')) return _texCache.get('pcb');
  const s = 256;
  const c = document.createElement('canvas');
  c.width = s;
  c.height = s;
  const ctx = c.getContext('2d');

  ctx.fillStyle = '#135c37';
  ctx.fillRect(0, 0, s, s);

  // Медные дорожки под паяльной маской
  ctx.strokeStyle = '#228b54';
  ctx.lineWidth = 3;
  for (let i = 18; i < s - 18; i += 16) {
    ctx.beginPath();
    ctx.moveTo(20, i);
    ctx.lineTo(s * 0.48, i);
    ctx.lineTo(s * 0.62, i + 10);
    ctx.lineTo(s - 20, i + 10);
    ctx.stroke();
  }

  // Лужёные контактные площадки по краям
  ctx.fillStyle = '#d4d8df';
  for (let i = 24; i < s - 20; i += 22) {
    ctx.fillRect(10, i, 14, 10);
    ctx.fillRect(s - 24, i, 14, 10);
    ctx.beginPath();
    ctx.arc(i, 16, 5, 0, Math.PI * 2);
    ctx.arc(i, s - 16, 5, 0, Math.PI * 2);
    ctx.fill();
  }

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  _texCache.set('pcb', tex);
  return tex;
}

function getRulerBladeTexture() {
  if (_texCache.has('ruler')) return _texCache.get('ruler');
  const w = 1024;
  const h = 64;
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  const ctx = c.getContext('2d');

  ctx.fillStyle = '#eab308';
  ctx.fillRect(0, 0, w, h);
  ctx.fillStyle = '#fde047';
  ctx.fillRect(0, h * 0.25, w, h * 0.5);

  ctx.fillStyle = '#171717';
  for (let x = 0; x < w; x += 8) {
    const major = x % 80 === 0;
    const mid = x % 40 === 0;
    const len = major ? 26 : (mid ? 18 : 11);
    ctx.fillRect(x, 0, major ? 2.5 : 1.3, len);
    ctx.fillRect(x, h - len, major ? 2.5 : 1.3, len);
  }

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  _texCache.set('ruler', tex);
  return tex;
}

/* ---------------- Общие материалы деталей ---------------- */

const MAT = {
  petOuter: new THREE.MeshPhysicalMaterial({
    color: 0xdff0fc,
    roughness: 0.08,
    metalness: 0.03,
    clearcoat: 1.0,
    clearcoatRoughness: 0.06,
    transparent: true,
    opacity: 0.52,
    envMapIntensity: 1.85,
    side: THREE.DoubleSide,
  }),
  petInner: new THREE.MeshStandardMaterial({
    color: 0xffffff,
    roughness: 0.14,
    metalness: 0.10,
    transparent: true,
    opacity: 0.22,
  }),
  capBlue: new THREE.MeshStandardMaterial({
    color: 0x1d4ed8,
    roughness: 0.36,
    metalness: 0.05,
  }),
  aluRim: new THREE.MeshStandardMaterial({
    color: 0xb4bcc6,
    roughness: 0.20,
    metalness: 0.92,
    envMapIntensity: 1.55,
  }),
  aluHole: new THREE.MeshStandardMaterial({
    color: 0x0c0e12,
    roughness: 0.85,
    metalness: 0.1,
  }),
  foilCrimp: new THREE.MeshStandardMaterial({
    color: 0xd6dce5,
    roughness: 0.30,
    metalness: 0.65,
  }),
  paperWhite: new THREE.MeshStandardMaterial({
    color: 0xefede6,
    roughness: 0.90,
    metalness: 0.0,
    side: THREE.DoubleSide,
  }),
  paperRed: new THREE.MeshStandardMaterial({
    color: 0xc92a2a,
    roughness: 0.82,
    metalness: 0.0,
    side: THREE.DoubleSide,
  }),
  smdChip: new THREE.MeshStandardMaterial({
    color: 0x17191e,
    roughness: 0.42,
    metalness: 0.18,
  }),
  rubberDark: new THREE.MeshStandardMaterial({
    color: 0x181a1f,
    roughness: 0.72,
    metalness: 0.08,
  }),
  plasticYellow: new THREE.MeshStandardMaterial({
    color: 0xeab308,
    roughness: 0.38,
    metalness: 0.05,
  }),
};

/* ---------------- 1. Прозрачная ребристая ПЭТ-бутылка 0.5 л ---------------- */

function buildPetWaterBottle({ len = 0.205, radius = 0.031, squeezed = true, taped = true, labelVariant = 'aqua' } = {}) {
  const root = new THREE.Group();
  root.add(makeContactPuddle(len * 1.12, radius * 2.55, 0.58));

  const bottleAxis = new THREE.Group();
  // Профиль реальной бутылки 0.5 л с донышком, рёбрами жёсткости, талией под этикетку, плечиком и горлышком
  const profile = [];
  const steps = 28;
  for (let i = 0; i <= steps; i++) {
    const t = i / steps; // 0 = дно (-len/2), 1 = срез горлышка (+len/2)
    const y = (t - 0.5) * len;
    let r = radius;
    if (t < 0.05) {
      r = radius * (0.62 + (t / 0.05) * 0.38);
    } else if (t < 0.36) {
      // Нижняя секция с 3 кольцевыми рёбрами жёсткости
      const rib = Math.sin(((t - 0.05) / 0.31) * Math.PI * 6) * 0.055;
      r = radius * (0.98 + rib);
    } else if (t < 0.63) {
      // Слегка приталенный пояс под этикетку
      r = radius * 0.92;
    } else if (t < 0.74) {
      // Верхнее ребро жёсткости
      const rib = Math.sin(((t - 0.63) / 0.11) * Math.PI * 2) * 0.05;
      r = radius * (0.97 + rib);
    } else if (t < 0.88) {
      // Плечико бутылки
      const u = (t - 0.74) / 0.14;
      r = radius * (0.97 * (1 - u) + 0.33 * u + Math.sin(u * Math.PI) * 0.09);
    } else if (t < 0.91) {
      // Опорное кольцо под крышкой (neck flange)
      r = radius * 0.42;
    } else {
      r = radius * 0.32;
    }
    profile.push(new THREE.Vector2(Math.max(0.003, r), y));
  }

  const bodyGeo = new THREE.LatheGeometry(profile, 26);
  if (squeezed) {
    // Реалистичная вмятина сжатой рукой пластиковой бутылки
    const pos = bodyGeo.attributes.position;
    for (let i = 0; i < pos.count; i++) {
      const vx = pos.getX(i);
      const vy = pos.getY(i);
      const vz = pos.getZ(i);
      const t = vy / len + 0.5;
      if (t > 0.18 && t < 0.76) {
        const env = Math.sin(((t - 0.18) / 0.58) * Math.PI);
        const sqY = 1.0 - 0.24 * env;
        const sqX = 1.0 + 0.14 * env;
        const crinkle = Math.sin(vy * 95.0 + Math.atan2(vz, vx) * 3.0) * 0.0011 * env;
        pos.setX(i, vx * sqX + crinkle);
        pos.setZ(i, vz * sqY - crinkle);
      }
    }
    bodyGeo.computeVertexNormals();
  }

  const outerMesh = new THREE.Mesh(bodyGeo, MAT.petOuter);
  outerMesh.castShadow = true;
  bottleAxis.add(outerMesh);

  // Внутренний бликовый слой воды/стенок, чтобы прозрачный ПЭТ чётко читался на сером ковролине
  const innerMesh = new THREE.Mesh(
    new THREE.CylinderGeometry(radius * 0.74, radius * 0.80, len * 0.62, 18, 1, true),
    MAT.petInner
  );
  innerMesh.position.y = -len * 0.11;
  bottleAxis.add(innerMesh);

  // Полупрозрачная голубая этикетка вокруг пояса бутылки
  const labelMat = new THREE.MeshStandardMaterial({
    map: getBottleLabelTexture(labelVariant),
    roughness: 0.32,
    metalness: 0.04,
    transparent: true,
    opacity: 0.88,
  });
  const labelGeo = new THREE.CylinderGeometry(radius * 0.935, radius * 0.935, len * 0.24, 24, 1, true);
  if (squeezed) {
    labelGeo.scale(1.10, 1.0, 0.82);
  }
  const labelMesh = new THREE.Mesh(labelGeo, labelMat);
  labelMesh.position.y = len * 0.01;
  bottleAxis.add(labelMesh);

  // Синяя ребристая крышка + контрольное отрывное колечко
  const cap = new THREE.Mesh(
    new THREE.CylinderGeometry(radius * 0.36, radius * 0.37, len * 0.085, 20),
    MAT.capBlue
  );
  cap.position.y = len * 0.485;
  cap.castShadow = true;
  bottleAxis.add(cap);

  const tamperRing = new THREE.Mesh(
    new THREE.TorusGeometry(radius * 0.36, radius * 0.038, 8, 20),
    MAT.capBlue
  );
  tamperRing.rotation.x = Math.PI * 0.5;
  tamperRing.position.y = len * 0.425;
  bottleAxis.add(tamperRing);

  // Кладём бутылку на бок на ковролин
  const groundR = squeezed ? radius * 0.80 : radius * 0.96;
  bottleAxis.rotation.z = -Math.PI * 0.5;
  bottleAxis.rotation.x = 0.25;
  bottleAxis.position.y = groundR + 0.0015;
  root.add(bottleAxis);

  if (taped) {
    const tape = makeHoldDownTape({
      width: 0.022,
      totalSpan: radius * 5.6,
      archH: groundR * 2.02,
      bodyW: radius * 1.9,
      angle: 0.22,
    });
    tape.rotation.y = Math.PI * 0.5 + 0.18;
    tape.position.x = -len * 0.04;
    root.add(tape);
  }

  return root;
}

/* ---------------- 2. Алюминиевая банка 0.45–0.5 л (целая или смятая) ---------------- */

function buildAluminumCan({ len = 0.148, radius = 0.033, crushed = false, taped = true, theme = 'black_gold' } = {}) {
  const root = new THREE.Group();
  root.add(makeContactPuddle(len * 1.15, radius * 2.6, 0.78));

  const canAxis = new THREE.Group();
  const bodyLen = len * 0.86;
  const bodyGeo = new THREE.CylinderGeometry(radius, radius, bodyLen, 30, 14, true);

  if (crushed) {
    // Смятая посередине алюминиевая банка со складками (по фото 16_46_38.jpg)
    const pos = bodyGeo.attributes.position;
    for (let i = 0; i < pos.count; i++) {
      const vx = pos.getX(i);
      const vy = pos.getY(i);
      const vz = pos.getZ(i);
      const u = Math.abs(vy) / (bodyLen * 0.5); // 0 в центре, 1 у торцов
      const pinch = Math.pow(Math.max(0, 1.0 - u), 1.35);
      const ang = Math.atan2(vz, vx);
      const facet = Math.cos(ang * 3.0 + vy * 35.0) * 0.0024 * pinch;
      const nx = vx * (1.0 + 0.24 * pinch) + facet;
      const nz = vz * (1.0 - 0.44 * pinch) - (vz > 0 ? 0.006 * pinch : 0);
      const ny = vy * (1.0 - 0.05 * pinch);
      pos.setXYZ(i, nx, ny, nz);
    }
    bodyGeo.computeVertexNormals();
  }

  const wrapMat = new THREE.MeshStandardMaterial({
    map: getCanWrapTexture(theme),
    roughness: 0.34,
    metalness: 0.72,
    envMapIntensity: 1.25,
    side: THREE.DoubleSide,
  });
  const bodyMesh = new THREE.Mesh(bodyGeo, wrapMat);
  bodyMesh.castShadow = true;
  canAxis.add(bodyMesh);

  // Серебристые конусные завальцованные ободки и крышки сверху и снизу
  for (const dir of [-1, 1]) {
    const neck = new THREE.Mesh(
      new THREE.CylinderGeometry(
        dir > 0 ? radius * 0.83 : radius * 0.98,
        dir > 0 ? radius * 0.98 : radius * 0.82,
        len * 0.07,
        26
      ),
      MAT.aluRim
    );
    neck.position.y = dir * (bodyLen * 0.5 + len * 0.032);
    neck.castShadow = true;
    canAxis.add(neck);

    const rimTorus = new THREE.Mesh(
      new THREE.TorusGeometry(radius * 0.83, 0.0022, 8, 26),
      MAT.aluRim
    );
    rimTorus.rotation.x = Math.PI * 0.5;
    rimTorus.position.y = dir * (len * 0.5);
    canAxis.add(rimTorus);

    const lid = new THREE.Mesh(
      new THREE.CircleGeometry(radius * 0.81, 24),
      MAT.aluRim
    );
    lid.rotation.x = dir > 0 ? -Math.PI * 0.5 : Math.PI * 0.5;
    lid.position.y = dir * (len * 0.492);
    canAxis.add(lid);
  }

  // Тёмное питьевое отверстие и алюминиевый ключ-кольцо на верхней крышке
  const hole = new THREE.Mesh(new THREE.CircleGeometry(radius * 0.23, 14), MAT.aluHole);
  hole.rotation.x = -Math.PI * 0.5;
  hole.position.set(radius * 0.24, len * 0.495, 0);
  canAxis.add(hole);

  const tabRing = new THREE.Mesh(
    new THREE.TorusGeometry(radius * 0.17, 0.0018, 6, 16),
    MAT.aluRim
  );
  tabRing.rotation.x = Math.PI * 0.5;
  tabRing.position.set(-radius * 0.10, len * 0.498, 0);
  canAxis.add(tabRing);

  const restY = crushed ? radius * 0.82 : radius;
  canAxis.rotation.z = Math.PI * 0.5;
  canAxis.rotation.x = crushed ? 0.12 : 0.45;
  canAxis.position.y = restY + 0.0015;
  root.add(canAxis);

  if (taped) {
    const tape = makeHoldDownTape({
      width: 0.021,
      totalSpan: radius * 5.2,
      archH: (crushed ? radius * 1.48 : radius * 2.02),
      bodyW: radius * 1.85,
      angle: 0.0,
    });
    tape.rotation.y = Math.PI * 0.5 - 0.14;
    root.add(tape);
  }

  return root;
}

/* ---------------- 3. Глянцевая синяя туба печенья (flow-pack Oreo, 19_17_23.jpg) ---------------- */

function buildBlueCookieFlowPack({ len = 0.185, radius = 0.023, taped = true } = {}) {
  const root = new THREE.Group();
  root.add(makeContactPuddle(len * 1.12, radius * 3.0, 0.72));

  const packMat = new THREE.MeshPhysicalMaterial({
    map: getCookieWrapperTexture(),
    roughness: 0.22,
    metalness: 0.08,
    clearcoat: 0.85,
    clearcoatRoughness: 0.15,
    side: THREE.DoubleSide,
  });

  const bodyLen = len * 0.84;
  const geo = new THREE.CylinderGeometry(radius, radius, bodyLen, 22, 10);
  geo.rotateZ(Math.PI * 0.5);
  const pos = geo.attributes.position;
  for (let i = 0; i < pos.count; i++) {
    const x = pos.getX(i);
    const y = pos.getY(i);
    const z = pos.getZ(i);
    // Мягкие заломы плёнки и чуть сплющенное сечение пачки печенья
    const crinkle = Math.sin(x * 85.0 + z * 60.0) * 0.0013;
    pos.setY(i, y * 0.76 + crinkle);
    pos.setZ(i, z * 1.08 + crinkle * 0.7);
  }
  geo.computeVertexNormals();

  const body = new THREE.Mesh(geo, packMat);
  body.position.y = radius * 0.78 + 0.0015;
  body.castShadow = true;
  root.add(body);

  // Плоские гофрированные запаянные хвостики по обоим торцам тубы
  for (const s of [-1, 1]) {
    const finGeo = new THREE.PlaneGeometry(len * 0.11, radius * 2.1, 3, 6);
    finGeo.rotateX(-Math.PI * 0.5);
    const fp = finGeo.attributes.position;
    for (let i = 0; i < fp.count; i++) {
      const fz = fp.getZ(i);
      fp.setY(i, Math.sin(fz * 420.0) * 0.0012);
    }
    finGeo.computeVertexNormals();
    const fin = new THREE.Mesh(finGeo, packMat);
    fin.position.set(s * (bodyLen * 0.5 + len * 0.045), radius * 0.42, 0);
    fin.rotation.z = -s * 0.18;
    fin.castShadow = true;
    root.add(fin);
  }

  if (taped) {
    const tape = makeHoldDownTape({
      width: 0.020,
      totalSpan: 0.135,
      archH: radius * 1.62,
      bodyW: radius * 2.1,
    });
    tape.rotation.y = Math.PI * 0.5 + 0.25;
    root.add(tape);
  }

  return root;
}

/* ---------------- 4. Надутая фольгированная пачка снеков / пакетик чая ---------------- */

function buildPuffedFoilPouch({ w = 0.155, d = 0.118, h = 0.034, variant = 'chips', taped = true } = {}) {
  const root = new THREE.Group();
  root.add(makeContactPuddle(w * 1.15, d * 1.15, 0.68));

  const bagMat = new THREE.MeshPhysicalMaterial({
    map: getChipsBagTexture(variant),
    roughness: 0.26,
    metalness: 0.18,
    clearcoat: 0.72,
    clearcoatRoughness: 0.20,
    side: THREE.DoubleSide,
  });

  // Двухсторонняя «подушка» пачки чипсов с заломами фольги и плоскими запаянными краями
  const geo = new THREE.BoxGeometry(w, h, d, 14, 2, 12);
  const pos = geo.attributes.position;
  for (let i = 0; i < pos.count; i++) {
    const x = pos.getX(i);
    const y = pos.getY(i);
    const z = pos.getZ(i);
    const ux = Math.max(0, 1.0 - Math.pow(Math.abs(x) / (w * 0.5), 1.8));
    const uz = Math.max(0, 1.0 - Math.pow(Math.abs(z) / (d * 0.5), 2.2));
    const pillow = Math.sqrt(ux * uz);
    const crinkle = (Math.sin(x * 65 + z * 52) + Math.cos(x * 38 - z * 74)) * 0.0014 * ux;
    const ny = (y > 0 ? 1 : -1) * (0.0012 + h * 0.52 * pillow) + crinkle;
    pos.setY(i, ny);
  }
  geo.computeVertexNormals();

  const pouch = new THREE.Mesh(geo, bagMat);
  pouch.position.y = h * 0.34 + 0.002;
  pouch.castShadow = true;
  root.add(pouch);

  // Серебристая фольгированная полоска сварного шва по торцам
  for (const sx of [-1, 1]) {
    const seam = new THREE.Mesh(
      new THREE.BoxGeometry(0.008, 0.0022, d * 0.98),
      MAT.foilCrimp
    );
    seam.position.set(sx * (w * 0.5 + 0.002), 0.006, 0);
    root.add(seam);
  }

  if (taped) {
    const tape = makeHoldDownTape({
      width: 0.020,
      totalSpan: d * 1.24,
      archH: h * 0.95,
      bodyW: d * 0.92,
      angle: 0.14,
    });
    root.add(tape);
  }

  return root;
}

/* ---------------- 5. Трапециевидное крыло «17» (19_17_23.jpg) ---------------- */

function buildWingFin17() {
  const root = new THREE.Group();
  root.add(makeContactPuddle(0.21, 0.18, 0.65));

  const shape = new THREE.Shape();
  shape.moveTo(-0.092, -0.075);
  shape.lineTo(0.088, -0.048);
  shape.lineTo(0.064, 0.076);
  shape.lineTo(-0.068, 0.082);
  shape.closePath();

  const geo = new THREE.ExtrudeGeometry(shape, {
    depth: 0.007,
    bevelEnabled: true,
    bevelThickness: 0.002,
    bevelSize: 0.003,
    bevelSegments: 2,
  });
  geo.rotateX(-Math.PI * 0.5);

  // Нормализуем UV для точного наложения ливреи «17»
  geo.computeBoundingBox();
  const bb = geo.boundingBox;
  const uv = geo.attributes.uv;
  const pos = geo.attributes.position;
  for (let i = 0; i < pos.count; i++) {
    const u = (pos.getX(i) - bb.min.x) / Math.max(1e-4, bb.max.x - bb.min.x);
    const v = (pos.getZ(i) - bb.min.z) / Math.max(1e-4, bb.max.z - bb.min.z);
    uv.setXY(i, u, 1.0 - v);
  }
  uv.needsUpdate = true;

  const mat = new THREE.MeshStandardMaterial({
    map: getWing17Texture(),
    roughness: 0.52,
    metalness: 0.04,
  });
  const mesh = new THREE.Mesh(geo, mat);
  mesh.position.y = 0.0035;
  mesh.castShadow = true;
  root.add(mesh);

  return root;
}

/* ---------------- 6. Сложенный бумажный самолётик (19_17_23.jpg) ---------------- */

function buildFoldedPaperPlane(len = 0.225) {
  const root = new THREE.Group();
  root.add(makeContactPuddle(len * 1.05, len * 0.44, 0.62));

  const halfL = len * 0.5;
  const span = len * 0.21;
  const keelH = 0.026;
  const wingH = 0.029;

  // Вершины классического бумажного самолётика-дротика с V-килем и отогнутыми консолями
  const nose = [halfL, 0.015, 0];
  const keelTail = [-halfL, 0.003, 0];
  const foldTailL = [-halfL * 0.96, keelH, -0.007];
  const foldTailR = [-halfL * 0.96, keelH, 0.007];
  const tipL = [-halfL * 0.92, wingH, -span];
  const tipR = [-halfL * 0.92, wingH, span];

  const verts = new Float32Array([
    // Левая грань киля
    ...nose, ...keelTail, ...foldTailL,
    // Правая грань киля
    ...nose, ...foldTailR, ...keelTail,
    // Левое крыло
    ...nose, ...foldTailL, ...tipL,
    // Правое крыло
    ...nose, ...tipR, ...foldTailR,
  ]);
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(verts, 3));
  geo.computeVertexNormals();

  const plane = new THREE.Mesh(geo, MAT.paperWhite);
  plane.castShadow = true;
  root.add(plane);

  // Красная носовая вставка и полоски на законцовках (как на фото 19_17_23.jpg)
  const noseCapVerts = new Float32Array([
    halfL + 0.001, 0.0155, 0,
    halfL * 0.42, 0.021, -span * 0.29,
    halfL * 0.42, 0.021, span * 0.29,
  ]);
  const noseGeo = new THREE.BufferGeometry();
  noseGeo.setAttribute('position', new THREE.BufferAttribute(noseCapVerts, 3));
  noseGeo.computeVertexNormals();
  const noseCap = new THREE.Mesh(noseGeo, MAT.paperRed);
  root.add(noseCap);

  plane.rotation.x = 0.14; // чуть наклонён на одно крыло на полу
  return root;
}

/* ---------------- 7. Объёмный комок мятой бумаги и смятый бумажный стакан ---------------- */

function buildCrumpledPaperBall(radius = 0.032, seed = 1) {
  const root = new THREE.Group();
  root.add(makeContactPuddle(radius * 2.5, radius * 2.5, 0.64));

  const geo = new THREE.IcosahedronGeometry(radius, 2);
  const pos = geo.attributes.position;
  for (let i = 0; i < pos.count; i++) {
    const x = pos.getX(i);
    const y = pos.getY(i);
    const z = pos.getZ(i);
    const fold =
      Math.sin(x * 130 + seed * 2.1) * 0.18 +
      Math.cos(y * 145 - seed * 1.3) * 0.16 +
      Math.sin(z * 120 + x * 90) * 0.14;
    const scale = 0.86 + fold;
    pos.setXYZ(i, x * scale, y * scale * 0.78, z * scale);
  }
  geo.computeVertexNormals();

  // Плоские грани (flatShading) дают честные острые заломы мятого бумажного листа
  const mat = new THREE.MeshStandardMaterial({
    color: 0xefede5,
    roughness: 0.92,
    metalness: 0.0,
    flatShading: true,
  });
  const ball = new THREE.Mesh(geo, mat);
  ball.position.y = radius * 0.62 + 0.002;
  ball.castShadow = true;
  root.add(ball);
  return root;
}

function buildCrushedPaperCup() {
  const root = new THREE.Group();
  root.add(makeContactPuddle(0.13, 0.10, 0.68));

  const cupMat = new THREE.MeshStandardMaterial({
    color: 0xe7decb,
    roughness: 0.84,
    metalness: 0.0,
    side: THREE.DoubleSide,
  });

  const h = 0.105;
  const rTop = 0.041;
  const rBot = 0.028;
  const geo = new THREE.CylinderGeometry(rTop, rBot, h, 24, 8, true);
  geo.rotateZ(Math.PI * 0.5);
  // Сплющиваем стаканчик сверху-вниз, как если на него наступили
  const pos = geo.attributes.position;
  for (let i = 0; i < pos.count; i++) {
    const x = pos.getX(i);
    const y = pos.getY(i);
    const z = pos.getZ(i);
    const u = (x / h) + 0.5; // 0 дно -> 1 горловина
    const squash = 0.56 + 0.25 * (1 - u);
    pos.setY(i, y * squash + Math.sin(z * 80 + x * 45) * 0.0014);
    pos.setZ(i, z * (1.0 + 0.24 * u));
  }
  geo.computeVertexNormals();

  const cup = new THREE.Mesh(geo, cupMat);
  cup.position.y = 0.024;
  cup.castShadow = true;
  root.add(cup);

  const bottom = new THREE.Mesh(new THREE.CircleGeometry(rBot * 0.96, 18), cupMat);
  bottom.rotation.y = -Math.PI * 0.5;
  bottom.position.set(-h * 0.48, 0.024, 0);
  root.add(bottom);

  const rim = new THREE.Mesh(new THREE.TorusGeometry(rTop, 0.0026, 8, 24), MAT.paperWhite);
  rim.rotation.y = Math.PI * 0.5;
  rim.scale.set(1.22, 0.58, 1.0);
  rim.position.set(h * 0.5, 0.024, 0);
  root.add(rim);

  return root;
}

/* ---------------- 8. Печатная плата FR-4 с SMD-компонентами (19_17_23.jpg) ---------------- */

function buildElectronicPcb({ w = 0.074, d = 0.068, taped = true } = {}) {
  const root = new THREE.Group();
  root.add(makeContactPuddle(w * 1.24, d * 1.24, 0.65));

  const boardMat = new THREE.MeshStandardMaterial({
    map: getPcbTexture(),
    roughness: 0.44,
    metalness: 0.16,
  });

  const board = new THREE.Mesh(new THREE.BoxGeometry(w, 0.0024, d), boardMat);
  board.position.y = 0.0034;
  board.castShadow = true;
  root.add(board);

  // Микросхема QFP в центре и вспомогательный контроллер
  const mcu = new THREE.Mesh(new THREE.BoxGeometry(w * 0.28, 0.0032, d * 0.28), MAT.smdChip);
  mcu.position.set(-w * 0.08, 0.006, -d * 0.06);
  mcu.castShadow = true;
  root.add(mcu);

  const reg = new THREE.Mesh(new THREE.BoxGeometry(w * 0.18, 0.0036, d * 0.16), MAT.smdChip);
  reg.position.set(w * 0.20, 0.006, d * 0.16);
  root.add(reg);

  // Серебристые SMD-конденсаторы
  for (const [cx, cz] of [[0.22, -0.18], [-0.24, 0.20]]) {
    const cap = new THREE.Mesh(new THREE.CylinderGeometry(0.0045, 0.0045, 0.0065, 12), MAT.aluRim);
    cap.position.set(w * cx, 0.0078, d * cz);
    cap.castShadow = true;
    root.add(cap);
  }

  if (taped) {
    const tape = makeHoldDownTape({
      width: 0.018,
      totalSpan: Math.max(w, d) * 1.65,
      archH: 0.0115,
      bodyW: w * 0.92,
      angle: 0.42,
    });
    root.add(tape);
  }

  return root;
}

/* ---------------- 9. Строительная рулетка с вытянутой жёлтой лентой (19_17_23.jpg) ---------------- */

function buildTapeMeasure({ bladeLen = 1.04 } = {}) {
  const root = new THREE.Group();
  root.add(makeContactPuddle(0.11, 0.10, 0.78));

  // Чёрно-жёлтый обрезиненный корпус рулетки
  const caseBody = new THREE.Mesh(new THREE.CylinderGeometry(0.038, 0.038, 0.034, 22), MAT.rubberDark);
  caseBody.rotation.z = Math.PI * 0.5;
  caseBody.position.set(0, 0.038, 0);
  caseBody.castShadow = true;
  root.add(caseBody);

  const sideDiscs = new THREE.Mesh(new THREE.CylinderGeometry(0.028, 0.028, 0.036, 20), MAT.plasticYellow);
  sideDiscs.rotation.z = Math.PI * 0.5;
  sideDiscs.position.set(0, 0.038, 0);
  root.add(sideDiscs);

  const noseFoot = new THREE.Mesh(new THREE.BoxGeometry(0.033, 0.026, 0.044), MAT.rubberDark);
  noseFoot.position.set(0, 0.015, -0.022);
  noseFoot.castShadow = true;
  root.add(noseFoot);

  // Вытянутое жёлтое стальное полотно с миллиметровой шкалой и металлическим зацепом
  const bladeGeo = new THREE.PlaneGeometry(0.022, bladeLen, 3, 1);
  bladeGeo.rotateX(-Math.PI * 0.5);
  // Лёгкий поперечный желобок жёсткости ленты рулетки
  const bp = bladeGeo.attributes.position;
  for (let i = 0; i < bp.count; i++) {
    const bx = bp.getX(i);
    bp.setY(i, Math.abs(bx) < 0.004 ? 0.0028 : 0.0052);
  }
  bladeGeo.computeVertexNormals();

  const bladeMat = new THREE.MeshStandardMaterial({
    map: getRulerBladeTexture(),
    roughness: 0.34,
    metalness: 0.28,
    side: THREE.DoubleSide,
  });
  const blade = new THREE.Mesh(bladeGeo, bladeMat);
  blade.position.set(0, 0.002, -0.042 - bladeLen * 0.5);
  blade.castShadow = true;
  root.add(blade);

  const endHook = new THREE.Mesh(new THREE.BoxGeometry(0.024, 0.009, 0.004), MAT.aluRim);
  endHook.position.set(0, 0.006, -0.042 - bladeLen);
  root.add(endHook);

  // Маленькое колечко белого скотча рядом с корпусом рулетки (как в левом нижнем углу 19_17_23.jpg)
  const miniRoll = new THREE.Mesh(
    new THREE.CylinderGeometry(0.022, 0.022, 0.014, 20, 1, true),
    HOLD_TAPE_MAT
  );
  miniRoll.position.set(0.042, 0.009, 0.056);
  miniRoll.castShadow = true;
  root.add(miniRoll);

  return root;
}

/* ---------------- 10. Свободная синяя пластиковая крышка от бутылки ---------------- */

function buildLooseBottleCap() {
  const g = new THREE.Group();
  g.add(makeContactPuddle(0.042, 0.042, 0.52));
  const wall = new THREE.Mesh(
    new THREE.CylinderGeometry(0.0155, 0.016, 0.012, 18, 1, true),
    MAT.capBlue
  );
  wall.position.y = 0.0075;
  wall.castShadow = true;
  g.add(wall);
  const top = new THREE.Mesh(new THREE.CircleGeometry(0.0155, 18), MAT.capBlue);
  top.rotation.x = -Math.PI * 0.5;
  top.position.y = 0.0135;
  g.add(top);
  return g;
}

/* ============================================================================
   РАСКЛАДКА МУСОРА ПО АРЕНЕ 3.0 × 3.0 М
   - Центральный круг посадки дрона (r < 0.35 м) чист, чтобы опоры и защита винтов
     Пионера Мини 2 садились ровно на ковролин.
   - Ближний пояс (0.39 .. 0.72 м) сразу попадает в основной кадр вокруг дрона!
   - Средний и дальний пояса (0.72 .. 1.36 м) точно повторяют ортофото 19_17_23.jpg.
   ============================================================================ */

const TRASH_SPECS = [
  // --- Ближний пояс вокруг дрона (крупно и отчётливо видно сразу после посадки) ---
  {
    kind: 'bottle_squeezed',
    fraction: 'plastic',
    label: 'ПЭТ-бутылка 0.5л',
    x: -0.45,
    z: 0.30,
    rot: -0.68,
    opts: { squeezed: true, taped: true, labelVariant: 'sky' },
    size: { w: 0.205, h: 0.062, d: 0.062 },
  },
  {
    kind: 'can',
    fraction: 'metal',
    label: 'Банка алюминиевая',
    x: 0.47,
    z: 0.26,
    rot: 0.52,
    opts: { crushed: false, taped: true, theme: 'black_blue' },
    size: { w: 0.148, h: 0.066, d: 0.066 },
  },
  {
    kind: 'pcb',
    fraction: 'other',
    label: 'Печатная плата FR-4',
    x: -0.36,
    z: -0.28,
    rot: 0.38,
    opts: { w: 0.076, d: 0.068, taped: true },
    size: { w: 0.076, h: 0.012, d: 0.068 },
  },
  {
    kind: 'chips_bag',
    fraction: 'plastic',
    label: 'Пачка снеков',
    x: -0.06,
    z: 0.66,
    rot: -0.36,
    opts: { w: 0.16, d: 0.12, h: 0.035, variant: 'chips', taped: true },
    size: { w: 0.16, h: 0.035, d: 0.12 },
  },
  {
    kind: 'paper_ball',
    fraction: 'paper',
    label: 'Мятая бумага',
    x: 0.39,
    z: -0.32,
    rot: 1.15,
    opts: { radius: 0.031, seed: 3 },
    size: { w: 0.065, h: 0.052, d: 0.065 },
  },
  {
    kind: 'tea_sachet',
    fraction: 'plastic',
    label: 'Пакетик чая фольга',
    x: -0.56,
    z: -0.02,
    rot: 0.94,
    opts: { w: 0.078, d: 0.066, h: 0.014, variant: 'tea', taped: true },
    size: { w: 0.078, h: 0.014, d: 0.066 },
  },

  // --- Средний и дальний пояса клетки (точная композиция ортофото 19_17_23.jpg) ---
  {
    kind: 'wing_17',
    fraction: 'paper',
    label: 'Крыло «17»',
    x: -0.14,
    z: -0.68,
    rot: 0.12,
    opts: {},
    size: { w: 0.185, h: 0.012, d: 0.155 },
  },
  {
    kind: 'paper_plane',
    fraction: 'paper',
    label: 'Бумажный самолётик',
    x: -0.58,
    z: -0.48,
    rot: 1.98,
    opts: { len: 0.23 },
    size: { w: 0.23, h: 0.032, d: 0.095 },
  },
  {
    kind: 'can',
    fraction: 'metal',
    label: 'Банка смятая',
    x: 0.36,
    z: -0.50,
    rot: -0.48,
    opts: { crushed: true, taped: true, theme: 'black_gold' },
    size: { w: 0.148, h: 0.056, d: 0.072 },
  },
  {
    kind: 'cookie_pack',
    fraction: 'plastic',
    label: 'Упаковка печенья',
    x: -0.18,
    z: -1.14,
    rot: 1.12,
    opts: { taped: true },
    size: { w: 0.19, h: 0.038, d: 0.052 },
  },
  {
    kind: 'pcb',
    fraction: 'other',
    label: 'Плата электроники',
    x: 0.44,
    z: -0.10,
    rot: -0.22,
    opts: { w: 0.074, d: 0.066, taped: true },
    size: { w: 0.074, h: 0.012, d: 0.066 },
  },
  {
    kind: 'bottle_squeezed',
    fraction: 'plastic',
    label: 'ПЭТ-бутылка 0.5л',
    x: -0.96,
    z: -0.98,
    rot: 2.25,
    opts: { squeezed: false, taped: true, labelVariant: 'aqua' },
    size: { w: 0.205, h: 0.062, d: 0.062 },
  },
  {
    kind: 'bottle_squeezed',
    fraction: 'plastic',
    label: 'ПЭТ-бутылка сжатая',
    x: 0.86,
    z: -1.04,
    rot: 2.38,
    opts: { squeezed: true, taped: true, labelVariant: 'aqua' },
    size: { w: 0.205, h: 0.060, d: 0.062 },
  },
  {
    kind: 'loose_cap',
    fraction: 'plastic',
    label: 'Крышка ПЭТ',
    x: 0.77,
    z: -0.95,
    rot: 0.4,
    opts: {},
    size: { w: 0.032, h: 0.014, d: 0.032 },
  },
  {
    kind: 'can',
    fraction: 'metal',
    label: 'Банка энергетика',
    x: -1.34,
    z: -0.76,
    rot: 1.56,
    opts: { crushed: true, taped: true, theme: 'black_lime' },
    size: { w: 0.152, h: 0.058, d: 0.070 },
  },
  {
    kind: 'bottle_squeezed',
    fraction: 'plastic',
    label: 'ПЭТ-бутылка 0.5л',
    x: -1.14,
    z: 0.18,
    rot: 0.36,
    opts: { squeezed: false, taped: true, labelVariant: 'aqua' },
    size: { w: 0.205, h: 0.062, d: 0.062 },
  },
  {
    kind: 'paper_cup',
    fraction: 'paper',
    label: 'Бумажный стакан',
    x: 0.80,
    z: 0.22,
    rot: -0.82,
    opts: {},
    size: { w: 0.105, h: 0.048, d: 0.088 },
  },
  {
    kind: 'can',
    fraction: 'metal',
    label: 'Банка алюминиевая',
    x: 0.48,
    z: 0.98,
    rot: -0.80,
    opts: { crushed: false, taped: true, theme: 'black_gold' },
    size: { w: 0.148, h: 0.066, d: 0.066 },
  },
  {
    kind: 'can',
    fraction: 'metal',
    label: 'Банка алюминиевая',
    x: 0.94,
    z: 0.84,
    rot: 0.38,
    opts: { crushed: true, taped: true, theme: 'black_lime' },
    size: { w: 0.148, h: 0.058, d: 0.070 },
  },
  {
    kind: 'bottle_squeezed',
    fraction: 'plastic',
    label: 'ПЭТ-бутылка 0.5л',
    x: -0.22,
    z: 1.16,
    rot: 2.86,
    opts: { squeezed: true, taped: false, labelVariant: 'sky' },
    size: { w: 0.200, h: 0.060, d: 0.062 },
  },
  {
    kind: 'paper_ball',
    fraction: 'paper',
    label: 'Комок бумаги',
    x: -0.76,
    z: 0.68,
    rot: 2.1,
    opts: { radius: 0.034, seed: 9 },
    size: { w: 0.068, h: 0.055, d: 0.068 },
  },
  {
    kind: 'tape_measure',
    fraction: 'other',
    label: 'Рулетка измерительная',
    x: -1.34,
    z: 0.88,
    rot: 0.01,
    opts: { bladeLen: 1.02 },
    size: { w: 0.08, h: 0.074, d: 1.08 },
  },
];

export function buildTrashItems() {
  const group = new THREE.Group();
  group.name = 'trash-items';
  const items = [];

  for (const spec of TRASH_SPECS) {
    let obj = null;
    switch (spec.kind) {
      case 'bottle_squeezed':
        obj = buildPetWaterBottle(spec.opts);
        break;
      case 'can':
        obj = buildAluminumCan(spec.opts);
        break;
      case 'cookie_pack':
        obj = buildBlueCookieFlowPack(spec.opts);
        break;
      case 'chips_bag':
      case 'tea_sachet':
        obj = buildPuffedFoilPouch(spec.opts);
        break;
      case 'wing_17':
        obj = buildWingFin17();
        break;
      case 'paper_plane':
        obj = buildFoldedPaperPlane(spec.opts?.len || 0.225);
        break;
      case 'paper_ball':
        obj = buildCrumpledPaperBall(spec.opts?.radius || 0.032, spec.opts?.seed || 1);
        break;
      case 'paper_cup':
        obj = buildCrushedPaperCup();
        break;
      case 'pcb':
        obj = buildElectronicPcb(spec.opts);
        break;
      case 'tape_measure':
        obj = buildTapeMeasure(spec.opts);
        break;
      case 'loose_cap':
        obj = buildLooseBottleCap();
        break;
      default:
        break;
    }
    if (!obj) continue;

    obj.position.set(spec.x, 0, spec.z);
    obj.rotation.y = spec.rot || 0;
    group.add(obj);

    items.push({
      x: spec.x,
      z: spec.z,
      r: Math.max(spec.size.w, spec.size.d) * 0.5,
      kind: spec.kind,
      fraction: spec.fraction,
      label: spec.label,
      size: spec.size,
    });
  }

  return { group, items };
}
