import { spawn, spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync, mkdirSync, readdirSync } from 'node:fs';
import { createRequire } from 'node:module';
import { homedir, tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const requireWeb = createRequire(path.join(root, 'apps/web/package.json'));
let go = process.env.FORGE_GO_BINARY || 'go';
if (!process.env.FORGE_GO_BINARY && process.platform === 'win32') {
  const tools = path.join(homedir(), '.cache', 'forge-tools');
  if (existsSync(tools)) {
    const candidate = readdirSync(tools).filter(name => /^go\d+\.\d+\.\d+$/.test(name))
      .sort((a, b) => b.localeCompare(a, undefined, { numeric: true }))
      .map(name => path.join(tools, name, 'go', 'bin', 'go.exe')).find(existsSync);
    if (candidate) go = candidate;
  }
}
const cache = path.join(tmpdir(), `forge-lab-${createHash('sha256').update(root).digest('hex').slice(0, 10)}`);
mkdirSync(cache, { recursive: true });
const binary = path.join(cache, process.platform === 'win32' ? 'forge-api.exe' : 'forge-api');
console.log('Building the local Go API…');
const build = spawnSync(go, ['build', '-o', binary, './cmd/forge-api'], { cwd: root, stdio: 'inherit', windowsHide: true });
if (build.error || build.status !== 0) {
  console.error('Go build failed. Install Go 1.26+ or set FORGE_GO_BINARY to its executable.');
  if (build.error) console.error(build.error.message);
  process.exit(1);
}
let vite;
try { vite = path.join(path.dirname(requireWeb.resolve('vite/package.json')), 'bin/vite.js'); }
catch { console.error('Web dependencies are missing. Run pnpm install from the project root.'); process.exit(1); }
const children = [];
let stopping = false;
function stop(code = 0) {
  if (stopping) return;
  stopping = true;
  for (const child of children) if (child.exitCode === null) child.kill('SIGTERM');
  setTimeout(() => process.exit(code), 500);
}
for (const [command, args, cwd] of [
  [binary, [], root],
  [process.execPath, [vite, '--host', '127.0.0.1', '--port', '5173', '--strictPort'], path.join(root, 'apps/web')],
]) {
  const child = spawn(command, args, { cwd, stdio: 'inherit', windowsHide: true });
  children.push(child);
  child.on('error', error => { console.error(error.message); stop(1); });
  child.on('exit', code => { if (!stopping) stop(code ?? 1); });
}
process.on('SIGINT', () => stop());
process.on('SIGTERM', () => stop());
console.log('\nForge dashboard: http://127.0.0.1:5173');
console.log('Health API:      http://127.0.0.1:8080/healthz');
console.log('Demo mode: sample inventory and session-only simulations. Press Ctrl+C to stop.\n');
