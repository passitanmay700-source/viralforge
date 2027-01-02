---
name: viralforge-3d-shot
description: Use when someone wants a short cinematic 3D shot (6-10 s, seamless loop) made only with code (three.js): sky, fog haze, worn procedural surfaces, slow camera moves, motion-blurred frames. One shot.js file in, stills and MP4 out. No people or faces, no sound, no text in frame.
---

# viralforge-3d-shot

One sentence in, one cinematic 3D shot out: 1920x1080, 30 fps, loops seamlessly.
You write one file, `shot.js`. The small original engine in this folder gives
it a gradient sky with sun, exponential haze, worn procedural surfaces
(`stage.roughen`), a shadow-casting sun light, and motion blur by sub-frame
averaging.

## 1. First five lines, on paper, no code

Write these down and show them before building:

1. **Place:** where we are, and what the weather/light does there.
2. **The one thing:** one hero object. Small before something big works best.
3. **Light:** one source, low and behind or beside the hero. Its colour vs the shade colour must differ.
4. **Camera:** one move, from where to where, at the hero's eye height.
5. **The surprise:** what happens between second 3 and 5 that nobody expects.

The first frame must work as a poster. The last must lead back into the first.

## 2. Files

Make a folder for the shot (for example `shots/mirror/`) with `shot.js` in it.
Read `examples/golden-mirror/shot.js` before your first shot.

```js
import * as THREE from 'three';
import { V, lerp } from 'vf-engine';

export default async function (stage) {
  stage.sky({ sunDir: [-0.55, 0.12, -1], top: '#5a6fae', horizon: '#f2a65e', glow: 0.85 });
  stage.fog({ color: '#e0aa72', density: 0.011 });
  stage.sunLight('#ffb36b', 3);
  const hero = new THREE.Mesh(new THREE.SphereGeometry(0.4, 32, 24),
    stage.roughen(new THREE.MeshStandardMaterial({ color: '#b8862f', metalness: 0.85, roughness: 0.35 })));
  stage.scene.add(hero);
  return {
    seconds: 8,
    exposure: 1.1,
    frame(t) { hero.position.y = 1.2 + 0.05 * Math.sin((t / 8) * Math.PI * 2); },
    camera(t) {
      const u = 0.5 - 0.5 * Math.cos((t / 8) * Math.PI * 2);
      return { eye: V(lerp(3, 1.5, u), 1.4, lerp(5, 3, u)), look: V(0, 1.2, 0), fov: 42 };
    },
  };
}
```

## 3. Engine calls

| Call | What it does |
|---|---|
| `stage.sky({ sunDir, top, horizon, glowCol, glow })` | gradient sky dome + sun disc + glow |
| `stage.fog({ color, density })` | exponential haze melting far things into the horizon colour |
| `stage.sunLight(color, intensity)` | shadow-casting directional light along the sky sun direction |
| `stage.roughen(material, { scale, bump })` | procedural worn surface: shared noise texture as bump + roughness variation. Use on everything |
| `stage.draw(shot, t, n)` | poses the shot at time t, averaging n sub-frames for motion blur |

A shot returns `{ seconds, exposure, frame(t), camera(t) }`. `camera(t)` returns
`{ eye, look, fov }`. Everything is a pure function of time: no clocks, no
`Math.random()` (use the exported deterministic `hash(n, salt)`), and every
motion must complete a whole number of turns in `seconds` so the loop closes.
`frame`/`camera` may be asked for times just before 0 and just after the end:
wrap time with `((t % seconds) + seconds) % seconds` where it matters.

## 4. Rules

1. Sun low, behind or beside the hero — never behind the camera.
2. Haze between near and far; depth comes from air, not just size.
3. One camera move, soft start and finish, never stopping dead (a cosine
   push-in-and-back over the loop is the house move).
4. Something small beside something big, so size can be felt.
5. Nothing smooth, nothing one flat colour: `stage.roughen` everything.
6. Something new every two seconds: a gust, a swing, a glint.
7. No burnt-white patch bigger than a coin, no pure-black hole: fix with
   `exposure` before touching the sun.
8. Look at your own stills before showing them, name the worst fault, repair
   it, look again. Six to a dozen rounds is normal.
9. One shot only: no cuts, no people or faces, no sound, no text in frame.
   For character stories use the Remotion bridge pipeline (`bridge/` at repo root).

## 5. Look, repair, draw

Run from this skill folder (`npm install` once; needs Chrome + ffmpeg on PATH):

```
node render.mjs --stills=0,2,4,6,7.9 --n=4 --size=960x540 <shotdir>   quick sheet (out/sheet.jpg)
node render.mjs --stills=0 <shotdir>                                   one full-quality still
node render.mjs --stills=0,7.999 <shotdir>                             loop check: frames must match
node render.mjs --video --n=4 --size=640x360 <shotdir>                 fast test film (out/test.mp4)
node render.mjs --video <shotdir>                                      the film (out/film.mp4, 1080p)
```

Finished frames are kept: re-running a video resumes where it stopped, and
changing only the shot's later seconds reuses earlier frames only if you
delete them — when in doubt, clear the shot's `out/frames` folder first.
