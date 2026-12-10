import * as THREE from '../vendor/three.module.min.js';
import { createStudio } from './studio.js';
import { createMaterials } from './model/materials.js';
import { buildHull } from './model/hull.js';
import { buildRotors } from './model/rotors.js';
import { DIM } from './model/spec.js';

/* ============================================================
   Сцена «Пионер Мини 2».

   Модель собрана из модулей: корпус (model/hull.js) и
   моторы с винтами и защитным каркасом (model/rotors.js).
   Здесь — только студия, хореография посадки, состояние
   двигателей и камера.

   Визуальная симуляция отделена от реального управления:
   управление моторами идёт через Scene.setPower(on), живой
   адаптер сможет перехватить тот же вызов.
   ============================================================ */

const easeInOutSine = (t) => -(Math.cos(Math.PI * t) - 1) / 2;
const easeOutCubic = (t) => 1 - Math.pow(1 - t, 3);
const clamp = (v, a, b) => (v < a ? a : v > b ? b : v);
const clamp01 = (t) => clamp(t, 0, 1);
const lerp = (a, b, t) => a + (b - a) * t;

/* таймлайн посадки: [время, высота над полом, обороты] */
const LANDING_KEYS = [
  [0.00, 0.92, 0.42],
  [1.30, 0.70, 0.46],
  [2.60, 0.40, 0.58],
  [3.50, 0.17, 0.78],
  [4.05, 0.055, 0.92],
  [4.35, 0.000, 1.00],
  [4.70, 0.000, 0.55],
  [5.60, 0.000, 0.16],
  [6.60, 0.000, 0.00]
];

const TOUCHDOWN = 4.35;

