import {AbsoluteFill, OffthreadVideo, Sequence, staticFile} from 'remotion';

// Keep the same cut and narrator as the homepage. Chapter offsets use source frames.
export const OVERVIEW_FPS = 24;
export const OVERVIEW_FRAMES = 335 * OVERVIEW_FPS;
const chapters = [
  ['Data access and trust', 0],
  ['Introducing FabricOps', 37],
  ['Architecture', 59],
  ['Setting up a pipeline', 76],
  ['Read, transform and write', 127],
  ['Data catalogue and ownership', 179],
  ['AI assisted data contract authoring', 208],
  ['Governance in action', 263],
  ['Visibility and accountability', 279],
  ['Closing', 315.25],
] as const;

export const FabricOpsFullVideo = () => (
  <AbsoluteFill style={{backgroundColor: '#070f1f'}}>
    {chapters.map(([name, start], index) => {
      const from = start * OVERVIEW_FPS;
      const end = (chapters[index + 1]?.[1] ?? 335) * OVERVIEW_FPS;
      return (
        <Sequence key={name} name={name} from={from} durationInFrames={end - from}>
          <OffthreadVideo src={staticFile('overview.mp4')} trimBefore={from} />
        </Sequence>
      );
    })}
  </AbsoluteFill>
);
