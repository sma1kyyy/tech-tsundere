import * as THREE from '../../vendor/three.module.min.js';
import { DIM, MOTORS, motorPos } from './spec.js';

/* ============================================================
   Корпус «Геоскан Пионер Мини 2».

   Собран по официальному рендеру: глянцевая белая каплевидная
   скорлупа, чёрный модуль камеры на носу, трассовые лучи с
   треугольными окнами, моторные площадки и конусные посадочные
   опоры с медным кольцом на пятке.

   Все размеры берутся из spec.js (DIM) — здесь нет «магических»
   чисел, кроме технических параметров фасок и расположения
   мелких деталей.

   Оси: +X — вправо, +Y — вверх, +Z — нос дрона. Ноль по Y — пол.
   ============================================================ */

const BODY_TOP = DIM.bodyY + DIM.bodyH / 2;
const BODY_BOT = DIM.bodyY - DIM.bodyH / 2;

/* --- фаски отливки: плоская «площадка» сверху, скругление плеча --- */
const BEVEL_T = 0.010;   /* высота фаски по вертикали */
const BEVEL_S = 0.0065;  /* заход фаски внутрь контура */

/* --- план корпуса: полуширина в зависимости от z (нос = +Z) ---
   Рендер: широкая середина, сужение к носу и к хвосту,
   хвост «лодочный», нос — тупой под модуль камеры.        */
const PLAN = [
  [0.0000, 0.0300],
  [0.0400, 0.0352],
  [0.1100, 0.0432],
  [0.2100, 0.0498],
  [0.3300, 0.0538],
  [0.4600, 0.0552],
  [0.6000, 0.0546],
  [0.7300, 0.0518],
  [0.8400, 0.0462],
  [0.9200, 0.0384],
  [0.9700, 0.0272],
  [1.0000, 0.0142]
];

const planCurve = new THREE.SplineCurve(PLAN.map(([t, w]) => new THREE.Vector2(t, w)));

function smoothstep(e0, e1, x) {
  const t = Math.min(1, Math.max(0, (x - e0) / (e1 - e0)));
  return t * t * (3 - 2 * t);
}

/* полуширина корпуса на половине высоты, в произвольном z */
function planHalfWidth(z) {
  const t = (DIM.bodyL / 2 - z) / DIM.bodyL;
  return planCurve.getPoint(Math.min(1, Math.max(0, t))).y;
}

/* «Юбка»: низ корпуса меньшего сечения */
function skirtFactor(y) {
  const k = (DIM.bodyY - y) / (DIM.bodyH / 2);
  return k > 0 ? 1 - 0.14 * smoothstep(0, 1, k) : 1;
}

/* полуширина поверхности на высоте y: контур + фаски + юбка */
function surfaceHalfWidth(y, z) {
  let inset = 0;
  const dTop = BODY_TOP - y;
  if (dTop >= 0 && dTop < BEVEL_T) inset += BEVEL_S * Math.sqrt(1 - (dTop / BEVEL_T) ** 2);
  const dBot = y - BODY_BOT;
  if (dBot >= 0 && dBot < BEVEL_T) inset += BEVEL_S * Math.sqrt(1 - (dBot / BEVEL_T) ** 2);
  const zk = (DIM.bodyY - y) / (DIM.bodyH / 2);
  const zShrink = zk > 0 ? 1 - 0.06 * smoothstep(0, 1, zk) : 1;
  return planHalfWidth(z) * skirtFactor(y) * zShrink - inset;
}

/* ------------------------------------------------------------
   Корпус: ExtrudeGeometry с фаской по контуру-плану.
   ------------------------------------------------------------ */
