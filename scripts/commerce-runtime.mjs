import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import {
  existsSync,
  mkdirSync,
  readFileSync,
  readdirSync,
  writeFileSync,
} from "node:fs";
import { homedir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const root = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  "..",
);
export const cache = path.join(homedir(), ".cache", "forge-lab", "commerce");
export const baseURL = "http://127.0.0.1:8081";
export const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

export function configuration() {
  mkdirSync(cache, { recursive: true, mode: 0o700 });
  const credentialsPath = path.join(cache, "credentials.json");
  if (!existsSync(credentialsPath)) {
    try {
      writeFileSync(
        credentialsPath,
        JSON.stringify({
          owner: randomBytes(32).toString("hex"),
          app: randomBytes(32).toString("hex"),
        }) + "\n",
        { flag: "wx", mode: 0o600 },
      );
    } catch (error) {
      if (error.code !== "EEXIST") throw error;
    }
  }
  const credentials = JSON.parse(readFileSync(credentialsPath, "utf8"));
  if (
    !/^[a-f0-9]{64}$/.test(credentials.owner) ||
    !/^[a-f0-9]{64}$/.test(credentials.app)
  ) {
    throw new Error(
      "Local commerce credentials are invalid. Preserve the database volume and recover its matching credentials.",
    );
  }
  const envPath = path.join(cache, "compose.env");
  writeFileSync(envPath, `POSTGRES_PASSWORD=${credentials.owner}\n`, {
    mode: 0o600,
  });
  const url = (user, password) =>
    `postgresql://${user}:${password}@127.0.0.1:55432/forge_commerce?sslmode=disable`;
  return {
    envPath,
    adminURL: url("forge_owner", credentials.owner),
    appURL: url("forge_app", credentials.app),
    appPassword: credentials.app,
  };
}

export function goBinary() {
  if (process.env.FORGE_GO_BINARY) return process.env.FORGE_GO_BINARY;
  if (process.platform === "win32") {
    const tools = path.join(homedir(), ".cache", "forge-tools");
    if (existsSync(tools)) {
      const candidate = readdirSync(tools)
        .filter((name) => /^go\d+\.\d+\.\d+$/.test(name))
        .sort((a, b) => b.localeCompare(a, undefined, { numeric: true }))
        .map((name) => path.join(tools, name, "go", "bin", "go.exe"))
        .find(existsSync);
      if (candidate) return candidate;
    }
  }
  return "go";
}

export function child(command, args, options = {}) {
  const processChild = spawn(command, args, {
    cwd: root,
    stdio: "inherit",
    windowsHide: true,
    ...options,
  });
  // Attach handlers immediately, including for long-lived API processes.
  processChild.finished = new Promise((resolve) => {
    processChild.once("error", () => resolve(1));
    processChild.once("exit", (code) => resolve(code ?? 1));
  });
  return processChild;
}
export async function run(command, args, options = {}) {
  const code = await child(command, args, options).finished;
  if (code !== 0)
    throw new Error(
      `${path.basename(command)} failed (exit ${code}). Check the output above.`,
    );
}

function dockerPath(file) {
  if (process.platform !== "win32") return file;
  const normalized = path.resolve(file).replaceAll("\\", "/");
  const match = /^([A-Za-z]):\/(.*)$/.exec(normalized);
  if (!match)
    throw new Error(
      "The WSL launcher requires project and cache files on a local Windows drive.",
    );
  return `/mnt/${match[1].toLowerCase()}/${match[2]}`;
}
export async function compose(config, args) {
  const command = process.platform === "win32" ? "wsl.exe" : "docker";
  const prefix =
    process.platform === "win32"
      ? ["-d", process.env.FORGE_WSL_DISTRO || "Ubuntu", "--", "docker"]
      : [];
  await run(command, [
    ...prefix,
    "compose",
    "--env-file",
    dockerPath(config.envPath),
    "-p",
    "forge-commerce",
    "-f",
    dockerPath(path.join(root, "deploy/commerce/compose.yaml")),
    ...args,
  ]);
}
export async function build() {
  const binaries = {};
  for (const name of ["commerce-db", "commerce-api"]) {
    binaries[name] = path.join(
      cache,
      name + (process.platform === "win32" ? ".exe" : ""),
    );
    await run(goBinary(), ["build", "-o", binaries[name], `./cmd/${name}`]);
  }
  return binaries;
}
export async function initialize(config, binaries) {
  await run(binaries["commerce-db"], [], {
    env: {
      ...process.env,
      COMMERCE_ADMIN_DATABASE_URL: config.adminURL,
      COMMERCE_APP_PASSWORD: config.appPassword,
    },
  });
}
export function startAPI(config, binaries, instanceID) {
  // The API receives only the restricted runtime connection.
  const env = {
    ...process.env,
    COMMERCE_DATABASE_URL: config.appURL,
    COMMERCE_INSTANCE_ID: instanceID,
  };
  delete env.COMMERCE_ADMIN_DATABASE_URL;
  delete env.COMMERCE_TEST_ADMIN_DATABASE_URL;
  delete env.COMMERCE_APP_PASSWORD;
  return child(binaries["commerce-api"], [], { env });
}
export async function stopAPI(processChild) {
  if (!processChild || processChild.exitCode !== null) return;
  processChild.kill("SIGTERM");
  await Promise.race([processChild.finished, delay(6000)]);
  if (processChild.exitCode === null) {
    processChild.kill("SIGKILL");
    await processChild.finished;
  }
}
export async function waitReady(processChild, instanceID) {
  for (let attempt = 0; attempt < 80; attempt++) {
    if (processChild.exitCode !== null)
      throw new Error("Commerce API exited before becoming ready.");
    try {
      const response = await fetch(baseURL + "/readyz", {
        signal: AbortSignal.timeout(1000),
      });
      const body = await response.json();
      if (response.ok && body.instance_id === instanceID) return;
    } catch {
      /* Startup can take a moment. */
    }
    await delay(250);
  }
  throw new Error("Commerce API did not become ready on 127.0.0.1:8081.");
}
