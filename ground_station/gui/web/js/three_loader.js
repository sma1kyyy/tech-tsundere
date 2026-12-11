// A public tunnel is a poor route for the large Three.js module. Keep the
// bundled copy as the offline source and use the pinned CDN build online.
const localModule = () => import('../vendor/three.module.min.js');
const isLoopback = ['localhost', '127.0.0.1', '::1'].includes(location.hostname);
const remoteModule = () => Promise.race([
  import('https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js'),
  new Promise((_, reject) => setTimeout(() => reject(new Error('CDN timeout')), 2500)),
]);
const THREE = isLoopback
  ? await localModule()
  : await remoteModule().catch(localModule);

export default THREE;
