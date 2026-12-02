// Generate the metadata ERD from the canonical generated reference model.
// Keep the reviewed design in docs/assets/fabricops-metadata-layout.svg.
// Usage: node scripts/generate_metadata_erd_svg.mjs [--check]
import fs from "node:fs";
import path from "node:path";
const root = path.resolve(import.meta.dirname, "..");
function renderMetadataSvg(layout, models) {
  // Show direct keys, Catalogue asset references and nested Run participation.
  // Dotted links expose physical asset references separately from record keys.
  const directKey = (name, field) => !field.local_field.includes("[]") && !field.referenced_field.includes("[]") &&
    !(name === "PIPELINE_RUN" && field.local_field === "promotion_id" && field.referenced_table === "METADATA_PIPELINE_REGISTRY");
  const routes = [
    ["DATA_STEWARD","DATA_OWNERSHIP","1-N","physical","M1205 220H1140V395H1115",[1205,220],[1115,395],"One steward owns many source dataset links; same-steward lineage inherits ownership"],
    ["DATA_CATALOGUE","DATA_OWNERSHIP","1-0..1","physical","M600 653V550Q600 542 608 542H775Q783 542 783 534V460Q783 452 791 452H815",[600,653],[815,452],"A Catalogue dataset has at most one explicit source steward link; derived datasets inherit through lineage"],
    ["DATA_CATALOGUE","DATA_CONTRACT","1-N","physical","M425 705H193Q185 705 185 697V253",[425,705],[185,253],"Required Contract Catalogue reference: asset_workspace_id + table_id + asset_type; the Catalogue asset must exist before draft creation"],
    ["DATA_STEWARD","DATA_AGREEMENT","N-N","physical","M1205 170H1115",[1205,170],[1115,170],"One steward may participate in many agreements"],
    ["DATA_AGREEMENT","DATA_CONTRACT_ACTIVATION","1-N","physical","M815 170H725",[815,170],[725,170],"One exact Agreement version may govern many physical frozen Contract selections"],
    ["PIPELINE_ACTIVATION","PIPELINE_REGISTRY","1-N","physical","M1745 253V653",[1745,253],[1745,653],"Exact independently approved package authorizes Engineering deployment; approval does not deploy"],
    ["DATA_CONTRACT_ACTIVATION","DATA_CONTRACT","N-1","physical","M425 170H335",[425,170],[335,170],"Each physical workspace/Table ID activation references one exact frozen Contract version independently of Pipeline Promotion"],
    ["PIPELINE_RUN","GUARDRAIL_RESULTS","1-N","physical","M1115 745H1205",[1115,745],[1205,745],"Pipeline run to recorded guardrail outcomes"],
    ["DATA_CATALOGUE","DATA_PROFILED","1-N","physical","M475 828V872Q475 880 467 880H193Q185 880 185 888V965",[475,828],[185,965],"Catalogue asset to column statistics"],
    ["DATA_CATALOGUE","DATA_PROFILED_FREQUENCY","1-N","physical","M575 828V965",[575,828],[575,965],"Catalogue asset to frequency observations"],
    ["DATA_CATALOGUE","GUARDRAIL_RESULTS","1-N","reference","M650 653V628Q650 620 658 620H1272Q1280 620 1280 628V653",[650,653],[1280,653],"Guardrail asset reference when resolved: asset_workspace_id + table_id + asset_type; not a separate Catalogue parent check"],
    ["DATA_CATALOGUE","DATA_LINEAGE","1-N","reference","M625 828V932Q625 940 633 940H767Q775 940 775 948V1197Q775 1205 783 1205H1812Q1820 1205 1820 1197V1189",[625,828],[1820,1189],"Each source or target asset reference is 1:N separately: join source_asset_workspace_id + source_table_id + source_asset_type and target_asset_workspace_id + target_table_id + target_asset_type separately to the Catalogue asset key; null sources represent constants or gaps"],
    ["DATA_CATALOGUE","DATA_ACCESS","1-N","physical","M675 828V872Q675 880 683 880H957Q965 880 965 888V965",[675,828],[965,965],"Catalogue table to observed permissions"],
    ["DATA_PROFILED","DATA_PROFILED_FREQUENCY","1-N","physical","M335 1051H425",[335,1051],[425,1051],"Optional statistical profile reference on frequency rows"],
    ["DATA_CONTRACT","GUARDRAIL_RESULTS","1-N","physical","M335 194H395V582Q395 590 403 590H1347Q1355 590 1355 598V653",[335,194],[1355,653],"Contract versions to their Guardrail results"],
    ["DATA_CATALOGUE","PIPELINE_RUN","N-N","nested","M725 745H815",[725,745],[815,745],"Run asset participation via operations: asset_workspace_id + table_id + asset_type; participation does not prove transformation dependencies"],
    ["PIPELINE_RUN","DATA_LINEAGE","1-N","physical","M1080 828V917Q1080 925 1088 925H1637Q1645 925 1645 933V965",[1080,828],[1645,965],"Finalized Run to scalar output/source dependency facts; detailed graph retained in Run"],
    ["DATA_CATALOGUE","DATA_SAMPLE","1-N","physical","M715 828V860Q715 868 723 868H1068Q1080 886 1092 868H1347Q1355 868 1355 876V913Q1373 925 1355 937V965",[715,828],[1355,965],"Catalogue asset to bounded profile sample; exact profile snapshot and Run identity required"],
    ["DATA_STEWARD","SENSITIVITY_FEEDBACK","1-N","physical","M1355 253V308",[1355,253],[1355,308],"Accountable steward to saved sensitivity reviews"],
  ];
  const esc = value => String(value).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
  const source = layout.indexOf("<a ");
  if(source < 0) throw Error("Missing template table anchors");
  const prefix = layout.slice(0,source).replace(/^<path [^\n]+\n/gm,"");
  let body = layout.slice(source);
  const found = new Set(), boxes = {};
  body = body.replace(/<a\b[^>]*>[\s\S]*?<\/a>/g, block => {
    const match = block.match(/<title>Open metadata documentation: ([A-Z_]+)<\/title>/);
    if(!match) throw Error("Unrecognized diagram table anchor");
    const name=match[1], model=models[name];
    if(!model) throw Error("Diagram contains table missing from canonical models: "+name);
    if(found.has(name)) throw Error("Duplicate table "+name);
    found.add(name);
    const rect=block.match(/<rect x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)"/);
    if(!rect) throw Error("Missing table geometry for "+name);
    const transform=block.match(/transform="translate\(\s*0\s+(-?[\d.]+)\s*\)"/);
    boxes[name]=[Number(rect[1]),Number(rect[2])+(transform?Number(transform[1]):0),Number(rect[3]),Number(rect[4])];
    const pk=(model.primary_key||[]).map(value=>["PK",value]);
    const fk=(model.foreign_keys||[]).filter(row=>directKey(name,row)).filter(row=>!pk.some(k=>k[1]===row.local_field)).map(row=>["FK",row.local_field]);
    // Show composite version references together without hiding either key.
    const groupedFk = fk.filter(([, value]) => !value.endsWith("_version") ||
      !fk.some(([, other]) => other === value.replace(/_version$/, "_id")))
      .map(([kind, value]) => [kind, value.endsWith("_id") && fk.some(([, other]) => other === value.replace(/_id$/, "_version"))
        ? value.replace(/_id$/, "_id/version") : value]);
    const nestedKeys = [...new Set(Object.values(models).flatMap(other => (other.foreign_keys || [])
      .filter(fk => fk.referenced_table === "METADATA_" + name && fk.referenced_field.includes("[]"))
      .map(fk => fk.referenced_field)))].map(value => ["UK", value]);
    // Ownership uses the same three columns as both its PK and Catalogue reference.
    const catalogueReference = name === "DATA_OWNERSHIP" ? [] : model.catalogue_reference_fields || [];
    const cataloguePrimary = name === "DATA_CATALOGUE";
    const operationReference = name === "PIPELINE_RUN" ? model.asset_identity_fields : [];
    const resultReference = name === "GUARDRAIL_RESULTS" ? model.asset_identity_fields : [];
    const lineageReferences = name === "DATA_LINEAGE"
      ? ["source_", "target_"].map(prefix => model.asset_identity_fields.filter(field => field.startsWith(prefix))) : [];
    const groupedAssetFields = [...resultReference, ...lineageReferences.flat()];
    const groupedPrimary = cataloguePrimary || name === "DATA_CONTRACT" || name === "DATA_OWNERSHIP";
    const primaryRows = groupedPrimary ? pk.map(([, field]) => ["", field])
      : catalogueReference.length && pk.length > 1 ? [["PK", model.primary_key.join(" + ")]]
      : pk;
    const keys = [...primaryRows, ...nestedKeys, ...groupedFk];
    const identityFields = model.asset_identity_fields.filter(field =>
      !model.primary_key.includes(field) && !catalogueReference.includes(field) && !operationReference.includes(field) && !groupedAssetFields.includes(field) && !fk.some(([, value]) => value === field));
    const fields = [
      ...catalogueReference,
      ...operationReference,
      ...groupedAssetFields,
      ...identityFields,
    ].map(value => ["", value]);
    if (cataloguePrimary) fields.push(["", "asset_workspace_name"], ["", "columns_json (current schema)"]);
    if (name === "DATA_AGREEMENT") fields.push(["", "participants_json"], ["", "ownership_json"]);
    const all = [...keys, ...fields];
    const maxRows = name === "DATA_LINEAGE" ? 8 : 6;
    const rows = all.length > maxRows ? [...all.slice(0, maxRows - 1), ["", `+${all.length - maxRows + 1} more fields`]] : all;
    const rowSpacing = name === "PIPELINE_REGISTRY" || rows.length >= 6 ? 20 : 24;
    const x=Number(rect[1]), y=Number(rect[2]);
    let lines=rows.map(([kind,value],i)=>{
      const baseline=y+57+rowSpacing*i;
      const label=kind?`<text x="${x+13}" y="${baseline}" fill="${kind==="PK"?"#7C3AED":"#2563EB"}" font-weight="700" font-size="14" font-family="Segoe UI, Arial, sans-serif">${kind}</text>\n`:"";
      const normalized=String(value);
      const visible=normalized.length>42?normalized.slice(0,39)+"…":normalized;
      return label+`<text x="${x+51}" y="${baseline}" fill="#19243A" font-size="${normalized.length > 35 ? 11 : normalized.length > 30 ? 12 : 14}" font-family="Segoe UI, Arial, sans-serif">${esc(visible)}</text>`;
    }).join("\n");
    const groups = [
      ["PK", groupedPrimary ? model.primary_key : [], 0, "Composite primary key"],
      ["FK", catalogueReference, keys.length, "Composite foreign key to DATA_CATALOGUE, checked by FabricOps"],
      ["FK", operationReference, keys.length, "Catalogue asset key within each operations[] entry; application-level reference, not a Delta constraint"],
      ["REF", resultReference, keys.length, "Optional physical Catalogue asset reference when resolved; results do not require a separate Catalogue parent check"],
      ...lineageReferences.map((fields, index) => ["REF", fields, keys.length + index * 3,
        `${index === 0 ? "Source" : "Target"} physical Catalogue asset key; join workspace, table and asset type together`]),
    ];
    for (const [kind, groupFields, firstRow, title] of groups) {
      if (!groupFields.length) continue;
      const color = kind === "FK" ? "#2563EB" : "#7C3AED";
      const firstBaseline = y + 57 + firstRow * rowSpacing;
      const lastBaseline = firstBaseline + (groupFields.length - 1) * rowSpacing;
      const mid = (firstBaseline + lastBaseline) / 2;
      lines += `\n<g data-key-role="${kind}" data-key-fields="${esc(groupFields.join(","))}"><title>${title}</title><path d="M${x+45} ${firstBaseline-10}H${x+39}V${lastBaseline+4}H${x+45}" fill="none" stroke="${color}"/><text x="${x+13}" y="${mid}" fill="${color}" font-weight="700" font-size="14" font-family="Segoe UI, Arial, sans-serif">${kind === "REF" ? "Ref" : kind}</text></g>`;
    }
    block=block.replace(/^<text (?![^>\n]*fill="white")[^\n]*\n/gm,"");
    if (name === "PIPELINE_REGISTRY") lines += `\n<text x="${x+13}" y="${y+162}" fill="#2563EB" font-size="12" font-family="Segoe UI, Arial, sans-serif">Engineering deployment evidence</text>`;
    block=block.replace(/<title>Open metadata documentation:/,lines+(lines?"\n":"")+"<title>Open metadata documentation:");
    return block;
  });
  const named=Object.keys(models);
  if(named.length!==16||found.size!==named.length)throw Error("Canonical model / visual layout changed. Review placements for "+named.filter(n=>!found.has(n)).join(", "));
  for(const row of routes){if(!found.has(row[0])||!found.has(row[1]))throw Error("Unknown relationship table");if(row[0]===row[1])throw Error("Self-referential 1-N connector would be misleading: "+row[0]);}
  // Every direct scalar key reference in this overview needs one connector.
  // Optional promotion provenance and nested references remain in the full schema.
  const edgeSet=new Set(routes.map(r=>[r[0],r[1]].sort().join("|")));
  for(const [name,model] of Object.entries(models)){
    for(const fk of (model.foreign_keys||[]).filter(field=>directKey(name,field))){
      const target=fk.referenced_table.replace(/^METADATA_/,"");
      // Same-table record references appear in the box's FK fields, not as cross-table connectors.
      if(target===name){
        if(!(model.primary_key||[]).includes(fk.referenced_field))throw Error("Invalid same-table record reference: "+name);
        continue;
      }
      if(!edgeSet.has([name,target].sort().join("|")))throw Error("Missing FK connector: "+name+" -> "+target);
    }
  }
  for (const [name, model] of Object.entries(models)) {
    if (!(model.catalogue_reference_fields || []).length) continue;
    if (JSON.stringify(model.catalogue_reference_fields) !== JSON.stringify(models.DATA_CATALOGUE.primary_key))
      throw Error("Catalogue parent reference differs from its unique asset key: " + name);
    if (!edgeSet.has([name, "DATA_CATALOGUE"].sort().join("|")))
      throw Error("Missing Catalogue parent connector: " + name);
  }
  // Ground every asset-reference connector in the canonical field groups.
  for (const [name, fields] of [
    ["PIPELINE_RUN", ["operations[].asset_workspace_id", "operations[].table_id", "operations[].asset_type"]],
    ["GUARDRAIL_RESULTS", ["asset_workspace_id", "table_id", "asset_type"]],
    ["DATA_LINEAGE", ["source_asset_workspace_id", "source_table_id", "source_asset_type", "target_asset_workspace_id", "target_table_id", "target_asset_type"]],
  ]) {
    if (JSON.stringify(models[name].asset_identity_fields) !== JSON.stringify(fields))
      throw Error("Catalogue asset reference changed; review connector: " + name);
    if (!edgeSet.has([name, "DATA_CATALOGUE"].sort().join("|")))
      throw Error("Missing Catalogue asset connector: " + name);
  }
  const badge=(x,y,label,color)=>{
    if(!label)return "";
    const str=esc(label);
    const halfWidth = label.length > 1 ? 19 : 13;
    return `<rect x="${x-halfWidth}" y="${y-11}" width="${halfWidth*2}" height="22" rx="6" fill="#FFFFFF" stroke="${color}" stroke-width="1.4"/><text x="${x}" y="${y+4.5}" text-anchor="middle" font-size="13" font-weight="700" font-family="Segoe UI, Arial, sans-serif" fill="${color}">${str}</text>`;
  };
  const direction=(a,b)=>{
    const dx=b[0]-a[0],dy=b[1]-a[1];
    const length=Math.hypot(dx,dy)||1;
    return [dx/length,dy/length];
  };
  const rendered=routes.map(r=>{
    const [from,to,card,kind,d,p0,p1,label]=r;
    const referenceFields = from === "DATA_CATALOGUE" ? models[to].catalogue_reference_fields : [];
    const referenceLabel = referenceFields?.length ? " through " + referenceFields.join(" + ") + " on new records" : "";
    const color=["logical", "reference"].includes(kind)?"#7C3AED":"#2563EB";
    // Explicit orientation follows the first and last path segments.
    const first=d.match(/^M(-?[\d.]+) (-?[\d.]+)([HV])(-?[\d.]+)/);
    const last=d.match(/([HV])(-?[\d.]+)$/);
    let start=[p0[0],p0[1]],end=[p1[0],p1[1]];
    if(first){const immediate=first[3]==="H"?[Number(first[4]),p0[1]]:[p0[0],Number(first[4])];let v=direction(p0,immediate);start=[p0[0]+v[0]*25,p0[1]+v[1]*25];}
    if(last){const horiz=last[1]==="H", target=boxes[to];
      const side=horiz?(end[0]<=target[0]?-1:1):(end[1]<=target[1]?-1:1);
      // Clamped badge offset stays outside the table, close to its connector.
      end=horiz?[end[0]+side*25,end[1]]:[end[0],end[1]+side*25];
    }
    if (from === "DATA_STEWARD" && to === "SENSITIVITY_FEEDBACK") { start[0] -= 20; end[0] += 20; }
    const [one,many]=card ? card.split("-") : ["", ""];
    const crossingBridge = to === "DATA_SAMPLE"
      ? '<path d="M1068 868Q1080 886 1092 868M1355 913Q1373 925 1355 937" fill="none" stroke="#EFF6FF" stroke-width="8"/>' : "";
    const relationshipLabel = from === "DATA_CATALOGUE" && to === "PIPELINE_RUN"
      ? '<text x="770" y="712" text-anchor="middle" font-size="12" font-family="Segoe UI, Arial, sans-serif" fill="#52627A">via</text><text x="770" y="727" text-anchor="middle" font-size="12" font-family="Segoe UI, Arial, sans-serif" fill="#52627A">operations</text>'
      : from === "DATA_CATALOGUE" && to === "DATA_CONTRACT"
      ? '<text x="203" y="337" font-size="13" font-family="Segoe UI, Arial, sans-serif" fill="#52627A">Catalogue asset</text>'
      : from === "DATA_CATALOGUE" && to === "DATA_LINEAGE"
      ? '<text x="793" y="1179" font-size="13" font-family="Segoe UI, Arial, sans-serif" fill="#52627A">Source / target</text>'
      : "";
    return `<g class="metadata-er-relationship" data-from="${from}" data-to="${to}" data-cardinality="${card}" data-kind="${kind}">\n<title>${esc(label + referenceLabel)} (${card ? esc(card) + "; " : ""}${kind === "nested" ? "nested asset participation; join by identity" : kind === "logical" ? "logical identity reference" : kind === "reference" ? "asset reference; join by physical identity" : kind === "optional" ? "optional physical asset reference" : "keyed reference; application-enforced"})</title>\n${crossingBridge}<path d="${d}" fill="none" stroke="${color}" stroke-width="${kind==="logical"?"1.9":"2.2"}" stroke-linecap="round" stroke-linejoin="round" ${kind === "reference" ? 'stroke-dasharray="1 6"' : ["logical", "nested", "optional"].includes(kind)?'stroke-dasharray="5 4"':""}/>\n${badge(start[0],start[1],one,color)}${badge(end[0],end[1],many,color)}${relationshipLabel}\n</g>`;
  }).join("\n");
  return prefix+`<g id="metadata-er-relationships" aria-label="Metadata table relationships">\n${rendered}\n</g>\n`+body;
}
const overview = fs.readFileSync(path.join(root, "docs/reference/metadata.md"), "utf8");
const openTag = '<script type="application/json" class="metadata-explorer-model">';
const start = overview.indexOf(openTag);
const end = start < 0 ? -1 : overview.indexOf("</script>", start);
const match = start < 0 || end < 0 ? null : [null, overview.slice(start + openTag.length, end).trim()];
if (!match) throw new Error("Missing canonical metadata model in generated overview. Regenerate metadata references first.");
const models = JSON.parse(match[1]);
// Git on Windows may check out SVG and Markdown as CRLF. Normalise both
// inputs and comparisons so line endings never look like a metadata change;
// the emitted artifact is consistently LF on every operating system.
const normaliseNewlines = value => value.replace(/\r\n?/g, "\n");
const layout = normaliseNewlines(
  fs.readFileSync(path.join(root, "docs/assets/fabricops-metadata-layout.svg"), "utf8")
);
const target = path.join(root, "docs/assets/fabricops-metadata-approved.svg");
const output = normaliseNewlines(renderMetadataSvg(layout, models));
if (process.argv.includes("--check")) {
  const committed = fs.existsSync(target)
    ? normaliseNewlines(fs.readFileSync(target, "utf8"))
    : null;
  if (committed !== output) {
    console.error("Generated metadata diagram drift. Run node scripts/generate_metadata_erd_svg.mjs, then commit the SVG.");
    process.exitCode = 1;
  }
} else {
  fs.writeFileSync(target, output);
  console.log("Generated " + path.relative(root, target));
}
