import { createHash } from "node:crypto";
import { cpSync, existsSync, mkdirSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import path from "node:path";
import { createRequire } from "node:module";
import { goBinary, root, run } from "./commerce-runtime.mjs";

// Artifacts and Go caches remain outside OneDrive source. No credentials enter
// the release. The timestamp/hash is an identifier, not a signed provenance.
async function main() {
  const staging = path.join(homedir(), ".cache", "forge-lab", "releases");
  mkdirSync(staging, { recursive: true, mode: 0o700 });
  const requireStorefront = createRequire(path.join(root, "apps/storefront/package.json"));
  const vite = path.join(path.dirname(requireStorefront.resolve("vite/package.json")), "bin/vite.js");
  // Use one unique draft; never overwrite a previous release's artifacts.
  const draft = path.join(staging, "draft-" + Date.now());
  mkdirSync(draft, { mode: 0o700 });
  const web = path.join(draft, "web");
  await run(process.execPath, [vite, "build", "--outDir", web], { cwd: path.join(root, "apps/storefront") });
  for (const name of ["commerce-api", "commerce-db"]) {
    await run(goBinary(), ["build", "-trimpath", "-o", path.join(draft, name), `./cmd/${name}`], {
      env: { ...process.env, GOOS: "linux", GOARCH: "arm64", CGO_ENABLED: "0" },
    });
  }
  const files = {};
  function walk(dir) {
    for (const entry of readdirSync(dir, { withFileTypes: true })) {
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) walk(full);
      else if (entry.isFile()) files[path.relative(draft, full).split(path.sep).join("/")] = createHash("sha256").update(readFileSync(full)).digest("hex");
      else throw new Error("Release contains a link or special file.");
    }
  }
  walk(draft);
  const sha256 = Object.fromEntries(Object.entries(files).sort(([a], [b]) => a.localeCompare(b, "en")));
  const digest = createHash("sha256").update(JSON.stringify(sha256)).digest("hex").slice(0, 12);
  const id = new Date().toISOString().replace(/[-:]/g, "").replace(/\.\d{3}/, "") + "-" + digest;
  const release = path.join(staging, id);
  if (existsSync(release)) throw new Error("Release already exists; retain it and rerun later.");
  writeFileSync(path.join(draft, "manifest.json"), JSON.stringify({ id, os: "linux", arch: "arm64", created_at: new Date().toISOString(), sha256 }, null, 2) + "\n");
  cpSync(draft, release, { recursive: true, errorOnExist: true, force: false });
  // Drafts are retained for diagnosis; no automatic artifact/data deletion.
  console.log(`\nARM64 release: ${release}\nUpload this directory to /srv/forge/incoming/, then run:\nsudo /opt/forge/bin/deploy ${id}`);
}
main().catch((error) => { console.error("Release: " + error.message); process.exitCode = 1; });