function buildBody(M) {
  const N = 46;
  const shape = new THREE.Shape();
  const right = [];
  const left = [];
  for (let i = 0; i <= N; i++) {
    const t = i / N;
    const z = DIM.bodyL / 2 - t * DIM.bodyL;
    const w = planCurve.getPoint(t).y;
    right.push(new THREE.Vector2(w, -z));
    left.push(new THREE.Vector2(-w, -z));
  }
  const ring = right.concat(left.reverse());
  shape.moveTo(ring[0].x, ring[0].y);
  for (let i = 1; i < ring.length; i++) shape.lineTo(ring[i].x, ring[i].y);
  shape.closePath();

  const geo = new THREE.ExtrudeGeometry(shape, {
    depth: DIM.bodyH - 2 * BEVEL_T,
    bevelEnabled: true,
    bevelThickness: BEVEL_T,
    bevelSize: BEVEL_S,
    bevelOffset: 0,
    bevelSegments: 6,
    curveSegments: 24,
    steps: 1
  });

  /* контур-план лежит в XZ, выдавливание идёт вверх */
  geo.rotateX(-Math.PI / 2);

  geo.computeBoundingBox();
  const bb = geo.boundingBox;
  geo.translate(0, DIM.bodyY - (bb.min.y + bb.max.y) / 2, 0);

  /* «Юбка» — низ меньшего сечения */
  const pos = geo.attributes.position;
  for (let i = 0; i < pos.count; i++) {
    const x = pos.getX(i), y = pos.getY(i), z = pos.getZ(i);
    const k = (DIM.bodyY - y) / (DIM.bodyH / 2);
    if (k > 0) {
      const s = smoothstep(0, 1, k);
      pos.setXYZ(i, x * (1 - 0.14 * s), y, z * (1 - 0.06 * s));
    }
  }
  geo.computeVertexNormals();

  const mesh = new THREE.Mesh(geo, M.shell);
  mesh.name = 'hull-body';
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  return mesh;
}

/* ------------------------------------------------------------
   Полоса, лежащая на поверхности борта/плеча корпуса.
   Строится по аналитической поверхности, поэтому шов
   «обтягивает» скорлупу, а не висит в воздухе.
   ------------------------------------------------------------ */
function flankStrip({ side, y0, y1, z0, z1, rows, cols, offset, material }) {
  const verts = [];
  const idx = [];
  for (let i = 0; i <= rows; i++) {
    const ty = i / rows;
    const y = y0 + (y1 - y0) * ty;
    for (let j = 0; j <= cols; j++) {
      const tz = j / cols;
      const z = z0 + (z1 - z0) * tz;
      const x = side * (surfaceHalfWidth(y, z) + offset);
      verts.push(x, y, z);
    }
  }
  for (let i = 0; i < rows; i++) {
    for (let j = 0; j < cols; j++) {
      const a = i * (cols + 1) + j;
      const b = a + 1;
      const c = a + cols + 1;
      const d = c + 1;
      if (side > 0) idx.push(a, b, c, b, d, c);
      else idx.push(a, c, b, b, c, d);
    }
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(verts, 3));
  geo.setIndex(idx);
  geo.computeVertexNormals();
  const mesh = new THREE.Mesh(geo, material);
  mesh.castShadow = false;
  mesh.receiveShadow = true;
  return mesh;
}

/* ------------------------------------------------------------
   Модуль камеры на носу: чёрный корпус с объективом.
   ------------------------------------------------------------ */
function roundedRectShape(w, h, r) {
  const s = new THREE.Shape();
  const x = -w / 2, y = -h / 2;
  s.moveTo(x + r, y);
  s.lineTo(x + w - r, y);
  s.quadraticCurveTo(x + w, y, x + w, y + r);
  s.lineTo(x + w, y + h - r);
  s.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
  s.lineTo(x + r, y + h);
  s.quadraticCurveTo(x, y + h, x, y + h - r);
  s.lineTo(x, y + r);
  s.quadraticCurveTo(x, y, x + r, y);
  return s;
}

