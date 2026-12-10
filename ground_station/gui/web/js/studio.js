import * as THREE from '../vendor/three.module.min.js';

/* ============================================================
   Студия: рендерер, свет, циклорама, камера.
   Вынесено отдельно от сцены, чтобы и рабочая страница,
   и проверочные страницы модели считались в одном и том же
   свете — судить о форме и материалах можно только в нём.
   ============================================================ */

function studioEnvTexture(renderer) {
  const w = 512, h = 256;
  const c = document.createElement('canvas');
  c.width = w; c.height = h;
  const ctx = c.getContext('2d');
  const g = ctx.createLinearGradient(0, 0, 0, h);
  g.addColorStop(0.00, '#ffffff');
  g.addColorStop(0.34, '#e9e6df');
  g.addColorStop(0.52, '#b9b4a9');
  g.addColorStop(0.70, '#8d887e');
  g.addColorStop(1.00, '#4d4a44');
  ctx.fillStyle = g; ctx.fillRect(0, 0, w, h);

  const soft = ctx.createRadialGradient(w * 0.32, h * 0.18, 0, w * 0.32, h * 0.18, w * 0.30);
  soft.addColorStop(0, 'rgba(255,255,255,1)');
  soft.addColorStop(1, 'rgba(255,255,255,0)');
  ctx.fillStyle = soft; ctx.fillRect(0, 0, w, h);

  const fill = ctx.createRadialGradient(w * 0.78, h * 0.34, 0, w * 0.78, h * 0.34, w * 0.22);
  fill.addColorStop(0, 'rgba(255,250,240,0.85)');
  fill.addColorStop(1, 'rgba(255,250,240,0)');
  ctx.fillStyle = fill; ctx.fillRect(0, 0, w, h);

  const tex = new THREE.CanvasTexture(c);
  tex.mapping = THREE.EquirectangularReflectionMapping;
  tex.colorSpace = THREE.SRGBColorSpace;
  const pmrem = new THREE.PMREMGenerator(renderer);
  const env = pmrem.fromEquirectangular(tex).texture;
  pmrem.dispose();
  tex.dispose();
  return env;
}

export function createStudio(canvas) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: 'high-performance' });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.06;
  renderer.outputColorSpace = THREE.SRGBColorSpace;

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0xeceae4);
  scene.fog = new THREE.Fog(0xeceae4, 14, 42);
  scene.environment = studioEnvTexture(renderer);

  const camera = new THREE.PerspectiveCamera(30, 1, 0.05, 120);
  camera.position.set(0.78, 0.42, 1.05);

  /* --- циклорама: одна горизонтальная поверхность + изгиб --- */
  const geo = new THREE.PlaneGeometry(48, 44, 1, 96);
  const pos = geo.attributes.position;
  const R = 9;
  const FLAT = -7;
  for (let i = 0; i < pos.count; i++) {
    const z = pos.getZ(i);
    if (z < FLAT) {
      const d = FLAT - z;
      const a = Math.min(d / R, Math.PI / 2);
      pos.setY(i, R * (1 - Math.cos(a)));
      pos.setZ(i, FLAT - R * Math.sin(a));
    }
  }
  geo.computeVertexNormals();
  geo.rotateX(-Math.PI / 2);
  const cyc = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({
    color: 0xdcd8d0, roughness: 0.78, metalness: 0.0
  }));
  cyc.receiveShadow = true;
  scene.add(cyc);

  /* --- свет: key / fill / rim + полусфера --- */
  const key = new THREE.DirectionalLight(0xfff6ea, 2.5);
  key.position.set(1.9, 3.1, 2.3);
  key.castShadow = true;
  key.shadow.mapSize.set(2048, 2048);
  key.shadow.camera.near = 0.5;
  key.shadow.camera.far = 12;
  key.shadow.camera.left = -1.6;
  key.shadow.camera.right = 1.6;
  key.shadow.camera.top = 1.6;
  key.shadow.camera.bottom = -1.6;
  key.shadow.bias = -0.0004;
  key.shadow.normalBias = 0.012;
  key.shadow.radius = 3.5;
  scene.add(key);

  const fill = new THREE.DirectionalLight(0xe6efff, 0.55);
  fill.position.set(-2.6, 1.5, 1.4);
  scene.add(fill);

  const rim = new THREE.DirectionalLight(0xffffff, 0.75);
  rim.position.set(-1.2, 1.9, -2.8);
  scene.add(rim);

  const hemi = new THREE.HemisphereLight(0xf3f1ec, 0xa8a296, 0.35);
  scene.add(hemi);

  function resize() {
    const w = window.innerWidth, h = window.innerHeight;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  }

  /* --- адаптивное качество: на слабых машинах снижаем нагрузку --- */
  const maxDpr = Math.min(window.devicePixelRatio || 1, 2);
  let qLevel = 1, qAcc = 0, qFrames = 0, shadowSize = 2048;

  function setShadowSize(size) {
    if (size === shadowSize) return;
    shadowSize = size;
    key.shadow.mapSize.set(size, size);
    if (key.shadow.map) {
      key.shadow.map.dispose();
      key.shadow.map = null;
    }
  }

  function adapt(dt) {
    if (!dt || dt <= 0 || dt > 0.5) return;
    qAcc += dt;
    qFrames += 1;
    if (qAcc < 2.0) return;
    const avg = qAcc / qFrames;
    qAcc = 0;
    qFrames = 0;
    if (avg > 0.030 && qLevel > 0.6) qLevel -= 0.2;
    else if (avg < 0.017 && qLevel < 1) qLevel += 0.2;
    qLevel = Math.max(0.6, Math.min(1, qLevel));
    const dpr = maxDpr * qLevel;
    if (Math.abs(dpr - renderer.getPixelRatio()) > 0.05) renderer.setPixelRatio(dpr);
    setShadowSize(qLevel <= 0.6 ? 1024 : (qLevel < 1 ? 1536 : 2048));
  }

  function render(dt) {
    adapt(dt);
    renderer.render(scene, camera);
  }

  return { renderer, scene, camera, lights: { key, fill, rim, hemi }, resize, render };
}

