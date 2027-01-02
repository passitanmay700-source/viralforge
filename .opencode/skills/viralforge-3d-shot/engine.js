// ViralForge 3D Shot engine — an original, compact three.js stage for
// code-drawn cinematic shots. No external models or textures: sky, fog,
// procedural surface wear and film colour are all generated here.
//
// Shot contract (see SKILL.md):
//   export default async (stage) => ({
//     seconds: 8,
//     frame(t) { ...pose the world for time t... },
//     camera(t) { return { eye, look, fov }; },
//     exposure: 1.1,
//   });
import * as THREE from 'three';

export { THREE };
export const V = (x, y, z) => new THREE.Vector3(x, y, z);
export const lerp = (a, b, t) => a + (b - a) * t;
export const clamp01 = (x) => Math.min(1, Math.max(0, x));
export const smooth = (a, b, x) => {
  const t = clamp01((x - a) / (b - a));
  return t * t * (3 - 2 * t);
};
// deterministic 0..1 hash (same every run, no Math.random anywhere)
export function hash(n, salt = 0) {
  let x = Math.sin(n * 127.1 + salt * 311.7) * 43758.5453;
  return x - Math.floor(x);
}

function mulberry(seed) {
  let a = seed >>> 0;
  return () => {
    a |= 0; a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// soft value-noise canvas texture, used as bump + roughness variation
function noiseTexture(scale = 6, seed = 7) {
  const S = 256,
    cv = document.createElement('canvas');
  cv.width = cv.height = S;
  const ctx = cv.getContext('2d'),
    img = ctx.createImageData(S, S),
    rnd = mulberry(seed);
  // coarse random grid, bilinear-smoothed by the canvas itself at low res
  const G = 32,
    grid = Array.from({ length: (G + 1) * (G + 1) }, () => rnd());
  const at = (x, y) => grid[(y % G) * (G + 1) + (x % G)];
  for (let y = 0; y < S; y++) {
    for (let x = 0; x < S; x++) {
      const gx = (x / S) * G, gy = (y / S) * G,
        x0 = Math.floor(gx), y0 = Math.floor(gy),
        fx = gx - x0, fy = gy - y0;
      const v =
        lerp(lerp(at(x0, y0), at(x0 + 1, y0), fx), lerp(at(x0, y0 + 1), at(x0 + 1, y0 + 1), fx), fy) * 0.75 +
        rnd() * 0.25;
      const i = (y * S + x) * 4,
        g = Math.round(v * 255);
      img.data[i] = img.data[i + 1] = img.data[i + 2] = g;
      img.data[i + 3] = 255;
    }
  }
  ctx.putImageData(img, 0, 0);
  const tex = new THREE.CanvasTexture(cv);
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(scale, scale);
  return tex;
}

const SKY_VERT = /* glsl */ `
  varying vec3 vDir;
  void main() {
    vDir = normalize(position);
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    gl_Position = projectionMatrix * mv;
    gl_Position.z = gl_Position.w * 0.99999;
  }`;
const SKY_FRAG = /* glsl */ `
  varying vec3 vDir;
  uniform vec3 uSunDir, uTop, uHorizon, uGlowCol;
  uniform float uGlow;
  void main() {
    vec3 d = normalize(vDir);
    float h = clamp(d.y, -0.08, 1.0);
    vec3 col = mix(uHorizon, uTop, pow(max(h, 0.0), 0.55));
    float s = max(dot(d, normalize(uSunDir)), 0.0);
    col += uGlowCol * (pow(s, 6.0) * uGlow * 0.55 + pow(s, 90.0) * uGlow * 1.4);
    col += vec3(1.0, 0.82, 0.55) * smoothstep(0.9993, 0.9997, s) * 2.2; // sun disc
    gl_FragColor = vec4(col, 1.0);
  }`;

export function openStage(canvas, W, H) {
  const renderer = new THREE.WebGLRenderer({
    canvas, antialias: true, preserveDrawingBuffer: true, powerPreference: 'high-performance',
  });
  renderer.setSize(W, H, false);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.1;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(42, W / H, 0.1, 900);
  const sunDir = V(-0.5, 0.25, -1).normalize();
  const accum = document.createElement('canvas');
  accum.width = W; accum.height = H;
  const actx = accum.getContext('2d');
  actx.fillStyle = '#000'; actx.fillRect(0, 0, W, H);

  const stage = {
    renderer, scene, camera, capture: accum,
    shared: { uSunDir: sunDir },
    // gradient sky dome + sun disc. sunDir points TOWARD the sun.
    sky({ sunDir: sd, top = '#46619e', horizon = '#f2a65e', glowCol = '#ff9a4d', glow = 0.8, sun = '#ffd9a3' } = {}) {
      if (sd) sunDir.set(sd[0] ?? sd.x, sd[1] ?? sd.y, sd[2] ?? sd.z).normalize();
      const mat = new THREE.ShaderMaterial({
        vertexShader: SKY_VERT, fragmentShader: SKY_FRAG, side: THREE.BackSide, depthWrite: false, fog: false,
        uniforms: {
          uSunDir: { value: sunDir },
          uTop: { value: new THREE.Color(top) },
          uHorizon: { value: new THREE.Color(horizon) },
          uGlowCol: { value: new THREE.Color(glowCol) },
          uGlow: { value: glow },
          uSunCol: { value: new THREE.Color(sun) },
        },
      });
      const dome = new THREE.Mesh(new THREE.SphereGeometry(420, 32, 16), mat);
      dome.renderOrder = -10;
      scene.add(dome);
      // Image-based light from the sky itself: fronts facing the camera pick
      // up the sky colour instead of falling to black against a low sun.
      try {
        const pmrem = new THREE.PMREMGenerator(renderer);
        const envScene = new THREE.Scene();
        envScene.add(new THREE.Mesh(new THREE.SphereGeometry(50, 32, 16), mat));
        scene.environment = pmrem.fromScene(envScene, 0.04).texture;
        scene.environmentIntensity = 0.85;
        pmrem.dispose();
      } catch (e) { /* software GL without PMREM support: hemisphere below still works */ }
      const hemi = new THREE.HemisphereLight(new THREE.Color(top), new THREE.Color('#4a3a2c'), 0.75);
      scene.add(hemi);
      return dome;
    },
    // exponential haze so far things melt into the horizon colour
    fog({ color = '#e8b07c', density = 0.012 } = {}) {
      scene.fog = new THREE.FogExp2(new THREE.Color(color), density);
      return scene.fog;
    },
    // give a plain material worn, uneven surfaces (bump + roughness variation)
    roughen(mat, { scale = 6, bump = 0.5 } = {}) {
      const tex = noiseTexture(scale, 11);
      mat.bumpMap = tex;
      mat.bumpScale = bump;
      mat.roughnessMap = tex;
      mat.needsUpdate = true;
      return mat;
    },
    // warm key light placed at the kept sun direction
    sunLight(color = '#ffb36b', intensity = 3) {
      const l = new THREE.DirectionalLight(color, intensity);
      l.position.copy(sunDir).multiplyScalar(60);
      l.castShadow = true;
      l.shadow.mapSize.set(2048, 2048);
      l.shadow.camera.left = -18; l.shadow.camera.right = 18;
      l.shadow.camera.top = 18; l.shadow.camera.bottom = -18;
      l.shadow.camera.far = 160;
      l.shadow.bias = -0.0004;
      scene.add(l);
      scene.add(l.target);
      return l;
    },
    // draw one time instant with n sub-steps averaged (motion blur)
    draw(shot, t, n = 1) {
      const fps = 30;
      actx.globalAlpha = 1; actx.fillStyle = '#000'; actx.fillRect(0, 0, W, H);
      actx.globalAlpha = 1 / n;
      for (let k = 0; k < n; k++) {
        const tt = t + (k / Math.max(1, n) - 0.5) / fps;
        if (shot.frame) shot.frame(tt);
        const cam = shot.camera ? shot.camera(tt) : null;
        if (cam) {
          if (cam.eye) camera.position.copy(cam.eye);
          if (cam.look) camera.lookAt(cam.look);
          if (cam.fov) { camera.fov = cam.fov; camera.updateProjectionMatrix(); }
        }
        if (shot.exposure !== undefined) renderer.toneMappingExposure = shot.exposure;
        renderer.render(scene, camera);
        actx.drawImage(canvas, 0, 0);
      }
      // averaged frame stays on `accum`; the capture page reads stage.capture
    },
  };
  return stage;
}