function buildCameraPod(M) {
  const pod = new THREE.Group();
  pod.name = 'cameraPod';
  /* наклон вниз 15° — камера смотрит вперёд-вниз */
  pod.rotation.x = THREE.MathUtils.degToRad(15);
  /* модуль наполовину утоплен: выступает ~1/3 глубины */
  pod.position.set(DIM.camX, DIM.camY, DIM.camZ - 0.0025);

  const bevel = 0.002;
  const geo = new THREE.ExtrudeGeometry(
    roundedRectShape(DIM.camW, DIM.camH, 0.006),
    {
      depth: DIM.camD - 2 * bevel,
      bevelEnabled: true,
      bevelThickness: bevel,
      bevelSize: 0.0018,
      bevelOffset: 0,
      bevelSegments: 3,
      curveSegments: 12,
      steps: 1
    }
  );
  geo.center();
  const body = new THREE.Mesh(geo, M.dark);
  body.name = 'camera-housing';
  body.castShadow = true;
  body.receiveShadow = true;
  pod.add(body);

  /* объектив: тёмная линза + тонкое медное кольцо */
  const lensGeo = new THREE.CylinderGeometry(DIM.lensR, DIM.lensR * 0.96, 0.004, 28, 1, true);
  lensGeo.rotateX(Math.PI / 2);
  const lens = new THREE.Mesh(lensGeo, M.glass);
  lens.position.set(0, 0, DIM.camD / 2 + 0.0012);
  lens.castShadow = true;
  pod.add(lens);

  const capGeo = new THREE.CircleGeometry(DIM.lensR * 0.96, 28);
  const cap = new THREE.Mesh(capGeo, M.glass);
  cap.position.set(0, 0, DIM.camD / 2 + 0.0033);
  pod.add(cap);

  const ringGeo = new THREE.TorusGeometry(DIM.lensR + 0.0009, 0.0009, 8, 30);
  const ring = new THREE.Mesh(ringGeo, M.copper);
  ring.position.set(0, 0, DIM.camD / 2 + 0.0008);
  ring.castShadow = true;
  pod.add(ring);

  return pod;
}

/* ------------------------------------------------------------
   Луч: плоская ферма с тремя треугольными окнами и
   продольным ребром жёсткости сверху.
   ------------------------------------------------------------ */
