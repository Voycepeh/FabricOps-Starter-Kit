# FabricOps video production

Use the existing Remotion project, Opus Motion Library for reusable components, and iart Motion Skills for storyboarding, timing, and render inspection. Follow the project [AGENTS.md](AGENTS.md).

## Run locally

```sh
npm ci
npm run typecheck
npm run check:trusted
npm run studio
npm run motions -- "flow diagram"
```

The existing `npm run render` still renders FabricOpsFullVideo; its composition, cadence, narration and source assets remain unchanged. The new eight-chapter film uses the supplied generic narration and original SVG assets:

| Composition | Purpose |
| --- | --- |
| FabricOpsFullVideo | Existing product POC |
| FabricOpsTrustedData | 5:24 product overview with original SVG visuals and narration |
| FabricOpsTrustedDataOpus | Same film with an optional Opus wordmark outro |
| FabricOpsOpusAgreement | Silent, isolated Opus flow-diagram preview |
| FabricOpsOpusBrand | Silent, isolated Opus wordmark reveal preview |

Use `npm run render:trusted` or `npm run render:trusted-opus` to render the alternate masters. The pre-render scripts synchronize original artwork and all audio from source. `npm run preview:opus` renders a still of the data agreement preview. Keep the original master intact until the owner approves any replacement.

## Motion libraries

- [Opus Motion Library](https://github.com/GovinduSasanka/opus-motion-library): compact offline search index of 617 upstream motions; two actual reusable motion sources, flow-diagram and logo-reveal-lines, and transitive helpers in `src/vendor/opus`. The [provenance](vendor/opus/provenance.json), upstream MIT license, notices, and [integration notes](vendor/opus/INTEGRATION-NOTES.md) are bundled. Font roles are adapted to local system fonts; no network font fetches are needed. The full catalogue is metadata, not 617 vendored components.
- [iart Motion Skills](https://github.com/iart-ai/motion-skills): four project-local skill directories in `.agents/skills/`, with references and render verification scripts, MIT license in `vendor/iart/LICENSE`. Refer to these during planning, pacing, animation and QA.

For the **full** upstream Opus CLI/MCP, clone and install its repository on your workstation. Use `node cli/mgl.mjs suggest "governed pipeline" --json` to explore assets, or register a local stdio MCP server using `node /absolute/path/to/opus-motion-library/mcp/server.mjs`. See [upstream integration documentation](vendor/opus/INTEGRATION.md). This repository includes neither an automatically launched MCP server nor the full Opus asset source tree.

## Review

The new film source is `src/trusted/film.js`; its script, captions, icon licenses, chapter timings and measured narration cues are next to it. The exact voice track is `trusted-narration.m4a`. The frame test samples every frame and enforces the original five-focal-element assertion. Use Remotion Studio and rendered stills at representative points in every chapter, plus the iart contact sheet and probe scripts, to review the actual motion and timing. Preview compositions are experimental, not approved replacements for the original technical diagrams.
