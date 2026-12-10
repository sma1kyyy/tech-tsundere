import * as THREE from '../../vendor/three.module.min.js';
import { DIM, MOTORS, motorPos } from './spec.js';

/* ============================================================
   «Геоскан Пионер Мини 2» — моторы, винты и защитный каркас.

   Узлы модуля:
     • хромированный колпак двигателя (M.chrome), тёмная крышка
       (M.dark) сверху, медная гайка (M.copper) снизу;
     • объёмный янтарный винт (M.prop): две лопасти с профилем
       крыла, скруткой 25°→18° и swept-кончиком, оранжевая ступица;
     • единый защитный каркас (M.frame) — замкнутый периметральный
       контур из белых трубок: вокруг каждого винта трубка идёт по
       дуге радиуса DIM.guardR и смыкается с дугой соседнего мотора.

   Ось +Z — нос дрона, Y = 0 — пол.
   ============================================================ */

const DEG = Math.PI / 180;

/* ---------------- утилиты ---------------- */

function part(geo, material, name) {
  const m = new THREE.Mesh(geo, material);
  m.castShadow = true;
  m.receiveShadow = true;
  if (name) m.name = name;
  return m;
}

/** Трубка-«спица» между двумя точками. */
function strut(a, b, radius, material, radial = 8) {
  const dir = new THREE.Vector3().subVectors(b, a);
  const len = dir.length();
  const m = part(new THREE.CylinderGeometry(radius, radius, len, radial, 1), material);
  m.position.copy(a).addScaledVector(dir, 0.5);
  m.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.normalize());
  return m;
}

/* ---------------- защитный каркас ---------------- */

/**
 * Замкнутый периметр каркаса. Для каждого мотора — дуга радиуса
 * DIM.guardR (180° вокруг мотора, наружу от центра дрона), дуги
 * соединяются перемычками, которые прогибаются к центру. Контур
 * симметричен относительно осей X и Z.
 */
function buildGuardCurve() {
  const R = DIM.guardR;
  const ARC = 44;
  const BRIDGE = 10;
  const WAIST = 0.013;
  const pts = [];

  const arcPoint = (m, t) => {
    const c = motorPos(m);
    const bis = Math.atan2(m.z, m.x);
    const a = bis - Math.PI / 2 + t * Math.PI;
    return new THREE.Vector3(c.x + R * Math.cos(a), DIM.guardY, c.z + R * Math.sin(a));
  };

  for (let i = 0; i < MOTORS.length; i++) {
    const m = MOTORS[i];
    for (let k = 0; k <= ARC; k++) pts.push(arcPoint(m, k / ARC));

    /* перемычка к следующему мотору с лёгким прогибом внутрь */
    const a = pts[pts.length - 1];
    const b = arcPoint(MOTORS[(i + 1) % MOTORS.length], 0);
    const mid = new THREE.Vector3().addVectors(a, b).multiplyScalar(0.5);
    const inward = new THREE.Vector3(-mid.x, 0, -mid.z).normalize();
    for (let k = 1; k < BRIDGE; k++) {
      const t = k / BRIDGE;
      const p = new THREE.Vector3().lerpVectors(a, b, t);
      p.addScaledVector(inward, WAIST * 4 * t * (1 - t));
      pts.push(p);
    }
  }
  return new THREE.CatmullRomCurve3(pts, true, 'centripetal', 0.5);
}

function buildGuard(M) {
  const guard = new THREE.Group();
  guard.name = 'guard';

  const curve = buildGuardCurve();
  const tube = part(
    new THREE.TubeGeometry(curve, 520, DIM.guardTube, 10, true),
    M.frame,
    'guardRing'
  );
  guard.add(tube);

  /* Стойки от каркаса к силовым балкам: трубка встаёт на расстоянии
     DIM.guardR от оси мотора — то есть вне круга вращения винта. */
  for (const m of MOTORS) {
    const c = motorPos(m);
    const bis = Math.atan2(m.z, m.x);
    const px = c.x - DIM.guardR * Math.cos(bis);
    const pz = c.z - DIM.guardR * Math.sin(bis);
    const post = strut(
      new THREE.Vector3(px, 0.060, pz),
      new THREE.Vector3(px, DIM.guardY, pz),
      DIM.guardTube * 0.62, M.frame, 8
    );
    post.name = 'guardPost';
    guard.add(post);
  }
  return guard;
}

/* ---------------- лопасть винта ---------------- */

/** Нормализованный профиль толщины (закрытая задняя кромка NACA). */
function thicknessProfile(u) {
  return 10 * (0.2969 * Math.sqrt(u) - 0.1260 * u - 0.3516 * u * u
    + 0.2843 * u * u * u - 0.1015 * u * u * u * u);
}

/**
 * Объёмная лопасть: профиль крыла строится по станциям вдоль
 * размаха, хорда и толщина плавно уменьшаются к кончику, профиль
 * закручивается и смещается назад (swept), передняя кромка
 * выгибается вперёд — получается широкий серповидный винт.
 *
 * flip = -1 зеркалит лопасть по плоскости винта — так получается
 * второй тип винта (обратное вращение).
 */
