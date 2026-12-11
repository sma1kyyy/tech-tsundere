export function createSceneContext(canvas) {
  const options = { alpha: false, antialias: true, stencil: true, powerPreference: 'high-performance' };
  try {
    return canvas.getContext('webgl2', options)
      || canvas.getContext('webgl', options)
      || canvas.getContext('experimental-webgl', options);
  } catch {
    // Browsers can also reject context creation when graphics access is restricted.
    return null;
  }
}
