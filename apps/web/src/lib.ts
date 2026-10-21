import type {
  Application,
  Deployment,
  Snapshot,
  SimulationInput,
  Status,
} from "./types";

export const pageTitles = {
  overview: "Overview",
  applications: "Applications",
  servers: "Servers",
  deployments: "Deployments",
  runbooks: "Lab guide",
  settings: "Settings",
};
export function relativeTime(value: string, now = Date.now()): string {
  const seconds = Math.max(0, Math.floor((now - Date.parse(value)) / 1000));
  if (seconds < 60) return "just now";
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`;
  return `${Math.floor(seconds / 86400)}d ago`;
}
export function statusTone(
  status: string,
): "good" | "warn" | "bad" | "info" | "neutral" {
  if (["healthy", "ready", "succeeded"].includes(status)) return "good";
  if (["degraded", "attention", "warning"].includes(status)) return "warn";
  if (status === "failed") return "bad";
  if (["building", "deploying", "queued"].includes(status)) return "info";
  return "neutral";
}
export function statusLabel(status: Status) {
  return status === "attention"
    ? "Needs attention"
    : status.charAt(0).toUpperCase() + status.slice(1);
}
export function filterApplications(
  apps: Application[],
  query: string,
  environment: string,
  status: string,
) {
  const needle = query.trim().toLowerCase();
  return apps.filter(
    (app) =>
      `${app.name} ${app.description} ${app.runtime}`
        .toLowerCase()
        .includes(needle) &&
      (environment === "all" || app.environment === environment) &&
      (status === "all" || app.status === status),
  );
}
export function filterDeployments(
  items: Deployment[],
  query: string,
  status: string,
) {
  const needle = query.trim().toLowerCase();
  return items.filter(
    (item) =>
      `${item.app_name} ${item.version} ${item.commit} ${item.message}`
        .toLowerCase()
        .includes(needle) &&
      (status === "all" || item.status === status),
  );
}
export function successRate(items: Deployment[]) {
  const finished = items.filter((item) =>
    ["succeeded", "failed"].includes(item.status),
  );
  return finished.length
    ? Math.round(
        (finished.filter((item) => item.status === "succeeded").length /
          finished.length) *
          100,
      )
    : null;
}
export async function loadSnapshot(signal?: AbortSignal): Promise<Snapshot> {
  const response = await fetch("/api/v1/snapshot", {
    signal,
    cache: "no-store",
  });
  if (!response.ok) throw new Error(`The API returned ${response.status}.`);
  const data: unknown = await response.json();
  if (
    !data ||
    typeof data !== "object" ||
    !("mode" in data) ||
    data.mode !== "demo" ||
    !("applications" in data) ||
    !Array.isArray(data.applications) ||
    !("servers" in data) ||
    !Array.isArray(data.servers) ||
    !("deployments" in data) ||
    !Array.isArray(data.deployments)
  )
    throw new Error("The API returned an unsupported snapshot.");
  return data as Snapshot;
}
export async function startSimulation(
  input: SimulationInput,
  key: string,
): Promise<Deployment> {
  const response = await fetch("/api/v1/simulations", {
    method: "POST",
    headers: { "Content-Type": "application/json", "Idempotency-Key": key },
    body: JSON.stringify(input),
    signal: AbortSignal.timeout(10000),
  });
  const body = await response.json();
  if (!response.ok)
    throw new Error(
      body.error?.message || `The request failed (${response.status}).`,
    );
  return body as Deployment;
}
