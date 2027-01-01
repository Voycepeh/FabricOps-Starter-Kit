import {copyFile, mkdir, readdir, readFile, unlink} from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const mascotFiles = [
  'robot-carrying.png',
  'robot-coding.png',
  'robot-dev.png',
  'robot-dragging.png',
  'robot-masking.png',
  'robot-neutral.png',
  'robot-pointing.png',
  'robot-prod.png',
  'robot-scanning.png',
  'robot-validate.png',
  'robot-writing.png',
];

const projectRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const repositoryRoot = path.resolve(projectRoot, '../../..');
const sourceMascotDirectory = path.join(repositoryRoot, 'docs', 'assets', 'mascots');
const targetMascotDirectory = path.join(projectRoot, 'public', 'mascots');
const overview = path.join(repositoryRoot, 'docs', 'assets', 'FabricOps_Overview_Video_web.mp4');
const targetOverview = path.join(projectRoot, 'public', 'overview.mp4');
const targetAudioDirectory = path.join(projectRoot, 'public', 'audio');
const workspaceNarrationFilename = 'workspace-architecture-narration.m4a';
const sourceWorkspaceNarration = path.join(projectRoot, workspaceNarrationFilename);
const targetWorkspaceNarration = path.join(targetAudioDirectory, workspaceNarrationFilename);
const checkOnly = process.argv.includes('--check');

const readTargetEntries = async () => {
  try {
    return await readdir(targetMascotDirectory);
  } catch (error) {
    if (error.code === 'ENOENT') {
      return [];
    }
    throw error;
  }
};

const sourceAssets = new Map();
for (const filename of mascotFiles) {
  sourceAssets.set(filename, await readFile(path.join(sourceMascotDirectory, filename)));
}
const video = await readFile(overview);
const workspaceNarration = await readFile(sourceWorkspaceNarration);

if (sourceAssets.get('robot-masking.png').equals(sourceAssets.get('robot-validate.png'))) {
  throw new Error('robot-masking.png and robot-validate.png must remain distinct assets.');
}

const targetEntries = await readTargetEntries();
const obsoleteTargets = targetEntries.filter((filename) => filename.startsWith('robot-') && filename.endsWith('.png') && !sourceAssets.has(filename));

if (checkOnly) {
  const problems = [...obsoleteTargets.map((filename) => `obsolete target: ${filename}`)];
  for (const [filename, source] of sourceAssets) {
    try {
      const target = await readFile(path.join(targetMascotDirectory, filename));
      if (!source.equals(target)) {
        problems.push(`out-of-sync target: ${filename}`);
      }
    } catch (error) {
      if (error.code === 'ENOENT') {
        problems.push(`missing target: ${filename}`);
      } else {
        throw error;
      }
    }
  }
  try {
    const target = await readFile(targetOverview);
    if (!video.equals(target)) {
      problems.push(`out-of-sync target: public/overview.mp4`);
    }
  } catch (error) {
    if (error.code === 'ENOENT') {
      problems.push(`missing target: public/overview.mp4`);
    } else {
      throw error;
    }
  }
  try {
    const target = await readFile(targetWorkspaceNarration);
    if (!workspaceNarration.equals(target)) {
      problems.push(`out-of-sync target: public/audio/${workspaceNarrationFilename}`);
    }
  } catch (error) {
    if (error.code === 'ENOENT') {
      problems.push(`missing target: public/audio/${workspaceNarrationFilename}`);
    } else {
      throw error;
    }
  }
  if (problems.length > 0) {
    throw new Error(`Remotion asset check failed:\n${problems.join('\n')}`);
  }
  console.log(`Verified overview, workspace narration and ${mascotFiles.length} synchronized mascot assets.`);
} else {
  await mkdir(targetMascotDirectory, {recursive: true});
  await mkdir(targetAudioDirectory, {recursive: true});
  await Promise.all([...sourceAssets.keys()].map((filename) => copyFile(
    path.join(sourceMascotDirectory, filename),
    path.join(targetMascotDirectory, filename),
  )));
  await copyFile(overview, targetOverview);
  await copyFile(sourceWorkspaceNarration, targetWorkspaceNarration);
  await Promise.all(obsoleteTargets.map((filename) => unlink(path.join(targetMascotDirectory, filename))));
  console.log(`Synchronized overview, workspace narration and ${mascotFiles.length} mascot assets.`);
}
