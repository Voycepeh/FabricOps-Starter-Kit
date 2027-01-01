# FabricOps motion workflow

Use the existing Remotion engine and source assets. Never substitute a new renderer for this project unless explicitly requested.

## Direction
1. Read the relevant project-local iart skill(s) in .agents/skills/ before planning or animating: explainer-video, motion-art-direction, animation-principles, remotion-video.
2. Lock the narrative first. The homepage MP4 contains the approved narration. Use the measured starts and chapter timings, not sentence count. Each chapter has a single visual proposition, with motion revealing relationships while holding a stable scene. Use pauses to distinguish chapters.
3. Use the Opus catalogue via npm run motions -- "query". Review actual motion source and choose only components that clarify meaning. Only two motions are vendored; acquire other exact upstream sources using native Opus tools if needed. Use vendor/opus/CHOOSING.md. Opus is a building-block library, not the art director.
4. Prefer the original FabricOps technical diagrams and Fabric icons for the actual system. Follow https://github.com/cathrynlavery/diagram-design for any new or updated diagram. Preserve the governance and engineering loop with the Data Contract at its centre; distinguish data agreements with delegated stewards from Data Contracts; show one governance workspace and multiple engineering workspaces. Do not imply data movement or access from a logical link.
5. Motion language: existing deep navy surface with blue for engineering, violet for governance, green for trusted outputs, orange only for deliberate cautions. Use smooth acceleration/deceleration, measured holds and chapter transitions. Keep at most five focal elements at once. No permanent headings, footer line, decorative labels, generic flashing icons, or slide-per-sentence rhythm.
6. Generic organization examples: HR, finance, education or operations; no institution-specific branding or business-analysis claims. Show technical accuracy and validate terminology against FabricOps main when changing technical content.
7. Inspect stills across every chapter, transitions and beginning/end; compare speech against actual visual cue timings. Verify final encoded video and audio. Do not silently replace approved narration or imply an unrendered composition was exported.

## Repository integration

Keep FabricOpsFullVideo as the sole composition. Its master is docs/assets/FabricOps_Overview_Video_web.mp4. Keep chapter offsets in src/compositions/FabricOpsFullVideo.tsx aligned with the embedded narration. See the root AGENTS.md and design/brand.json for repository guidance.
