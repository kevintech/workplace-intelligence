import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const scriptDir = path.dirname(fileURLToPath(import.meta.url));
const siteRoot = path.resolve(scriptDir, '..');
const generatedDir = path.join(siteRoot, 'src', 'content', 'generated');
const distDir = path.join(siteRoot, 'dist');

function copyIfExists(source, target) {
  if (!fs.existsSync(source)) return false;
  fs.mkdirSync(path.dirname(target), { recursive: true });
  fs.copyFileSync(source, target);
  return true;
}

if (!fs.existsSync(distDir)) {
  console.error('postbuild: dist/ does not exist; run astro build first.');
  process.exit(1);
}

// Copy per-company JSON payloads to /companies/<slug>.json
const companiesSource = path.join(generatedDir, 'companies');
const companiesTarget = path.join(distDir, 'companies');
if (fs.existsSync(companiesSource) && fs.statSync(companiesSource).isDirectory()) {
  fs.rmSync(companiesTarget, { recursive: true, force: true });
  fs.mkdirSync(companiesTarget, { recursive: true });
  for (const entry of fs.readdirSync(companiesSource, { withFileTypes: true })) {
    if (!entry.isFile() || !entry.name.endsWith('.json')) continue;
    fs.copyFileSync(
      path.join(companiesSource, entry.name),
      path.join(companiesTarget, entry.name),
    );
  }
}

// Copy site data files to /data/
const dataTarget = path.join(distDir, 'data');
fs.mkdirSync(dataTarget, { recursive: true });
copyIfExists(
  path.join(generatedDir, 'manifest.json'),
  path.join(dataTarget, 'manifest.json'),
);
for (const name of ['companies.index.json', 'industries.json', 'sources.json']) {
  copyIfExists(path.join(generatedDir, name), path.join(dataTarget, name));
}

// Build the Pagefind search index from the generated HTML.
const pagefindBin = path.join(siteRoot, 'node_modules', '.bin', 'pagefind');
if (!fs.existsSync(pagefindBin)) {
  console.error(`postbuild: Pagefind CLI not found at ${pagefindBin}. Run pnpm install.`);
  process.exit(1);
}
const result = spawnSync(pagefindBin, ['--site', distDir], {
  cwd: siteRoot,
  stdio: 'inherit',
});
if (result.error) {
  console.error('postbuild: failed to run Pagefind:', result.error);
  process.exit(1);
}
if (result.status !== 0) {
  console.error(`postbuild: Pagefind exited with status ${result.status ?? 'unknown'}.`);
  process.exit(result.status ?? 1);
}
