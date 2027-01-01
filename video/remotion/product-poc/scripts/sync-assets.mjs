import {copyFile, mkdir, readFile} from 'node:fs/promises';

const master = new URL('../../../../docs/assets/FabricOps_Overview_Video_web.mp4', import.meta.url);
const target = new URL('../public/overview.mp4', import.meta.url);

if (!process.argv.includes('--check')) {
  await mkdir(new URL('.', target), {recursive: true});
  await copyFile(master, target);
}

const [source, copy] = await Promise.all([readFile(master), readFile(target)]);
if (!source.length || !source.equals(copy)) {
  throw new Error('Run npm run assets:sync to refresh public/overview.mp4.');
}
console.log('Verified the homepage video and embedded narration.');
