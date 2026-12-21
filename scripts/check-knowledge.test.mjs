// Checks the knowledge-link checker on a throwaway tree: node scripts/check-knowledge.test.mjs
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { copyFileSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const root = mkdtempSync(join(tmpdir(), 'skoda-mate-knowledge-'));
try {
  const dir = join(root, 'docs/knowledge');
  mkdirSync(dir, { recursive: true });
  mkdirSync(join(root, 'scripts'));
  const check = join(root, 'scripts/check-knowledge.mjs');
  copyFileSync(new URL('./check-knowledge.mjs', import.meta.url), check);
  const run = () => spawnSync(process.execPath, [check], { encoding: 'utf8' });
  const entry = join(root, 'AGENTS.md');

  writeFileSync(entry, '[Data](docs/knowledge/data.md#secrets)');
  writeFileSync(join(dir, 'data.md'), '## Secrets\n[Backend](backend.md)\n`[example](missing.md)`\n<!-- [commented](missing.md) -->');
  writeFileSync(join(dir, 'backend.md'), '[Data](data.md)\n[Local](#local)\n## Local\n[Web](https://example.org)');
  const ok = run();
  assert.equal(ok.status, 0, ok.stderr);

  writeFileSync(entry, '[Missing](gone.md)\n[Missing section](#gone)\n```md\n# Gone\n```');
  const broken = run();
  assert.equal(broken.status, 1);
  assert.match(broken.stderr, /gone\.md .*missing/);
  assert.match(broken.stderr, /#gone .*missing heading/);
  assert.match(broken.stderr, /data\.md .*unreachable/);
  assert.match(broken.stderr, /backend\.md .*unreachable/);

  writeFileSync(entry, '[Data](docs/knowledge/data.md#secrets)');
  writeFileSync(join(dir, 'backend.md'), '[Bad anchor](data.md#bad%)\n');
  const malformed = run();
  assert.equal(malformed.status, 1);
  assert.match(malformed.stderr, /data\.md#bad% \(malformed percent-encoding\)/);

  console.log('check-knowledge: OK');
} finally {
  rmSync(root, { recursive: true, force: true });
}