function buildArm(M, motor, index) {
  const p = motorPos(motor);
  const theta = Math.atan2(p.z, p.x);

  const g = new THREE.Group();
  g.name = 'hull-arm-' + index;
  g.position.set(p.x, 0, p.z);
  g.rotation.y = -theta;   /* локальный +X — от корпуса к мотору */

  const U_INNER = -0.1360;   /* конец луча внутри корпуса */
  const U_OUTER = 0.0080;    /* чуть за центром мотора */
  const REACH = 0.1793;      /* расстояние от центра мотора до центра корпуса */

  /* верхняя плоскость луча: у корпуса ниже, у мотора — DIM.armY */
  const topPlane = (u) => DIM.armY - 0.0045 * Math.min(1, Math.max(0, -u / REACH));

  const half = DIM.armW / 2;

  /* --- ферма: верхняя полка + вертикальная стенка с окнами --- */
  const FLANGE_T = 0.0042;   /* толщина верхней полки */
  const WEB_T = 0.0032;      /* толщина вертикальной стенки */
  const WEB_D = 0.0140;      /* глубина стенки под полкой */

  /* треугольные окна стенки в ряд: основание — по нижней кромке,
     вершина смотрит вверх, к полке */
  const WINDOWS = [-0.0950, -0.0650, -0.0350];
  const WIN_SPAN = 0.0200;    // длина основания окна

  /* --- верхняя полка: широкая белая плита с продольным ребром --- */
  const shape = new THREE.Shape();
  shape.moveTo(U_INNER, -half);
  shape.lineTo(U_OUTER, -half);
  shape.lineTo(U_OUTER, half);
  shape.lineTo(U_INNER, half);
  shape.closePath();

  const beamGeo = new THREE.ExtrudeGeometry(shape, {
    depth: FLANGE_T - 0.0016,
    bevelEnabled: true,
    bevelThickness: 0.0008,
    bevelSize: 0.0007,
    bevelOffset: 0,
    bevelSegments: 2,
    curveSegments: 4,
    steps: 1
  });
  beamGeo.rotateX(-Math.PI / 2);
  beamGeo.computeBoundingBox();
  const bb = beamGeo.boundingBox;
  beamGeo.translate(0, -(bb.min.y + bb.max.y) / 2, 0);

  const bp = beamGeo.attributes.position;
  for (let i = 0; i < bp.count; i++) {
    const u = bp.getX(i);
    bp.setY(i, bp.getY(i) + topPlane(u) - FLANGE_T / 2);
  }
  beamGeo.computeVertexNormals();

  const beam = new THREE.Mesh(beamGeo, M.frame);
  beam.name = 'hull-beam-' + index;
  beam.castShadow = true;
  beam.receiveShadow = true;
  g.add(beam);

  /* --- вертикальная стенка: крупные треугольные проёмы видно
         насквозь, ферма читается как ферма и сбоку --- */
  const WEB_U0 = -0.1180;   /* у корпуса стенка сходит на нет */
  const WEB_U1 = -0.0060;   /* у мотора уходит в стойку */
  const RAMP_U = -0.1010;   /* где стенка набирает полную глубину */

  const webShape = new THREE.Shape();
  webShape.moveTo(WEB_U0, 0);
  webShape.lineTo(WEB_U1, 0);
  const NB = 10;
  for (let i = 0; i <= NB; i++) {
    const u = WEB_U1 + (WEB_U0 - WEB_U1) * (i / NB);
    const k = Math.min(1, Math.max(0, (u - WEB_U0) / (RAMP_U - WEB_U0)));
    webShape.lineTo(u, -WEB_D * k);
  }
  webShape.closePath();

  const webHole = (uBase) => {
    const pth = new THREE.Path();
    pth.moveTo(uBase, -(WEB_D - 0.0018));
    pth.lineTo(uBase + WIN_SPAN, -(WEB_D - 0.0018));
    pth.lineTo(uBase + WIN_SPAN / 2, -0.0018);
    pth.closePath();
    return pth;
  };
  for (const uBase of WINDOWS) webShape.holes.push(webHole(uBase));

  const webGeo = new THREE.ExtrudeGeometry(webShape, {
    depth: WEB_T - 0.0012,
    bevelEnabled: true,
    bevelThickness: 0.0006,
    bevelSize: 0.0005,
    bevelOffset: 0,
    bevelSegments: 2,
    curveSegments: 4,
    steps: 1
  });
  webGeo.computeBoundingBox();
  const wb = webGeo.boundingBox;
  webGeo.translate(0, 0, -(wb.min.z + wb.max.z) / 2);

  const wp = webGeo.attributes.position;
  for (let i = 0; i < wp.count; i++) {
    const u = wp.getX(i);
    wp.setY(i, wp.getY(i) + topPlane(u) - FLANGE_T);
  }
  webGeo.computeVertexNormals();

  const web = new THREE.Mesh(webGeo, M.frame);
  web.name = 'hull-web-' + index;
  web.castShadow = true;
  web.receiveShadow = true;
  g.add(web);

  /* --- продольное ребро жёсткости сверху --- */
  const RIB_H = 0.0055;
  const RIB_HALF = 0.0050;
  const ribShape = new THREE.Shape();
  ribShape.moveTo(-0.1300, -RIB_HALF);
  ribShape.lineTo(-0.0180, -RIB_HALF);
  ribShape.lineTo(-0.0180, RIB_HALF);
  ribShape.lineTo(-0.1300, RIB_HALF);
  ribShape.closePath();

  const ribGeo = new THREE.ExtrudeGeometry(ribShape, {
    depth: RIB_H - 0.0016,
    bevelEnabled: true,
    bevelThickness: 0.0008,
    bevelSize: 0.0006,
    bevelOffset: 0,
    bevelSegments: 2,
    curveSegments: 2,
    steps: 1
  });
  ribGeo.rotateX(-Math.PI / 2);
  ribGeo.computeBoundingBox();
  const rb = ribGeo.boundingBox;
  ribGeo.translate(0, -(rb.min.y + rb.max.y) / 2, 0);

  const rp = ribGeo.attributes.position;
  for (let i = 0; i < rp.count; i++) {
    const u = rp.getX(i);
    rp.setY(i, rp.getY(i) + topPlane(u) + RIB_H / 2);
  }
  ribGeo.computeVertexNormals();

  const rib = new THREE.Mesh(ribGeo, M.frame);
  rib.name = 'hull-rib-' + index;
  rib.castShadow = true;
  rib.receiveShadow = true;
  g.add(rib);

  /* --- моторная площадка --- */
  const podProfile = [
    new THREE.Vector2(0.0000, 0.0000),
    new THREE.Vector2(DIM.podR, 0.0000),
    new THREE.Vector2(DIM.podR, DIM.podH - 0.0055),
    new THREE.Vector2(DIM.podR * 0.94, DIM.podH - 0.0018),
    new THREE.Vector2(DIM.podR * 0.94, DIM.podH),
    new THREE.Vector2(0.0135, DIM.podH),
    new THREE.Vector2(0.0135, DIM.podH - 0.0042),
    new THREE.Vector2(0.0000, DIM.podH - 0.0042)
  ];
  const podGeo = new THREE.LatheGeometry(podProfile, 28);
  podGeo.computeVertexNormals();
  const pod = new THREE.Mesh(podGeo, M.frame);
  pod.name = 'hull-pod-' + index;
  pod.position.y = DIM.armY;
  pod.castShadow = true;
  pod.receiveShadow = true;
  g.add(pod);

  /* --- посадочная опора: усечённый конус до пола --- */
  const legGeo = new THREE.CylinderGeometry(DIM.legTopR, DIM.legBotR, DIM.legH, 18, 1, false);
  const leg = new THREE.Mesh(legGeo, M.frame);
  leg.name = 'hull-leg-' + index;
  leg.position.y = DIM.legH / 2;          /* низ ровно на y = 0 */
  leg.castShadow = true;
  leg.receiveShadow = true;
  g.add(leg);

  /* шея опоры — до нижней плоскости площадки */
  const neckH = DIM.armY - DIM.legH;
  const neckGeo = new THREE.CylinderGeometry(DIM.legTopR * 1.08, DIM.legTopR, neckH, 18, 1, false);
  const neck = new THREE.Mesh(neckGeo, M.frame);
  neck.name = 'hull-neck-' + index;
  neck.position.y = DIM.legH + neckH / 2;
  neck.castShadow = true;
  neck.receiveShadow = true;
  g.add(neck);

  /* медное кольцо на пятке */
  const footGeo = new THREE.TorusGeometry(DIM.footRingR, 0.0012, 8, 24);
  footGeo.rotateX(Math.PI / 2);
  const foot = new THREE.Mesh(footGeo, M.copper);
  foot.name = 'hull-foot-' + index;
  foot.position.y = 0.0012;
  foot.castShadow = true;
  foot.receiveShadow = true;
  g.add(foot);

  return g;
}

