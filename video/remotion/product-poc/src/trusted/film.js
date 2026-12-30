import glyphs from './icons.json';
import chapters from './chapters.json';
import starts from './starts.json';
import times from './times.json';
const D='#07101f',S='#111e32',V='#192a43',W='#f7f9fd',M='#abbcd1',B='#59aaff',G='#38d991',P='#bc9aff',O='#ffad55',L='#3b516d';
const clamp=n=>Math.min(1,Math.max(0,n)),ease=x=>{let a=clamp(x);return a*a*(3-2*a)},esc=x=>String(x).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
function frame(t){
 const c=Math.min(7,chapters.findLastIndex(x=>x<=t)),now=chapters[c],endTime=chapters[c+1],
   part=Math.max(0,starts.findLastIndex(x=>x<=t)),elapsed=t-now;
 const f=(at,d=1.6)=>ease((t-at)/d),fadeP=(p,offset=0,d=1.6)=>f(starts[p]+offset,d),span=(p,r)=>starts[p]+(times[p+1]-starts[p])*r;
 let o='<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="1280" height="720" viewBox="0 0 1280 720" font-family="Inter,Arial,sans-serif"><rect width="1280" height="720" fill="'+D+'"/>',serial=0,count=0;
 const txt=(x,y,s,z=32,c=W,w=600,anchor='start',font='Inter,Arial,sans-serif')=>{if(s)o+='<text x="'+x+'" y="'+y+'" font-family="'+font+'" font-size="'+z+'" fill="'+c+'" font-weight="'+w+'" text-anchor="'+anchor+'" letter-spacing="'+(font.startsWith("DejaVu")?0:-z*.02)+'">'+esc(s)+'</text>'},
  mid=(x,y,s,z=32,c=W,w=600)=>txt(x,y,s,z,c,w,'middle'),
  mono=(x,y,s,z=28,c=B)=>txt(x,y,s,z,c,500,'start','DejaVu Sans Mono,monospace'),
  box=(x,y,w,h,c=S,b='none',r=14)=>o+='<rect x="'+x+'" y="'+y+'" width="'+w+'" height="'+h+'" rx="'+r+'" fill="'+c+'" stroke="'+b+'" stroke-width="2"/>',
  path=(d,c=L,w=3,ext='')=>o+='<path d="'+d+'" fill="none" stroke="'+c+'" stroke-width="'+w+'" stroke-linejoin="round" stroke-linecap="round" '+ext+'/>',
  line=(x,y,X,Y,c=L,w=2)=>path('M'+x+' '+y+'L'+X+' '+Y,c,w),
  group=(a=1,x=0,y=0,k=1)=>o+='<g opacity="'+clamp(a)+'" transform="translate('+x+' '+y+') scale('+k+')">',end=()=>o+='</g>';
 function icon(name,x,y,z,col=B,alpha=1){let [dim,paths]=glyphs[name],key='q'+serial+++'_';group(alpha,x-z/2,y-z/2,z/dim);o+='<g '+(dim===24?'fill="none" stroke="'+col+'" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.55"':'')+'>'+paths.replaceAll('id="','id="'+key).replaceAll('url(#','url(#'+key)+'</g>';end()}
 function item(fn,a=1,x=0,y=0){count++;group(a,x,y);fn();end()}
 function route(d,col,a=1,phase=0,w=4){group(a);path(d,L,w);path(d,col,w,'stroke-dasharray="32 152" stroke-dashoffset="'+(-t*42-phase)+'"');end()}
 function arrow(x,y,dir,col,a=1){group(a);let d=dir==='R'?'M'+(x-18)+' '+(y-11)+'L'+x+' '+y+'L'+(x-18)+' '+(y+11):dir==='L'?'M'+(x+18)+' '+(y-11)+'L'+x+' '+y+'L'+(x+18)+' '+(y+11):dir==='D'?'M'+(x-11)+' '+(y-18)+'L'+x+' '+y+'L'+(x+11)+' '+(y-18):'M'+(x-11)+' '+(y+18)+'L'+x+' '+y+'L'+(x+11)+' '+(y+18);path(d,col,4);end()}
 function node(n,title,x,y,col,z=104,a=1,sub=''){item(()=>{icon(n,x,y,z,col);mid(x,y+z/2+41,title,34,W,650);if(sub)mid(x,y+z/2+80,sub,24,col,550)},a)}
 function card(n,title,sub,x,y,w,h,col,a=1){item(()=>{box(x-w/2,y-h/2,w,h,S,col,16);icon(n,x,y-(sub?37:24),72,col);mid(x,y+(sub?31:48),title,31,W,650);if(sub)mid(x,y+66,sub,23,M,500)},a)}
 function hl(x,y,w,h,col,a=1){group(a);o+='<rect x="'+x+'" y="'+y+'" width="'+w+'" height="'+h+'" rx="12" fill="'+col+'" fill-opacity=".13" stroke="'+col+'" stroke-width="2"/>';end()}
 function title(s,y=116,col=W,size=52,a=1){item(()=>mid(640,y,s,size,col,700),a)}
 function codeLine(x,y,s,a=1,size=27,col=B){group(a);mono(x,y,s,size,col);end()}
 // 1. From departmental data to trusted access to AI. All five subjects stay in place.
 function opportunity(){
  let link=fadeP(0,6,3),trust=fadeP(1,7,3),ai=fadeP(0,1,2);
  let srcs=[['HR',167],['Finance',359],['Operations',551]];
  srcs.forEach(([s,y],i)=>{
   let pathData=y===359?'M270 359H515':'M270 '+y+'H355Q390 '+y+' 390 '+(y<360?y+35:y-35)+'V'+(y<360?325:395)+'Q390 360 425 360H515';route(pathData,P,link,55*i);
   node('Lakehouse',s,185,y,B,86,fadeP(0,2+i*.9,1.7))
  });
  route('M765 360H1015',G,trust);arrow(1015,360,'R',G,trust);
  card('ShieldCheck','Trusted data access','',640,360,280,185,P,Math.max(.22,fadeP(1,1,2.5)));
  node('DataAgent','AI & innovation',1094,360,G,123,Math.max(.34,ai))
 }
 // 2. Multi-party agreement. Two source stewards and two delegated stewards,
 // with one common agreement concept, rather than a separate diagram for each person.
 function agreement(){
  let sources=fadeP(2,1.5,2.2),delegated=fadeP(2,8,2.5),agree=fadeP(3,0,2.4);
  for(let k=0;k<2;k++){let y=220+k*280;
   route('M355 '+y+'H405Q440 '+y+' 440 '+(k?465:255)+'V'+(k?395:325)+'Q440 360 475 360H500',P,Math.max(.25,agree),k*70);
   route('M780 360H805Q840 360 840 '+(k?395:325)+'V'+(k?465:255)+'Q840 '+y+' 875 '+y+'H925',P,Math.max(.25,agree),k*70);
  }
  card('UserRound','HR','Source steward',195,220,320,178,B,sources);
  card('UserRound','Finance','Source steward',195,500,320,178,B,sources);
  item(()=>{box(480,230,320,260,S,P,17);icon('Handshake',640,290,92,P);mid(640,371,'Data agreement',34,W,700);
    group(agree);mid(640,420,'Purpose · responsibility',24,M,500);mid(640,454,'Conditions of use',24,M,500);end()},Math.max(.22,agree));
  card('Users','Analytics','Delegated steward',1085,220,320,178,G,delegated);
  card('Users','AI project','Delegated steward',1085,500,320,178,G,delegated);
 }
 // 3. Governance and Engineering circle. Contract is the central shared definition.
 function loop(closing=false){
  let gov=closing?1:fadeP(4,7,2),eng=closing?1:fadeP(4,9,2),co=closing?1:fadeP(5,0,2.2),ev=closing?1:fadeP(5,10,2.2);
  route('M210 275V200Q210 120 290 120H990Q1070 120 1070 200V275',P,Math.max(.3,co),0,5);
  route('M1070 445V525Q1070 596 999 596H281Q210 596 210 525V445',B,Math.max(.22,ev),80,5);
  arrow(1070,275,'D',P,co);arrow(210,445,'U',B,ev);
  card('Notebook','Governance','',210,360,315,170,P,Math.max(.18,gov));
  card('Pipeline','Engineering','',1070,360,315,170,B,Math.max(.18,eng));
  item(()=>{icon('FileCheck2',640,296,142,P);mid(640,423,'Data Contract',55,W,700)},Math.max(.12,co));
  item(()=>{box(415,525,450,145,D,'none',12);icon('Lakehouse',640,558,80,B);mid(640,632,'Metadata Lakehouse',31,B,600);mid(640,665,'Pipeline evidence',22,M,500)},Math.max(.2,ev));
  title('FabricOps',88,W,44,closing?1:fadeP(4,0,2))
 }
 // 4. Central metadata with distributed teams. The shared workspace moves once
 // to make room for the linked engineering workspaces.
 function architecture(){
  let teams=fadeP(6,10,2.6),shift=fadeP(6,9.5,3),x=640-345*shift;
  route('M'+(x+226)+' 360H570Q604 360 604 326V216Q604 182 638 182H808',P,teams,0);
  route('M'+(x+226)+' 360H570Q604 360 604 394V504Q604 538 638 538H808',P,teams,50);
  item(()=>{box(x-225,199,450,322,S,P,17);mid(x,253,'Governance workspace',34,W,700);icon('Lakehouse',x,333,103,P);mid(x,419,'Metadata Lakehouse',31,W,650);mid(x,460,'Stewards · Agreements · Contracts',22,M,500)},fadeP(6,1,2.6));
  card('Notebook','HR Engineering','Own data + code',1000,182,382,175,B,teams);
  card('Notebook','Finance Engineering','Own data + code',1000,538,382,175,B,fadeP(6,11,2.6));
  if(t>span(7,.72))item(()=>{icon('Lock',659,360,50,O);mid(659,415,'Fabric permissions',23,O,650)},f(span(7,.72),1.6))
 }
 // Persistent stage language, shared by the engineering walkthrough and validation.
 function stages(y,active=-1,opacity=1){
  const names=['Settings','Lakehouse','CodeXml','DataWarehouse','ClipboardCheck'],labels=['Setup','Read','Transform','Write','Finalize'];
  for(let k=0;k<5;k++){let x=132+k*254,col=k===2?G:B;
   if(k<4){route('M'+(x+84)+' '+y+'H'+(x+169),B,opacity,35*k);arrow(x+169,y,'R',B,opacity)}
   let q=active===k?1:0;item(()=>{hl(x-109,y-99,218,222,col,q*.7);icon(names[k],x,y,108,col);mid(x,y+93,labels[k],35,q?col:W,650)},opacity)
  }
 }
 function pipelineLayout(checks=false){
  // Warehouse to Lakehouse path, using native Fabric symbols and the same notebook.
  let tRead=checks?starts[15]:starts[9],evidence=checks?fadeP(16,4,2.5):fadeP(10,7,2.4),working=checks?fadeP(15,1,2):fadeP(9,0,2);
  route('M240 327H338',B,working);arrow(338,327,'R',B,working);
  route('M942 327H1040',B,working);arrow(1040,327,'R',B,working);
  route('M640 501V540',P,evidence);arrow(640,540,'D',P,evidence);
  node('DataWarehouse','Warehouse',156,327,B,104,Math.max(.22,working));
  node('Lakehouse','Lakehouse',1124,327,B,105,Math.max(.25,working));
  item(()=>{box(340,110,600,390,S,B,17);box(340,110,600,67,V,'none',17);icon('Notebook',384,143,44,B);txt(420,156,'02_pipeline',31,W,700);
   let names=['setup_pipeline()','orchestrate_read()','Custom PySpark','orchestrate_write()','finalize_pipeline()'];
   let ic=['Settings','Lakehouse','CodeXml','DataWarehouse','ClipboardCheck'];
   let step=checks?(t<starts[16]?1:t<span(16,.52)?2:3):t<span(9,.26)?1:t<span(9,.70)?2:t<starts[10]?3:4;
   for(let k=0;k<5;k++){let y=219+k*62,col=k===2?G:B;hl(361,y-29,556,49,col,k===step?.7:0);icon(ic[k],391,y-7,39,col);mono(429,y,names[k],26,k===step?col:M);if(checks&&(k===1||k===3))icon('ShieldCheck',895,y-8,34,P,fadeP(16,0,2))}
   },Math.max(.3,working));
  item(()=>{box(293,542,694,127,S,P,14);icon('Lakehouse',358,605,74,P);txt(414,593,'Metadata Lakehouse',32,W,700);txt(414,633,checks?'Guardrail outcomes · run evidence':'Profiles · samples · lineage · runs',25,M,500)},evidence);
  if(checks)item(()=>{box(794,30,379,56,D,P,12);icon('FileLock2',828,58,32,P);txt(860,67,'Frozen Data Contract',25,P,650)},fadeP(15,0,1.3))
 }
 function engineering(){
  // First establish package / notebook lifecycle, then spend the rest of the
  // chapter inside the same pipeline. No sentence-level cuts.
  let switchAt=starts[9]-.45;
  if(t<switchAt){group(ease((switchAt-t)/.55));let intro=fadeP(8,1,1.4),firstStep=span(8,.62),step=t<firstStep?-1:Math.min(4,Math.floor((t-firstStep)/Math.max(.45,(switchAt-firstStep)/5)));
   stages(348,step,Math.max(.25,intro));end();
   // The five stages are the entire frame; the spoken package and template
   // provide context without a separate floating headline.
  }else{group(f(switchAt,.65));pipelineLayout(false);end()}
 }
 // 6. A single Contract editor surface remains throughout the chapter.
 // This is a simplified view of actual authoring controls, using generic fields.
 function contract(){
  let data=fadeP(11,2,2),ai=fadeP(12,0,1.7),sens=fadeP(12,4,1.7),dq=fadeP(12,8,1.7),approved=fadeP(13,0,1.7);
  item(()=>{box(79,100,1122,516,S,L,18);box(79,100,1122,72,V,'none',18);icon('FileCheck2',125,136,50,P);txt(165,150,'Data Contract',37,W,700);
   let tag=approved>.7?'Draft ready for review':t>=span(12,.76)?'Human review':'Draft';box(927,119,245,42,D,P,8);mid(1049,148,tag,21,P,600);
   // Left is the actual shared evidence context; right is the authoring surface.
   line(446,192,446,593,L,2);
   txt(113,229,'Dataset context',30,B,700);icon('Lakehouse',262,289,80,B);
   group(data);mid(262,367,'Catalogue',26,W);mid(262,408,'Profiles',26,W);mid(262,449,'Sample rows',26,W);end();
   const labels=['Descriptions','Sensitivity','Data Quality','Other guardrails'],values=['employee_id → Employee identifier','work_email → Review classification','“Employee ID is required” → Completeness','Schema · Grain · Freshness'],on=[ai,sens,dq,approved];
   for(let k=0;k<4;k++){let y=245+k*92;let a=on[k];box(468,y-38,699,75,k===3?D:S,L,9);hl(468,y-38,699,75,P,a*.65);icon(['FileText','FileLock2','ListChecks','ShieldCheck'][k],506,y-2,35,P,.3+.7*a);txt(539,y-7,labels[k],29,W,650);group(a);txt(539,y+27,values[k],23,M,500);end()}
  });
  if(t>=starts[12])item(()=>{box(475,25,330,57,D,P,10);icon('Sparkles',513,53,33,P);txt(544,62,'AI-assisted authoring',25,P,650)},ai*(1-approved))
 }
 // 7. Compare modes then revisit the identical engineering canvas. No need for
 // a new pipeline diagram per guardrail, only the contract and evidence.
 function modes(){
  let choose=[fadeP(14,10,1.5),fadeP(15,0,1.5),fadeP(15,6.5,1.5)],select=choose[2]>.5?2:choose[1]>.5?1:choose[0]>.5?0:-1;
  let titleText=['Ungoverned','Dry Run','Governed'],sub=['Build and publish','Validate without publishing','Enforce active contracts'],ic=['Play','ScanSearch','ShieldCheck'],colors=[B,P,G];
  for(let i=0;i<3;i++){let x=235+405*i,transition=select===-1?0:choose[select],a=select===-1||select===i?1:1-.52*transition;
   item(()=>{box(x-176,200,352,318,S,select===i?colors[i]:L,18);icon(ic[i],x,288,105,colors[i]);mid(x,404,titleText[i],38,W,700);mid(x,455,sub[i],22,M,550);
    if(i===2&&t>=span(15,.67)){group(f(span(15,.67),1));box(x-158,470,316,43,'#3d2d24',O,9);icon('Lock',x-121,491,27,O);mid(x+14,500,'Validation pending',23,O,600);end()}},a)
  }
  title('Pipeline execution modes',120,W,53);
 }
 function assurance(){
  // Keep the modes as one frame over the explanation. The pipeline is revisited
  // for the validation segment using the exact layout from engineering.
  let a=span(14,.48),b=starts[16]-.45,d=starts[17]+.5;
  if(t<a){group(ease((a-t)/.6));loop(true);end()}
  else if(t<b){group(f(a,.7)*ease((b-t)/.6));modes();end()}
  else if(t<d){group(f(b,.7)*ease((d-t)/.6));pipelineLayout(true);end()}
  else{group(f(d,.7));loop(true);end()}
 }
 function gains(){
  let a=fadeP(18,0,1.5),b=fadeP(18,6.5,1.8),d=fadeP(19,1,1.7),out=fadeP(19,8,2.2);
  let finish=span(19,.83);
  if(t<finish){
    route('M255 200H395Q435 200 435 240V323Q435 360 475 360H520',B,a,0);
    route('M255 360H520',P,b,40);
    route('M255 520H395Q435 520 435 480V397Q435 360 475 360H520',P,d,80);
    route('M765 360H1000',G,out);arrow(1000,360,'R',G,out);
    node('Pipeline','Engineering',178,200,B,87,a);
    node('ShieldCheck','Governance',178,360,P,87,b);
    node('Users','Data stewards',178,520,P,87,d);
    card('ShieldCheck','Trusted data','',640,360,290,174,G,Math.max(.3,out));
    node('DataAgent','AI & innovation',1090,360,G,120,Math.max(.3,out))
  }else{let q=f(finish,1.1);title('FabricOps',329,W,105,q);item(()=>mid(640,424,'Enabling innovation through trusted data',44,G,650),q)}
 }
 let exit=c===7?1:ease((endTime-t)/.8),enter=c===0?ease((t-now)/1.1):ease((t-now)/1.05);
 group(exit*enter);
 [opportunity,agreement,()=>loop(false),architecture,engineering,contract,assurance,gains][c]();
 end();if(count>5)throw new Error('Visual element limit '+count+' chapter '+c);return o+'</svg>';
}

export {frame};