export const Scene = {
  ready: false,
  power: false,
  rpm: 0,
  landed: false,
  landingDone: false,
  onFrame: null,

  init(canvas) {
    this.canvas = canvas;
    this.studio = createStudio(canvas);
    this.renderer = this.studio.renderer;
    this.scene = this.studio.scene;
    this.camera = this.studio.camera;

    this.M = createMaterials();

    const drone = new THREE.Group();
    this.drone = drone;
    this.scene.add(drone);

    const hull = buildHull(this.M);
    const rotors = buildRotors(this.M);
    drone.add(hull.group);
    drone.add(rotors.group);
    this.hull = hull;
    this.rotors = rotors.rotors;

    /* габарит — по нему считаем кадрирование */
    const box = new THREE.Box3().setFromObject(drone);
    const size = new THREE.Vector3();
    const center = new THREE.Vector3();
    box.getSize(size);
    box.getCenter(center);
    this.droneSize = size;
    this.droneCenter = center;

    /* восемь углов габарита: по ним подбирается дистанция камеры */
    this.corners = [];
    for (const sx of [-1, 1]) {
      for (const sy of [-1, 1]) {
        for (const sz of [-1, 1]) {
          this.corners.push(new THREE.Vector3(
            center.x + sx * size.x / 2,
            center.y + sy * size.y / 2,
            center.z + sz * size.z / 2
          ));
        }
      }
    }

    this.camTarget = new THREE.Vector3(center.x, center.y, center.z);

    /* на вытянутых экранах показываем дрон чуть сверху: так он
       занимает больше высоты кадра и не «виснет» в пустоте */
    const portrait = window.innerWidth / window.innerHeight < 0.85;
    const el0 = portrait ? 0.44 : 0.30;
    this.orbit = { az: 0.62, el: el0, azT: 0.62, elT: el0, zoom: 1.0 };

    this.clock = new THREE.Clock();
    this.time = 0;
    this.landingT = 0;
    this.landingStart = performance.now();
    this.landingDone = false;
    this.landed = false;
    this.power = false;
    this.rpm = 0;

    this.resize();
    window.addEventListener('resize', () => this.resize());
    this.bindPointer(canvas);
    this.applyCamera(0);
    this.ready = true;
    return this;
  },

  /* ---------------- кадрирование ---------------- */

  resize() {
    this.studio.resize();
  },

  /* Дистанция камеры: подбирается так, чтобы габарит дрона
     целиком помещался в кадр при ЛЮБОМ разрешении экрана и при
     любом допустимом ракурсе. Считается по восьми углам
     габарита, проецируемым на оси камеры. */
  fitDistance(az, el) {
    const tanV = Math.tan(this.camera.fov * Math.PI / 360);
    const tanH = tanV * Math.max(this.camera.aspect, 0.35);
    const FX = this.camera.aspect < 0.85 ? 0.84 : 0.72;   /* доля полукадра по ширине */
    const FY = 0.60;   /* доля полукадра по высоте */

    const dir = new THREE.Vector3(
      Math.sin(az) * Math.cos(el),
      Math.sin(el),
      Math.cos(az) * Math.cos(el)
    );
    const right = new THREE.Vector3().crossVectors(new THREE.Vector3(0, 1, 0), dir).normalize();
    const up = new THREE.Vector3().crossVectors(dir, right).normalize();

    let need = 0;
    for (let i = 0; i < this.corners.length; i++) {
      const v = this.corners[i].clone().sub(this.camTarget);
      const x = v.dot(right);
      const y = v.dot(up);
      const z = v.dot(dir);
      const d = Math.max(Math.abs(x) / (tanH * FX), Math.abs(y) / (tanV * FY)) + z;
      if (d > need) need = d;
    }
    return need * 1.04;
  },

  applyCamera(dt) {
    const o = this.orbit;
    if (dt > 0) {
      const k = Math.min(1, dt * 4.0);
      o.az += (o.azT - o.az) * k;
      o.el += (o.elT - o.el) * k;
      o.rad += (o.radT - o.rad) * k;
    }
    const intro = this.landingDone ? 1 : clamp01(this.landingT / 5.2);
    const wide = lerp(1.22, 1.0, easeOutCubic(intro));
    const rad = this.fitDistance(o.az, o.el) * o.zoom * wide;
    const el = o.el * lerp(0.74, 1.0, easeOutCubic(intro));
    const cx = Math.sin(o.az) * Math.cos(el) * rad;
    const cz = Math.cos(o.az) * Math.cos(el) * rad;
    const cy = Math.sin(el) * rad;
    this.camera.position.set(cx, cy + this.camTarget.y, cz);
    this.camera.lookAt(this.camTarget);
  },

  /* ---------------- состояние ---------------- */

  setPower(on) {
    this.power = !!on;
  },

  playLanding() {
    this.landingT = 0;
    this.landingStart = performance.now();
    this.landingDone = false;
    this.landed = false;
    this.rpm = 0;
  },

  skipLanding() {
    this.landingStart = performance.now() - 9000;
    this.landingT = 9;
    this.landingDone = true;
    this.landed = true;
    this.rpm = 0;
    this.drone.position.set(0, 0, 0);
    this.drone.rotation.set(0, 0, 0);
  },

  landingPose(t) {
    let i = 0;
    while (i < LANDING_KEYS.length - 2 && t > LANDING_KEYS[i + 1][0]) i += 1;
    const a = LANDING_KEYS[i], b = LANDING_KEYS[i + 1];
    const raw = clamp01((t - a[0]) / Math.max(0.0001, b[0] - a[0]));
    const e = t < 2.6 ? easeInOutSine(raw) : (t < TOUCHDOWN ? easeOutCubic(raw) : raw);
    const y = lerp(a[1], b[1], e);
    const rpm = lerp(a[2], b[2], raw);
    const sway = Math.max(0, 1 - t / 4.4);
    return {
      y: y,
      rpm: rpm,
      dx: Math.sin(t * 1.05) * 0.010 * sway,
      dz: Math.cos(t * 0.83) * 0.008 * sway,
      pitch: Math.sin(t * 0.92) * 0.020 * sway,
      roll: Math.cos(t * 0.77) * 0.016 * sway
    };
  },

  /* ---------------- кадр ---------------- */

  render(dt) {
    this.time += dt;

    if (!this.landingDone) {
      this.landingT = (performance.now() - this.landingStart) / 1000;
      const p = this.landingPose(this.landingT);
      this.drone.position.set(p.dx, p.y, p.dz);
      this.drone.rotation.set(p.pitch, 0, p.roll);
      this.rpm = p.rpm;
      if (this.landingT >= TOUCHDOWN) {
        this.landed = true;
        /* лёгкая осадка после касания */
        const s = this.landingT - TOUCHDOWN;
        this.drone.position.y = -Math.min(0.0022, Math.abs(Math.sin(s * 26)) * 0.0022 * Math.exp(-7 * s));
      }
      if (this.landingT >= 6.6) {
        this.landingDone = true;
        this.landed = true;
        this.rpm = 0;
        this.drone.position.set(0, 0, 0);
        this.drone.rotation.set(0, 0, 0);
      }
    } else {
      const target = this.power ? 1 : 0;
      const tau = this.power ? 0.62 : 1.15;
      this.rpm += (target - this.rpm) * Math.min(1, dt / tau);
      if (Math.abs(target - this.rpm) < 0.001) this.rpm = target;

      this.drone.position.set(0, 0, 0);
      this.drone.rotation.set(0, 0, 0);

      /* едва заметная вибрация корпуса на рабочих оборотах */
      const v = this.rpm * this.rpm * 0.00032;
      this.drone.position.x = Math.sin(this.time * 47.3) * v;
      this.drone.position.y = Math.sin(this.time * 39.1) * v * 0.6;
      this.drone.rotation.z = Math.sin(this.time * 43.7) * v * 0.5;
      this.drone.rotation.x = Math.cos(this.time * 51.2) * v * 0.4;
    }

    /* винты */
    const spin = this.rpm * 7.4;
    const blur = clamp01((this.rpm - 0.16) / 0.55);
    this.rotors.forEach((r) => {
      r.spin.rotation.y += spin * r.dir * dt;
      if (r.blur && r.blur.material) {
        r.blur.material.opacity = blur * 0.26;
        r.blur.material.transparent = true;
      }
      if (r.blades) {
        r.blades.forEach((b) => {
          const mat = b.material;
          if (!mat || mat.opacity === undefined) return;
          if (mat.__baseOpacity === undefined) mat.__baseOpacity = mat.opacity;
          mat.opacity = lerp(mat.__baseOpacity, 0.26, blur);
        });
      }
    });

    /* индикатор на борту */
    if (this.M.led) {
      this.M.led.emissiveIntensity = this.rpm * (1.5 + Math.sin(this.time * 3.4) * 0.3);
    }

    this.applyCamera(dt);
    this.studio.render(dt);
    if (this.onFrame) this.onFrame(dt);
  },

  /* ---------------- управление ракурсом ---------------- */

  bindPointer(canvas) {
    let dragging = false, lx = 0, ly = 0;
    canvas.addEventListener('pointerdown', (e) => {
      dragging = true;
      lx = e.clientX; ly = e.clientY;
      if (canvas.setPointerCapture) {
        try { canvas.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ }
      }
    });
    const move = (e) => {
      if (!dragging) return;
      const dx = e.clientX - lx, dy = e.clientY - ly;
      lx = e.clientX; ly = e.clientY;
      this.orbit.azT = clamp(this.orbit.azT - dx * 0.0042, 0.10, 1.20);
      this.orbit.elT = clamp(this.orbit.elT + dy * 0.0028, 0.05, 0.62);
    };
    const up = () => { dragging = false; };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
    window.addEventListener('pointercancel', up);
    canvas.addEventListener('wheel', (e) => {
      e.preventDefault();
      this.orbit.zoom = clamp(this.orbit.zoom + e.deltaY * 0.0006, 0.72, 1.40);
    }, { passive: false });
  }
};

