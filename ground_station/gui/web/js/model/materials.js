import * as THREE from '../../vendor/three.module.min.js';

/* ============================================================
   Единый набор PBR-материалов. Корпус, лучи и защитный каркас
   должны выглядеть как одна литьевая пластмасса — поэтому
   материалы собраны здесь, а не создаются по месту.
   ============================================================ */

export function createMaterials() {
  const shell = new THREE.MeshPhysicalMaterial({
    color: 0xf6f5f2, roughness: 0.28, metalness: 0.02,
    clearcoat: 0.75, clearcoatRoughness: 0.20,
    sheen: 0.25, sheenColor: new THREE.Color(0xffffff),
    envMapIntensity: 1.05
  });

  const shellSoft = new THREE.MeshPhysicalMaterial({
    color: 0xe9e7e2, roughness: 0.40, metalness: 0.02,
    clearcoat: 0.40, clearcoatRoughness: 0.32, envMapIntensity: 0.95
  });

  const frame = new THREE.MeshPhysicalMaterial({
    color: 0xf1efea, roughness: 0.34, metalness: 0.02,
    clearcoat: 0.45, clearcoatRoughness: 0.26, envMapIntensity: 1.0
  });

  const chrome = new THREE.MeshStandardMaterial({
    color: 0xb6bac0, roughness: 0.22, metalness: 0.95, envMapIntensity: 1.1
  });

  const copper = new THREE.MeshStandardMaterial({
    color: 0xb06a33, roughness: 0.30, metalness: 0.90, envMapIntensity: 1.05
  });

  const prop = new THREE.MeshPhysicalMaterial({
    color: 0xf07a24, roughness: 0.20, metalness: 0.0,
    transparent: true, opacity: 0.88,
    clearcoat: 0.85, clearcoatRoughness: 0.10,
    side: THREE.DoubleSide, depthWrite: false, envMapIntensity: 1.1
  });

  const dark = new THREE.MeshPhysicalMaterial({
    color: 0x1c1d20, roughness: 0.36, metalness: 0.25, clearcoat: 0.55, envMapIntensity: 0.9
  });

  const glass = new THREE.MeshPhysicalMaterial({
    color: 0x0a0b0d, roughness: 0.06, metalness: 0.45, clearcoat: 1.0, envMapIntensity: 1.2
  });

  const led = new THREE.MeshStandardMaterial({
    color: 0xffb020, emissive: 0xffa300, emissiveIntensity: 0.0, roughness: 0.3
  });

  const rubber = new THREE.MeshStandardMaterial({
    color: 0x2b2c2e, roughness: 0.85, metalness: 0.0
  });

  return { shell, shellSoft, frame, chrome, copper, prop, dark, glass, led, rubber };
}

