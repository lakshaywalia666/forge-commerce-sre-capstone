import { createRequire } from "node:module";
import net from "node:net";
import path from "node:path";
import { randomUUID } from "node:crypto";
import {
  baseURL,
  build,
  child,
  compose,
  configuration,
  initialize,
  root,
  startAPI,
  stopAPI,
  waitReady,
} from "./commerce-runtime.mjs";

async function freePort(port) {
  return new Promise((resolve) => {
    const server = net.createServer();
    server.once("error", () => resolve(false));
    server.listen(port, "127.0.0.1", () => server.close(() => resolve(true)));
  });
}

async function main() {
  if (!(await freePort(5174)))
    throw new Error(
      "Port 5174 is in use. Open the running storefront or stop it before launching another.",
    );
  const requireStorefront = createRequire(
    path.join(root, "apps/storefront/package.json"),
  );
  let vitePath;
  try {
    vitePath = path.join(
      path.dirname(requireStorefront.resolve("vite/package.json")),
      "bin/vite.js",
    );
  } catch {
    throw new Error(
      "Storefront dependencies are missing. Run pnpm install from the project root.",
    );
  }
  let api,
    web,
    stopping = false;
  const stop = async () => {
    if (stopping) return;
    stopping = true;
    await Promise.all([stopAPI(web), stopAPI(api)]);
  };
  try {
    if (await freePort(8081)) {
      const config = configuration();
      console.log("Starting PostgreSQL and the commerce API…");
      await compose(config, [
        "up",
        "-d",
        "--wait",
        "--wait-timeout",
        "90",
        "db",
      ]);
      const binaries = await build();
      await initialize(config, binaries);
      const instance = randomUUID();
      api = startAPI(config, binaries, instance);
      await waitReady(api, instance);
    } else {
      const health = await fetch(baseURL + "/healthz", {
        signal: AbortSignal.timeout(3000),
      });
      const value = await health.json();
      const ready = await fetch(baseURL + "/readyz", {
        signal: AbortSignal.timeout(3000),
      });
      if (!health.ok || value.service !== "forge-commerce" || !ready.ok)
        throw new Error(
          "An existing listener on 8081 is not a ready Forge commerce API. Restore it or stop it before launching.",
        );
      console.log(
        "Using the already running commerce API; this launcher will leave it running.",
      );
    }
    process.on("SIGINT", stop);
    process.on("SIGTERM", stop);
    web = child(
      process.execPath,
      [vitePath, "--host", "127.0.0.1", "--port", "5174", "--strictPort"],
      { cwd: path.join(root, "apps/storefront") },
    );
    console.log(
      "\nForge Supply: http://127.0.0.1:5174\nLive local inventory, synthetic goods, no payments.\nCtrl+C stops this launcher's processes. PostgreSQL data is preserved.\nRun scripts/commerce.cmd stop when you also want to stop PostgreSQL.\n",
    );
    const code = await Promise.race([
      web.finished,
      ...(api ? [api.finished] : []),
    ]);
    if (!stopping && code !== 0)
      throw new Error(
        "A storefront process stopped unexpectedly. Check the output above.",
      );
  } finally {
    await stop();
    process.off("SIGINT", stop);
    process.off("SIGTERM", stop);
  }
}
main().catch((error) => {
  console.error("Storefront: " + error.message);
  process.exitCode = 1;
});
