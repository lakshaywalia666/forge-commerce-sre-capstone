export type Page =
  | "overview"
  | "applications"
  | "servers"
  | "deployments"
  | "runbooks"
  | "settings";
export type Theme = "dark" | "light" | "system";
export type Status =
  | "healthy"
  | "degraded"
  | "deploying"
  | "ready"
  | "attention"
  | "queued"
  | "building"
  | "succeeded"
  | "failed";
export interface Application {
  id: string;
  name: string;
  description: string;
  runtime: string;
  environment: string;
  status: Status;
  version: string;
  cpu: number;
  memory_mb: number;
  replicas: number;
  updated_at: string;
}
export interface Server {
  id: string;
  name: string;
  role: string;
  arch: string;
  os: string;
  status: Status;
  cpu: number;
  memory_used_gb: number;
  memory_gb: number;
  disk_used_gb: number;
  disk_gb: number;
  workloads: number;
}
export interface LogEntry {
  at: string;
  level: string;
  message: string;
}
export interface Deployment {
  id: string;
  app_id: string;
  app_name: string;
  version: string;
  environment: string;
  status: Status;
  scenario: string;
  commit: string;
  message: string;
  created_at: string;
  duration_seconds: number;
  logs: LogEntry[];
}
export interface Activity {
  id: string;
  title: string;
  description: string;
  kind: string;
  at: string;
}
export interface TrafficPoint {
  at: string;
  requests: number;
  errors: number;
}
export interface Snapshot {
  mode: "demo";
  workspace: string;
  generated_at: string;
  started_at: string;
  applications: Application[];
  servers: Server[];
  deployments: Deployment[];
  activity: Activity[];
  traffic: TrafficPoint[];
}
export interface SimulationInput {
  app_id: string;
  version: string;
  environment: string;
  scenario: string;
}
