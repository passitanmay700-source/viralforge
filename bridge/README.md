# ViralForge Bridge Pipeline

Remotion + three.js animated shorts pipeline (bridge template adapted for ViralForge).

## Source & license
Adapted from **mromidev/claude-animated-shorts** (MIT License — see `LICENSE.upstream-mit.txt`).
Modified for ViralForge: project scaffold (package.json, Root, config) written for this repo;
scene sources under `src/videos/bridge/` originate from the upstream MIT template.

## Run locally
Requires Node 20+ and ffmpeg.

```bash
npm install
npx remotion still src/index.ts BridgeShort out/still.png --frame=400 --scale=0.5 --timeout=300000
npx remotion render src/index.ts BridgeShort out/bridge.mp4 --codec h264 --scale=0.5 --timeout=300000
```

Kenney prop `.glb` files (`public/bridge/kenney/`) are optional: missing props
are skipped automatically (houses/bridge geometry is procedural).
