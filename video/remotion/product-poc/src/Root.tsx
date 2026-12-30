import {Composition, Folder} from 'remotion';
import {FabricOpsFullVideo} from './compositions/FabricOpsFullVideo';
import {WorkspaceArchitecture} from './scenes/WorkspaceArchitecture';
import {FULL_VIDEO_DURATION, VIDEO_FPS, WORKSPACE_ARCHITECTURE_DURATION_SECONDS} from './videoConfig';

import {TrustedData, TRUSTED_FPS, TRUSTED_FRAMES, OpusAgreement, OpusBrand} from './TrustedData';

export const Root = () => (
  <>
    <Folder name="Trusted-Data">
      <Composition id="FabricOpsTrustedData" component={TrustedData} width={1280} height={720} fps={TRUSTED_FPS} durationInFrames={TRUSTED_FRAMES} defaultProps={{opusEnd:false}} />
      <Composition id="FabricOpsTrustedDataOpus" component={TrustedData} width={1280} height={720} fps={TRUSTED_FPS} durationInFrames={TRUSTED_FRAMES} defaultProps={{opusEnd:true}} />
    </Folder>
    <Folder name="Opus-Previews">
      <Composition id="FabricOpsOpusAgreement" component={OpusAgreement} width={1280} height={720} fps={30} durationInFrames={360} />
      <Composition id="FabricOpsOpusBrand" component={OpusBrand} width={1280} height={720} fps={24} durationInFrames={110} />
    </Folder>
    <Folder name="Scenes">
      <Composition
        id="WorkspaceArchitecture"
        component={WorkspaceArchitecture}
        durationInFrames={WORKSPACE_ARCHITECTURE_DURATION_SECONDS * VIDEO_FPS}
        fps={VIDEO_FPS}
        width={1920}
        height={1080}
      />
    </Folder>
    <Composition
      id="FabricOpsFullVideo"
      component={FabricOpsFullVideo}
      durationInFrames={FULL_VIDEO_DURATION}
      fps={VIDEO_FPS}
      width={1920}
      height={1080}
    />
  </>
);

