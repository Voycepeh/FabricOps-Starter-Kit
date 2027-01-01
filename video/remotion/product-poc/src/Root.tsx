import {Composition} from 'remotion';
import {FabricOpsFullVideo, OVERVIEW_FPS, OVERVIEW_FRAMES} from './compositions/FabricOpsFullVideo';

export const Root = () => (
  <Composition
    id="FabricOpsFullVideo"
    component={FabricOpsFullVideo}
    durationInFrames={OVERVIEW_FRAMES}
    fps={OVERVIEW_FPS}
    width={1280}
    height={720}
  />
);
