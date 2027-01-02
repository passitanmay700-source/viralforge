// Golden-hour street with a hanging mirror — the example shot for
// viralforge-3d-shot. One hero object (the mirror), one camera move
// (slow push-in and back), one surprise (a sun glint at second 4).
// No people, no cuts: a pure function of time so the film loops.
import * as THREE from 'three';
import { V, hash, lerp, smooth } from 'vf-engine';

const SECONDS = 8, TURN = Math.PI * 2;
const loopT = (t) => ((t % SECONDS) + SECONDS) % SECONDS;

function bar(a, b, r, material) {
  const dir = V(b.x - a.x, b.y - a.y, b.z - a.z), len = dir.length();
  const m = new THREE.Mesh(new THREE.CylinderGeometry(r, r, len, 6), material);
  m.position.set((a.x + b.x) / 2, (a.y + b.y) / 2, (a.z + b.z) / 2);
  m.quaternion.setFromUnitVectors(V(0, 1, 0), dir.normalize());
  return m;
}

export default async function (stage) {
  stage.sky({
    sunDir: [-0.55, 0.10, -1],
    top: '#5a6fae', horizon: '#f2a65e', glowCol: '#ff9a4d', glow: 0.85,
  });
  stage.fog({ color: '#e0aa72', density: 0.011 });
  stage.sunLight('#ffb36b', 3);
  stage.scene.add(new THREE.HemisphereLight('#8fa3cc', '#4a3a2c', 0.5));

  const rough = (color, o = {}) => stage.roughen(new THREE.MeshStandardMaterial({ color, ...o }), { scale: 6, bump: 0.4 });

  // street ground + cobble slabs + kerbs
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(240, 240), rough('#54483d', { roughness: 0.95 }));
  ground.rotation.x = -Math.PI / 2;
  ground.position.set(0, -0.02, -60);
  ground.receiveShadow = true;
  stage.scene.add(ground);
  const slabMat = rough('#6b5d4f', { roughness: 0.9 });
  for (let r = 0; r < 14; r++)
    for (let c = -2; c <= 2; c++) {
      const slab = new THREE.Mesh(new THREE.BoxGeometry(1.15, 0.09, 1.7), slabMat);
      slab.position.set(c * 1.25 + (r % 2 ? 0.3 : -0.15), 0.045, 3.2 - r * 1.85);
      slab.rotation.y = (hash(r * 5 + c, 3) - 0.5) * 0.08;
      slab.receiveShadow = true;
      stage.scene.add(slab);
    }
  for (const side of [-1, 1]) {
    const kerb = new THREE.Mesh(new THREE.BoxGeometry(0.5, 0.22, 46), slabMat);
    kerb.position.set(side * 3.05, 0.11, -14);
    stage.scene.add(kerb);
  }

  // houses down both sides + lit windows
  const palette = ['#9a6a4e', '#7d6a58', '#8a7a5f', '#6f5a52', '#97a8b8'];
  const winLit = new THREE.MeshStandardMaterial({ color: '#3a2c1c', roughness: 0.4, emissive: '#ff9a3c', emissiveIntensity: 1.6 });
  const winDark = new THREE.MeshStandardMaterial({ color: '#232c3d', roughness: 0.15, metalness: 0.4 });
  const roofMat = rough('#5a3d33', { roughness: 0.9 });
  const addHouse = (x, z, w, h, faceSide) => {
    const mat = rough(palette[Math.floor(hash(x * 3 + z, 5) * palette.length)], { roughness: 0.85 });
    const house = new THREE.Mesh(new THREE.BoxGeometry(w, h, 3.4), mat);
    house.position.set(x, h / 2, z);
    house.castShadow = house.receiveShadow = true;
    stage.scene.add(house);
    const roof = new THREE.Mesh(new THREE.BoxGeometry(w + 0.3, 0.22, 3.7), roofMat);
    roof.position.set(x, h + 0.11, z);
    stage.scene.add(roof);
    const fx = x + faceSide * (w / 2 + 0.03);
    for (let fy = 0; fy < Math.floor(h / 1.6); fy++)
      for (let fz = -1; fz <= 1; fz++) {
        const lit = hash(x * 10 + fy, z + fz) < 0.4;
        const win = new THREE.Mesh(new THREE.BoxGeometry(0.05, 0.62, 0.5), lit ? winLit : winDark);
        win.position.set(fx, 1.0 + fy * 1.6, z + fz * 0.95);
        stage.scene.add(win);
      }
  };
  for (const side of [-1, 1])
    for (let i = 0; i < 7; i++)
      addHouse(side * (3.7 + hash(i, side + 40) * 0.5), -7.5 - i * 4.6 - hash(i, side * 3 + 10) * 1.5,
        2.6 + hash(i, side + 20) * 0.9, 3.2 + hash(i, side + 30) * 3.0, -side);
  // backdrop closing the street
  for (let i = 0; i < 3; i++) {
    const bx = (i - 1) * 4.4, bh = 4.2 + hash(i, 77) * 1.6;
    const mat = rough(['#7a5c48', '#66707e', '#86604a'][i], { roughness: 0.85 });
    const house = new THREE.Mesh(new THREE.BoxGeometry(3.6, bh, 1.2), mat);
    house.position.set(bx, bh / 2, -29);
    stage.scene.add(house);
    const roof = new THREE.Mesh(new THREE.BoxGeometry(3.9, 0.22, 1.5), roofMat);
    roof.position.set(bx, bh + 0.11, -29);
    stage.scene.add(roof);
    for (let fy = 0; fy < 2; fy++)
      for (let fx = -1; fx <= 1; fx++) {
        const lit = hash(i * 7 + fy, fx + 90) < 0.5;
        const win = new THREE.Mesh(new THREE.BoxGeometry(0.62, 0.8, 0.05), lit ? winLit : winDark);
        win.position.set(bx + fx * 1.05, 1.3 + fy * 1.8, -28.35);
        stage.scene.add(win);
      }
  }

  // beam + hanging mirror hero
  const beamMat = rough('#5d4430', { roughness: 0.9 });
  const beam = new THREE.Mesh(new THREE.CylinderGeometry(0.09, 0.09, 7.4, 10), beamMat);
  beam.rotation.z = Math.PI / 2;
  beam.position.set(0, 4.75, -2.2);
  stage.scene.add(beam);

  const hanger = new THREE.Group();
  hanger.position.set(0, 4.75, -2.2);
  stage.scene.add(hanger);
  const chainMat = new THREE.MeshStandardMaterial({ color: '#3a332c', roughness: 0.5, metalness: 0.8 });
  hanger.add(bar(V(-0.9, 0, 0), V(-0.38, -1.55, 0), 0.018, chainMat));
  hanger.add(bar(V(0.9, 0, 0), V(0.38, -1.55, 0), 0.018, chainMat));

  const mirrorSpin = new THREE.Group();
  mirrorSpin.position.set(0, -2.55, 0);
  hanger.add(mirrorSpin);
  const goldMat = rough('#b8862f', { roughness: 0.35, metalness: 0.85 });
  const frameBox = new THREE.Mesh(new THREE.BoxGeometry(1.38, 2.0, 0.08), goldMat);
  frameBox.castShadow = true;
  mirrorSpin.add(frameBox);
  const glass = new THREE.Mesh(
    new THREE.PlaneGeometry(1.12, 1.76),
    new THREE.MeshStandardMaterial({ color: '#aebfd8', roughness: 0.32, metalness: 0.65 }),
  );
  glass.position.z = 0.045;
  mirrorSpin.add(glass);
  const glint = new THREE.Mesh(
    new THREE.PlaneGeometry(0.15, 1.85),
    new THREE.MeshBasicMaterial({ color: '#fff3cf', transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false }),
  );
  glint.position.set(-0.3, 0, 0.06);
  glint.rotation.z = 0.45;
  mirrorSpin.add(glint);
  const knob = new THREE.Mesh(new THREE.SphereGeometry(0.07, 16, 12), goldMat);
  knob.position.set(0, -0.86, 0);
  mirrorSpin.add(knob);

  // golden dust motes
  const N = 320, pos = new Float32Array(N * 3);
  for (let i = 0; i < N; i++) {
    pos[i * 3] = lerp(-3.2, 3.2, hash(i, 1));
    pos[i * 3 + 1] = 0.3 + hash(i, 2) * 3.8;
    pos[i * 3 + 2] = 1.5 - hash(i, 3) * 9;
  }
  const dustGeo = new THREE.BufferGeometry();
  dustGeo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  const dust = new THREE.Points(dustGeo, new THREE.PointsMaterial({
    color: '#ffd9a0', size: 0.045, transparent: true, opacity: 0.55, depthWrite: false,
  }));
  stage.scene.add(dust);

  const eyeA = V(1.7, 1.6, 3.9), eyeB = V(0.45, 1.42, 2.35);
  return {
    seconds: SECONDS,
    exposure: 1.5,
    frame(t) {
      const tt = loopT(t);
      hanger.rotation.z = 0.055 * Math.sin((tt / SECONDS) * TURN * 2);
      hanger.rotation.x = 0.03 * Math.sin((tt / SECONDS) * TURN + 1.3);
      const bump = Math.exp(-Math.pow((tt - 4) / 0.85, 2));
      mirrorSpin.rotation.y = 0.38 * bump + 0.05 * Math.sin((tt / SECONDS) * TURN * 2 + 0.6);
      glint.material.opacity = 0.06 + 0.5 * bump;
      glint.position.x = lerp(-0.32, 0.30, smooth(3.2, 4.8, tt));
      dust.position.set(
        0.16 * Math.sin((tt / SECONDS) * TURN),
        0.09 * Math.sin((tt / SECONDS) * TURN * 2 + 1.0),
        0.10 * Math.sin((tt / SECONDS) * TURN + 2.0),
      );
    },
    camera(t) {
      const tt = loopT(t);
      const u = 0.5 - 0.5 * Math.cos((tt / SECONDS) * TURN);
      return {
        eye: V(lerp(eyeA.x, eyeB.x, u), lerp(eyeA.y, eyeB.y, u), lerp(eyeA.z, eyeB.z, u)),
        look: V(0, lerp(1.9, 2.05, u), -2.2),
        fov: 42,
      };
    },
  };
}
