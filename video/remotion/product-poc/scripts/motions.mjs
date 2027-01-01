import {readFileSync} from 'node:fs';
const catalog=JSON.parse(readFileSync(new URL('../vendor/opus/catalog.json',import.meta.url)));
const query=process.argv.slice(2).join(' ').toLowerCase().trim();
const terms=query.split(/\s+/).filter(Boolean);
const vendored=new Set(['flow-diagram','logo-reveal-lines']);
const sorted=catalog.map(m=>{
  const hay=[m.id,m.title,m.category,m.description,m.useFor,...(m.roles||[])].join(' ').toLowerCase();
  const title=[m.id,m.title].join(' ').toLowerCase();
  return {m,score:terms.reduce((n,w)=>n+(title.includes(w)?4:hay.includes(w)?1:0),0)};
}).filter(x=>!terms.length||x.score).sort((a,b)=>b.score-a.score);
console.log(`${catalog.length} upstream entries; ${sorted.length} matches. [local] means source is bundled.`);
for(const {m} of sorted.slice(0,20)) console.log(`${vendored.has(m.id)?'[local] ':'        '}${m.id} — ${m.title}\n  ${m.useFor}\n  ${m.file}`);
