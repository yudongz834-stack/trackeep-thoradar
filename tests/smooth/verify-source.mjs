import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFile } from 'node:fs/promises';

const read = path => readFile(new URL(path, new URL('../../', import.meta.url)));
const manifest = JSON.parse(await read('data/v2/manifest.json'));
const boot = JSON.parse(await read('data/v2/boot.json'));
assert.deepEqual(boot.manifest, manifest);
const ids = new Set();
for (const [name, info] of Object.entries(manifest.index_shards)) {
  const bytes = await read(info.path);
  assert.equal(createHash('sha256').update(bytes).digest('hex'), info.sha256);
  const index = JSON.parse(bytes);
  assert.equal(index.range, name);
  assert.equal(info.count, index.papers.length);
  for (const row of index.papers) {
    assert.equal(ids.has(row.id), false);
    ids.add(row.id);
  }
  if (name === '1d') assert.deepEqual(index.papers, boot.papers);
}
assert.equal(ids.size, manifest.total_papers);
console.log(JSON.stringify({ total_papers: ids.size, release_id: manifest.release_id }));