function buildBladeGeometry(flip) {
  const rRoot = DIM.hubR * 0.72;
  const rTip = DIM.propR;
  const NS = 26;   // станций по размаху
  const NP = 22;   // точек в профиле
  const twistRoot = 30 * DEG;   // установка у корня
  const twistTip = 6 * DEG;     // установка у кончика
  const sweepMax = 0.0100;     // смещение кончика назад по плану
  const bulgeMax = 0.30 * DIM.propChord;
  const TIP_ROUND = 0.90;       // с этой станции кончик скругляется

  const sstep = (e0, e1, x) => {
    const t = Math.min(1, Math.max(0, (x - e0) / (e1 - e0)));
    return t * t * (3 - 2 * t);
  };

  /* Хорда: у корня DIM.propChord, к кончику ~45 % корневой,
     сам кончик скруглён по дуге. */
  const chordAt = (s) => {
    let c = DIM.propChord
      * (1 + 0.10 * Math.sin(Math.PI * Math.pow(s, 0.7)))
      * (1 - 0.55 * Math.pow(s, 2.2));
    if (s > TIP_ROUND) {
      const k = (s - TIP_ROUND) / (1 - TIP_ROUND);
      c *= Math.sqrt(Math.max(0.10, 1 - 0.90 * k * k));
    }
    return c;
  };

  /* Настоящая скрутка: угол установки плавно падает от корня
     к кончику — лопасть закручивается, а не просто наклонена. */
  const twistAt = (s) => twistTip + (twistRoot - twistTip) * (1 - sstep(0, 1, s));

  /* Косинусное распределение точек: больше их у передней кромки. */
  const us = [];
  for (let k = 0; k < NP; k++) us.push(0.5 * (1 - Math.cos(Math.PI * k / (NP - 1))));

  const section = (s) => {
    const r = rRoot + (rTip - rRoot) * s;
    const chord = chordAt(s);
    const thick = DIM.propThick * (1 - 0.30 * s * s);
    const camber = 0.13 * chord;
    /* положение хорды: корень центрирован в ступице, дальше
       лопасть уходит назад (swept), а передняя кромка
       прогибается вперёд — получается серповидный винт */
    const sweep = sweepMax * Math.pow(s, 1.5);
    const bulge = bulgeMax * Math.sin(Math.PI * Math.pow(s, 0.85));
    const zc = -0.5 * DIM.propChord + sweep - bulge;

    const pts = [];
    for (let k = 0; k < NP; k++) {
      const u = us[k];
      const yc = camber * 4 * u * (1 - u);
      pts.push([zc + u * chord, yc + 0.5 * thick * thicknessProfile(u)]);
    }
    for (let k = NP - 2; k >= 1; k--) {
      const u = us[k];
      const yc = camber * 4 * u * (1 - u);
      pts.push([zc + u * chord, yc - 0.5 * thick * thicknessProfile(u)]);
    }
    return { r, pts };
  };

  const sections = [];
  for (let s = 0; s <= NS; s++) sections.push(section(s / NS));

  const ring = sections[0].pts.length;
  const pos = [];
  const idx = [];

  for (let s = 0; s <= NS; s++) {
    const sec = sections[s];
    const twist = twistAt(s / NS);
    const ct = Math.cos(twist);
    const st = Math.sin(twist);
    for (const p of sec.pts) {
      const z1 = flip * p[0];
      pos.push(sec.r, p[1] * ct - z1 * st, p[1] * st + z1 * ct);
    }
  }

  const rev = flip < 0;
  const tri = (a, b, c) => {
    if (rev) idx.push(a, c, b);
    else idx.push(a, b, c);
  };

  for (let s = 0; s < NS; s++) {
    for (let k = 0; k < ring; k++) {
      const k1 = (k + 1) % ring;
      const a = s * ring + k;
      const b = s * ring + k1;
      const c = (s + 1) * ring + k1;
      const d = (s + 1) * ring + k;
      tri(a, b, c);
      tri(a, c, d);
    }
  }

  /* Торцы: корневой (в ступице) и концевой. */
  const cap = (sIdx, flipCap) => {
    const base = sIdx * ring;
    let cy = 0, cz = 0;
    for (let k = 0; k < ring; k++) {
      cy += pos[(base + k) * 3 + 1];
      cz += pos[(base + k) * 3 + 2];
    }
    const center = pos.length / 3;
    pos.push(sections[sIdx].r, cy / ring, cz / ring);
    for (let k = 0; k < ring; k++) {
      const k1 = (k + 1) % ring;
      if (flipCap) tri(center, base + k1, base + k);
      else tri(center, base + k, base + k1);
    }
  };
  cap(0, true);
  cap(NS, false);

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  geo.setIndex(idx);
  geo.computeVertexNormals();
  geo.computeBoundingSphere();
  return geo;
}

/* ---------------- ступица ---------------- */

