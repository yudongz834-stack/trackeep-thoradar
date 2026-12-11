import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../../', import.meta.url));
const python = process.env.THORADAR_PYTHON || 'python3';
const result = spawnSync(python, ['-B', '-m', 'pytest', '-p', 'no:cacheprovider',
  'tests/test_publish_oss.py', '-q'], { cwd: root, stdio: 'inherit' });
if (result.error) throw result.error;
process.exitCode = result.status ?? 1;
