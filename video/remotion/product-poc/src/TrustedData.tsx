import {AbsoluteFill, Sequence, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';
import {Audio} from '@remotion/media';
import {frame} from './trusted/film';
import chapters from './trusted/chapters.json';
import starts from './trusted/starts.json';
import times from './trusted/times.json';
import {logoRevealLines} from './vendor/opus/motions/text/logo-reveal-lines';
import {flowDiagram} from './vendor/opus/motions/data/flow-diagram';

export const TRUSTED_FPS = 24;
export const TRUSTED_FRAMES = Math.ceil(chapters[chapters.length - 1] * TRUSTED_FPS);
const outroAt = Math.round((starts[19] + (times[20] - starts[19]) * .83) * TRUSTED_FPS);

export const OpusBrand = () => {
  const Brand = logoRevealLines.component;
  return <Brand {...logoRevealLines.defaultProps} text="FabricOps" tagline="Enabling innovation through trusted data" lines={3} background="#07101f" ink="#f7f9fd" accent="#38d991" speed={0.85} fontFamily="Inter, Arial, sans-serif" exit={false}/>;
};

export const OpusAgreement = () => {
  const Flow = flowDiagram.component;
  return <Flow {...flowDiagram.defaultProps}
    nodes={[
      {id:'hr',label:'HR data',icon:'db',x:16,y:27},
      {id:'finance',label:'Finance data',icon:'db',x:16,y:73},
      {id:'agreement',label:'Data agreement',icon:'shield',x:50,y:50},
      {id:'analytics',label:'Analytics team',icon:'user',x:84,y:27},
      {id:'ai',label:'AI project',icon:'spark',x:84,y:73},
    ]}
    edges={[
      {from:'hr',to:'agreement'},{from:'finance',to:'agreement'},
      {from:'agreement',to:'analytics'},{from:'agreement',to:'ai'},
    ]}
    steps={[{at:60,edge:0},{at:120,edge:1},{at:200,edge:2},{at:260,edge:3}]}
    direction="horizontal" theme="dark" accent="#bc9aff" packetColor="#38d991"
    drawFrames={35} stagger={16} stepFrames={66} loop={false} title="" />;
};
export const TrustedData = ({opusEnd}: {opusEnd: boolean}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const t = Math.min(f/fps,chapters[chapters.length-1]-.001);
  return <AbsoluteFill style={{backgroundColor:'#07101f'}}>
    <Audio src={staticFile('audio/trusted-narration.m4a')} />
    <AbsoluteFill dangerouslySetInnerHTML={{__html:frame(t)}} />
    {opusEnd && <Sequence from={outroAt} durationInFrames={TRUSTED_FRAMES-outroAt}><OpusBrand /></Sequence>}
  </AbsoluteFill>;
};