function buildHub(M) {
  const profile = [
    [0.0000, -0.0022], [0.0028, -0.0020], [0.0038, -0.0014],
    [0.0042, 0.0000], [0.0040, 0.0018], [0.0034, 0.0034],
    [0.0026, 0.0048], [0.0016, 0.0062], [0.0007, 0.0074],
    [0.0000, 0.0080]
  ].map((p) => new THREE.Vector2(p[0], p[1]));

  const mat = M.prop.clone();
  mat.transparent = false;
  mat.opacity = 1;
  mat.depthWrite = true;
  mat.side = THREE.FrontSide;

  return part(new THREE.LatheGeometry(profile, 24), mat, 'hub');
}

/* ---------------- колпак двигателя ---------------- */

function buildMotor(M, index) {
  const motor = new THREE.Group();
  motor.name = 'motor' + index;

  const bell = part(
    new THREE.CylinderGeometry(DIM.bellR, DIM.bellR * 0.96, DIM.bellH, 28, 1),
    M.chrome, 'bell'
  );
  motor.add(bell);

  /* тёмное кольцо по нижней кромке колпака */
  const skirt = part(
    new THREE.CylinderGeometry(DIM.bellR * 0.995, DIM.bellR * 0.975, 0.0018, 28),
    M.dark, 'bellSkirt'
  );
  skirt.position.y = -DIM.bellH / 2 + 0.0009;
  motor.add(skirt);

  /* тёмная крышка сверху */
  const cap = part(
    new THREE.CylinderGeometry(DIM.bellR * 0.80, DIM.bellR * 0.86, 0.0026, 28),
    M.dark, 'bellCap'
  );
  cap.position.y = DIM.bellH / 2 - 0.0011;
  motor.add(cap);

  const hubDisc = part(
    new THREE.CylinderGeometry(DIM.bellR * 0.30, DIM.bellR * 0.30, 0.0028, 20),
    M.dark, 'bellHub'
  );
  hubDisc.position.y = DIM.bellH / 2 + 0.0003;
  motor.add(hubDisc);

  /* вентиляционные окна в крышке */
  for (let i = 0; i < 4; i++) {
    const a = (i / 4) * Math.PI * 2 + Math.PI / 4;
    const slot = part(new THREE.BoxGeometry(0.0020, 0.0020, 0.0056), M.dark, 'vent');
    slot.position.set(
      Math.cos(a) * DIM.bellR * 0.58,
      DIM.bellH / 2 - 0.0002,
      Math.sin(a) * DIM.bellR * 0.58
    );
    slot.rotation.y = -a;
    motor.add(slot);
  }

  /* медная гайка снизу */
  const nutProfile = [
    [0.0000, -0.0018], [0.0062, -0.0018], [0.0074, -0.0009],
    [0.0074, 0.0009], [0.0062, 0.0018], [0.0000, 0.0018]
  ].map((p) => new THREE.Vector2(p[0], p[1]));
  const nut = part(new THREE.LatheGeometry(nutProfile, 6), M.copper, 'nut');
  nut.position.y = -DIM.bellH / 2 - 0.0016;
  motor.add(nut);

  return motor;
}

/* ---------------- сборка ---------------- */

export function buildRotors(M) {
  const group = new THREE.Group();
  group.name = 'rotors';

  group.add(buildGuard(M));

  const rotors = [];

  for (let i = 0; i < MOTORS.length; i++) {
    const m = MOTORS[i];
    const p = motorPos(m);

    const pod = new THREE.Group();
    pod.name = 'motorPod' + i;
    pod.position.set(p.x, 0, p.z);
    group.add(pod);

    /* колпак двигателя */
    const motor = buildMotor(M, i);
    motor.position.y = DIM.bellY;
    pod.add(motor);

    /* винт целиком: вращается вокруг Y */
    const spin = new THREE.Group();
    spin.name = 'spin' + i;
    spin.position.y = DIM.propY;
    pod.add(spin);

    spin.add(buildHub(M));

    const bladeGeo = buildBladeGeometry(m.dir >= 0 ? 1 : -1);
    const blades = [];
    for (let b = 0; b < 2; b++) {
      const bladeMat = M.prop.clone();
      bladeMat.transparent = false;
      bladeMat.opacity = 1;
      bladeMat.depthWrite = true;
      const blade = part(bladeGeo, bladeMat, 'blade' + i + '_' + b);
      if (b === 1) blade.rotation.y = Math.PI;
      spin.add(blade);
      blades.push(blade);
    }

    /* диск размытия в плоскости винта */
    const blurMat = M.prop.clone();
    blurMat.transparent = true;
    blurMat.opacity = 0;
    blurMat.depthWrite = false;
    blurMat.side = THREE.DoubleSide;
    const blur = part(
      new THREE.RingGeometry(DIM.hubR * 1.15, DIM.propR * 0.995, 56, 1),
      blurMat, 'blur' + i
    );
    blur.rotation.x = -Math.PI / 2;
    blur.position.y = DIM.propY;
    blur.castShadow = false;
    blur.receiveShadow = false;
    pod.add(blur);

    rotors.push({ spin, blades, blur, dir: m.dir, motor });
  }

  return { group, rotors };
}
