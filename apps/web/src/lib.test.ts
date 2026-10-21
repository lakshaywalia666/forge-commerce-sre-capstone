import { describe, expect, it } from "vitest";
import {
  filterApplications,
  filterDeployments,
  relativeTime,
  successRate,
} from "./lib";
import type { Application, Deployment } from "./types";

const apps = [
  {
    id: "api",
    name: "commerce-api",
    description: "Orders",
    runtime: "Go",
    environment: "production",
    status: "healthy",
  },
  {
    id: "web",
    name: "forge-web",
    description: "Dashboard",
    runtime: "React",
    environment: "staging",
    status: "degraded",
  },
] as Application[];
const deployments = [
  {
    app_name: "commerce-api",
    version: "v1.0.0",
    commit: "abc123",
    message: "Fix orders",
    status: "succeeded",
  },
  {
    app_name: "forge-web",
    version: "v0.2.0",
    commit: "def456",
    message: "New dashboard",
    status: "failed",
  },
  {
    app_name: "commerce-api",
    version: "v1.1.0",
    commit: "ghi789",
    message: "New rollout",
    status: "deploying",
  },
] as Deployment[];

describe("workspace filters", () => {
  it("combines case-insensitive search with environment and status", () => {
    expect(
      filterApplications(apps, " GO ", "production", "healthy").map(
        (app) => app.id,
      ),
    ).toEqual(["api"]);
    expect(filterApplications(apps, "dashboard", "production", "all")).toEqual(
      [],
    );
    expect(
      filterApplications(apps, "", "staging", "degraded").map((app) => app.id),
    ).toEqual(["web"]);
  });
  it("finds releases by commit and combines status filters", () => {
    expect(filterDeployments(deployments, "DEF456", "failed")).toHaveLength(1);
    expect(filterDeployments(deployments, "v1.", "failed")).toHaveLength(0);
  });
});
describe("release summaries", () => {
  it("excludes unfinished runs from success rate and avoids a misleading zero", () => {
    expect(successRate(deployments)).toBe(50);
    expect(successRate([deployments[2]])).toBeNull();
  });
  it("formats elapsed times without showing future timestamps as negative", () => {
    const now = Date.parse("2026-10-20T12:00:00Z");
    expect(relativeTime("2026-10-20T11:58:00Z", now)).toBe("2m ago");
    expect(relativeTime("2026-10-20T13:00:00Z", now)).toBe("just now");
  });
});