/* ------------------------------------------------------------
   Мелкие детали корпуса: швы панелей, вентиляция, бобышки.
   ------------------------------------------------------------ */
function buildDetails(M) {
  const g = new THREE.Group();
  g.name = 'hull-details';

  /* продольные швы панелей на верхней площадке */
  const seamMat = M.shellSoft;
  for (const side of [-1, 1]) {
    const seam = new THREE.Mesh(new THREE.BoxGeometry(0.0016, 0.0008, 0.0880), seamMat);
    seam.position.set(side * 0.0210, BODY_TOP + 0.0002, -0.0060);
    seam.castShadow = false;
    seam.receiveShadow = true;
    g.add(seam);
  }

  /* поперечный шов у носа */
  const noseSeam = new THREE.Mesh(new THREE.BoxGeometry(0.0400, 0.0008, 0.0016), seamMat);
  noseSeam.position.set(0, BODY_TOP + 0.0002, 0.0480);
  noseSeam.castShadow = false;
  noseSeam.receiveShadow = true;
  g.add(noseSeam);

  /* шов в задней части площадки */
  const tailSeam = new THREE.Mesh(new THREE.BoxGeometry(0.0330, 0.0008, 0.0016), seamMat);
  tailSeam.position.set(0, BODY_TOP + 0.0002, -0.0180);
  tailSeam.castShadow = false;
  tailSeam.receiveShadow = true;
  g.add(tailSeam);

  /* вентиляционные прорези: небольшая аккуратная группа, не гребёнка */
  const ventGeo = new THREE.BoxGeometry(0.0110, 0.0008, 0.0016);
  for (let i = 0; i < 3; i++) {
    const vent = new THREE.Mesh(ventGeo, M.dark);
    vent.position.set(0, BODY_TOP + 0.0002, -0.0295 - i * 0.0055);
    vent.castShadow = false;
    vent.receiveShadow = true;
    g.add(vent);
  }

  /* бобышки крепления лучей (как на рендере) */
  const bossProfile = [
    new THREE.Vector2(0.0000, 0.0000),
    new THREE.Vector2(0.0026, 0.0000),
    new THREE.Vector2(0.0026, 0.0016),
    new THREE.Vector2(0.0021, 0.0019),
    new THREE.Vector2(0.0011, 0.0019),
    new THREE.Vector2(0.0011, 0.0008),
    new THREE.Vector2(0.0000, 0.0008)
  ];
  const bossGeo = new THREE.LatheGeometry(bossProfile, 16);
  bossGeo.computeVertexNormals();
  for (const m of MOTORS) {
    const p = motorPos(m);
    const theta = Math.atan2(p.z, p.x);
    const dx = Math.cos(theta), dz = Math.sin(theta);
    const px = -Math.sin(theta), pz = Math.cos(theta);
    for (const s of [-1, 1]) {
      const t = 0.0455;
      const boss = new THREE.Mesh(bossGeo, M.shell);
      boss.position.set(dx * t + px * s * 0.0045, BODY_TOP - 0.0002, dz * t + pz * s * 0.0045);
      boss.castShadow = true;
      boss.receiveShadow = true;
      g.add(boss);
    }
  }

  return g;
}

