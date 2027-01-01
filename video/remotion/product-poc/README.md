# FabricOps overview

The homepage and the single Remotion composition, `FabricOpsFullVideo`, share Revision 33. The master is [the homepage MP4](../../../docs/assets/FabricOps_Overview_Video_web.mp4). It contains the finished graphics and narration. The ten chapter offsets in [FabricOpsFullVideo.tsx](src/compositions/FabricOpsFullVideo.tsx) control playback of that file. Individual graphics are baked into the video.

Run these commands from this directory with Node.js 20.

```sh
npm ci
npm run assets:sync
npm run assets:check
npm run typecheck
npm run studio
```

Run `npm run render` to produce `out/fabricops-full-video.mp4`. Studio and render both refresh the local copy of the master. The expected output is 1280 × 720 at 24 fps for 335 seconds with audio.

## Motion design

Use `npm run motions -- "flow diagram"` to search the Opus catalogue. The flow diagram and logo reveal components are available locally for future edits. See [Opus provenance](vendor/opus/provenance.json) and [motion guidance](AGENTS.md) for the bundled sources and iart workflows.
