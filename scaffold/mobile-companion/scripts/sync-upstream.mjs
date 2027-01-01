#!/usr/bin/env node
/**
 * Sync or verify vendored upstream Trollie/Genie visual modules between
 * Troll OS (HexGenieOS) and this standalone trollie-mobile repo.
 *
 * Usage:
 *   node scripts/sync-upstream.mjs --check   # Verify drift against upstream
 *   node scripts/sync-upstream.mjs --pull    # Pull latest upstream into src/engine/upstream
 */
import { createHash } from 'node:crypto';
import { copyFileSync, existsSync, readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';

const UPSTREAM_GENIE = resolve(
  process.env.TROLL_OS_ROOT || 'C:/hive-work/hx-all-join-1229',
  'scaffold/interface/genesis',
);
const DEST = resolve(import.meta.dirname, '../src/engine/upstream');

const MAP = [
  ['genie/body.mjs', 'body.mjs'],
  ['genie/morph3d.mjs', 'morph3d.mjs'],
  ['genie/model3d-sampler.mjs', 'model3d-sampler.mjs'],
  ['genie/faces.mjs', 'faces.mjs'],
  ['genie/wisp.mjs', 'wisp.mjs'],
  ['genie/pantheon-styles.mjs', 'pantheon-styles.mjs'],
  ['genie/pantheon-world.mjs', 'pantheon-world.mjs'],
  ['genie/style-ripple.mjs', 'style-ripple.mjs'],
  ['genie/state.mjs', 'state.mjs'],
  ['genie/repertoire-3d.json', 'repertoire-3d.json'],
  ['genie-forms.json', 'genie-forms.json'],
  ['phone-forms.json', 'phone-forms.json'],
  ['shapes.json', 'shapes.json'],
];

const sha = (p) => createHash('sha256').update(readFileSync(p)).digest('hex').slice(0, 12);
const pull = process.argv.includes('--pull');
let drifted = 0;

if (!existsSync(UPSTREAM_GENIE)) {
  if (process.argv.includes('--allow-missing')) {
    console.log(`Upstream path not found (${UPSTREAM_GENIE}); skipped via --allow-missing.`);
    process.exit(0);
  }
  console.error(`Upstream path not found (${UPSTREAM_GENIE}); set TROLL_OS_ROOT or pass --allow-missing.`);
  process.exit(1);
}

for (const [srcRel, dstRel] of MAP) {
  const src = join(UPSTREAM_GENIE, srcRel);
  const dst = join(DEST, dstRel);
  if (!existsSync(src)) {
    console.warn(`MISSING upstream: ${src}`);
    continue;
  }
  if (pull) {
    copyFileSync(src, dst);
    console.log(`PULLED  ${dstRel} (${sha(dst)})`);
  } else {
    const ok = existsSync(dst) && sha(src) === sha(dst);
    if (!ok) {
      drifted++;
      console.log(`DRIFT   ${dstRel}: local=${existsSync(dst) ? sha(dst) : 'missing'} upstream=${sha(src)}`);
    } else {
      console.log(`OK      ${dstRel} (${sha(dst)})`);
    }
  }
}

if (!pull && drifted > 0) {
  console.error(`${drifted} file(s) drifted from upstream. Run with --pull to refresh.`);
  process.exit(1);
}
