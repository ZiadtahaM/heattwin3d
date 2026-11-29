// Validate every .glb below a directory with the Khronos glTF validator.
//
// Install the validator OUTSIDE this repository, e.g.:
//   mkdir -p /tmp/xv && cd /tmp/xv && npm init -y && npm i gltf-validator 3d-tiles-validator
// Run (from /tmp/xv so that node resolves the package):
//   cp <repo>/tools/validate.mjs /tmp/xv/ && node /tmp/xv/validate.mjs <repo>/out
// Optional 3D Tiles validation (tileset.json + content incl. EXT_structural_metadata):
//   npx 3d-tiles-validator --tilesetFile <repo>/out/envelopes/tileset.json
import fs from 'fs';
import path from 'path';
import validator from 'gltf-validator';

function* walk(dir) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) yield* walk(p);
    else if (p.endsWith('.glb')) yield p;
  }
}

let errors = 0;
for (const f of walk(process.argv[2] || 'out')) {
  const r = await validator.validateBytes(new Uint8Array(fs.readFileSync(f)), { maxIssues: 500 });
  const i = r.issues;
  errors += i.numErrors;
  console.log(`${f}: errors=${i.numErrors} warnings=${i.numWarnings} infos=${i.numInfos} hints=${i.numHints}`);
  for (const m of i.messages) if (m.severity <= 1) console.log(`  [${m.severity === 0 ? 'ERROR' : 'WARN'}] ${m.code} ${m.pointer || ''} ${m.message}`);
}
process.exit(errors ? 1 : 0);