/* ============================================================
   Сборка корпуса.
   ============================================================ */
export function buildHull(M) {
  const group = new THREE.Group();
  group.name = 'hull';

  group.add(buildBody(M));
  group.add(buildDetails(M));

  const cameraPod = buildCameraPod(M);
  group.add(cameraPod);

  /* янтарный индикатор на левом борту ближе к носу */
  const indicator = flankStrip({
    side: -1,
    y0: DIM.ledY - DIM.ledH / 2,
    y1: DIM.ledY + DIM.ledH / 2,
    z0: DIM.ledZ - DIM.ledW / 2,
    z1: DIM.ledZ + DIM.ledW / 2,
    rows: 10,
    cols: 3,
    offset: 0.0006,
    material: M.led
  });
  indicator.name = 'hull-indicator';
  indicator.castShadow = false;
  group.add(indicator);

  /* швы на плечах корпуса — «ребро» отливки */
  for (const side of [-1, 1]) {
    const seam = flankStrip({
      side,
      y0: BODY_TOP - BEVEL_T * 0.62 - 0.0006,
      y1: BODY_TOP - BEVEL_T * 0.62 + 0.0006,
      z0: -0.0520,
      z1: 0.0400,
      rows: 26,
      cols: 1,
      offset: 0.0004,
      material: M.shellSoft
    });
    seam.name = 'hull-shoulder-seam-' + side;
    group.add(seam);
  }

  MOTORS.forEach((m, i) => group.add(buildArm(M, m, i)));

  return { group, cameraPod, indicator };
}
