import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  ArrowRight,
  ArrowUpRight,
  BookOpen,
  Box,
  Check,
  CheckCircle2,
  ChevronRight,
  CircleAlert,
  Clock3,
  Cpu,
  ExternalLink,
  GitBranch,
  Layers3,
  LayoutDashboard,
  Menu,
  Monitor,
  Moon,
  Plus,
  RefreshCw,
  Rocket,
  Search,
  Server as ServerIcon,
  Settings,
  ShieldCheck,
  Sun,
  Terminal,
  X,
  type LucideIcon,
} from "lucide-react";
import {
  AppIcon,
  ChecklistItem,
  CopyButton,
  Dialog,
  EmptyState,
  InlineLink,
  Notice,
  PanelTitle,
  Spinner,
  StatusBadge,
} from "./components";
import { useLab, useTheme } from "./hooks";
import {
  filterApplications,
  filterDeployments,
  pageTitles,
  relativeTime,
  startSimulation,
  statusTone,
  successRate,
} from "./lib";
import type {
  Application,
  Deployment,
  Page,
  Server,
  SimulationInput,
  Snapshot,
  Theme,
  TrafficPoint,
} from "./types";

const navigation: { id: Page; icon: LucideIcon }[] = [
  { id: "overview", icon: LayoutDashboard },
  { id: "applications", icon: Box },
  { id: "servers", icon: ServerIcon },
  { id: "deployments", icon: Rocket },
];
const pages = Object.keys(pageTitles) as Page[];
function currentPage(): Page {
  const hash = location.hash.slice(1);
  return pages.includes(hash as Page) ? (hash as Page) : "overview";
}
type Overlay =
  | { kind: "search" }
  | { kind: "deploy"; appId?: string }
  | { kind: "application"; id: string }
  | { kind: "deployment"; id: string }
  | { kind: "server"; id: string }
  | null;

export default function App() {
  const { snapshot, connection, refreshing, refresh } = useLab();
  const { theme, setTheme } = useTheme();
  const [page, setPage] = useState<Page>(currentPage);
  const [overlay, setOverlay] = useState<Overlay>(null);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [toast, setToast] = useState("");
  const navigate = (next: Page) => {
    location.hash = next;
    setPage(next);
    setMobileOpen(false);
    setOverlay(null);
  };
  useEffect(() => {
    const sync = () => setPage(currentPage());
    window.addEventListener("hashchange", sync);
    return () => window.removeEventListener("hashchange", sync);
  }, []);
  useEffect(() => {
    document.title = `Forge — ${pageTitles[page]}`;
  }, [page]);
  useEffect(() => {
    const keyboard = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setOverlay((value) =>
          value?.kind === "search" ? null : { kind: "search" },
        );
      }
    };
    document.addEventListener("keydown", keyboard);
    return () => document.removeEventListener("keydown", keyboard);
  }, []);
  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(""), 5000);
    return () => clearTimeout(timer);
  }, [toast]);
  const newDeployment = (appId?: string) =>
    setOverlay({ kind: "deploy", appId });
  const online = connection === "online";

  return (
    <>
      <a
        href="#main-content"
        className="skip-link"
        onClick={(event) => {
          event.preventDefault();
          document.getElementById("main-content")?.focus();
        }}
      >
        Skip to content
      </a>
      {mobileOpen && (
        <div className="sidebar-scrim" onClick={() => setMobileOpen(false)} />
      )}
      <aside
        id="main-navigation"
        className={`sidebar ${mobileOpen ? "open" : ""}`}
        aria-label="Main navigation"
      >
        <button
          className="brand"
          onClick={() => navigate("overview")}
          aria-label="Forge overview"
        >
          <span className="brand-mark">
            F<span />
          </span>
          <span>
            forge<span className="brand-period">.</span>
          </span>
          <span className="lab-wordmark">LAB</span>
        </button>
        <div className="workspace">
          <span className="workspace-avatar">
            <Layers3 size={17} />
          </span>
          <div>
            <strong>Forge lab</strong>
            <small>Personal workspace</small>
          </div>
          <span className="workspace-dot" title="Demo workspace" />
        </div>
        <div className="nav-label">WORKSPACE</div>
        <nav>
          {navigation.map((item) => (
            <button
              key={item.id}
              className={`nav-item ${page === item.id ? "active" : ""}`}
              aria-current={page === item.id ? "page" : undefined}
              onClick={() => navigate(item.id)}
            >
              <item.icon size={18} strokeWidth={1.7} />
              <span>{pageTitles[item.id]}</span>
              {item.id === "applications" && snapshot && (
                <span className="nav-count">
                  {snapshot.applications.length}
                </span>
              )}
              {item.id === "servers" && (
                <span className="nav-count">
                  {snapshot?.servers.length ?? "—"}
                </span>
              )}
            </button>
          ))}
        </nav>
        <div className="sidebar-divider" />
        <div className="nav-label">LEARN & CONFIGURE</div>
        <nav>
          <button
            className={`nav-item ${page === "runbooks" ? "active" : ""}`}
            onClick={() => navigate("runbooks")}
            aria-current={page === "runbooks" ? "page" : undefined}
          >
            <BookOpen size={18} strokeWidth={1.7} />
            <span>Lab guide</span>
            <span className="tiny-tag">M0</span>
          </button>
          <button
            className={`nav-item ${page === "settings" ? "active" : ""}`}
            onClick={() => navigate("settings")}
            aria-current={page === "settings" ? "page" : undefined}
          >
            <Settings size={18} strokeWidth={1.7} />
            <span>Settings</span>
          </button>
        </nav>
        <div className="sidebar-bottom">
          <div className="learning-card">
            <span className="eyebrow">YOUR NEXT MILESTONE</span>
            <div className="learning-title">
              <span className="milestone-number">01</span>
              <strong>Connect your first server</strong>
            </div>
            <p>Your infrastructure journey starts with one Linux machine.</p>
            <button onClick={() => navigate("runbooks")}>
              Open lab guide <ArrowUpRight size={15} />
            </button>
          </div>
          <div className="sidebar-footer">
            <span className="mini-logo">F</span>
            <span>Built to learn. Made to last.</span>
            <span className="version">v0.1</span>
          </div>
        </div>
      </aside>

      <div className="app-shell">
        <header className="topbar">
          <div className="breadcrumbs">
            <button
              className="icon-button mobile-menu"
              aria-label="Open navigation"
              aria-expanded={mobileOpen}
              aria-controls="main-navigation"
              onClick={() => setMobileOpen(true)}
            >
              <Menu size={20} />
            </button>
            <Layers3 size={16} />
            <span className="breadcrumb-workspace">Workspace</span>
            <ChevronRight size={13} />
            <span>Forge lab</span>
            <ChevronRight size={13} />
            <strong>{pageTitles[page]}</strong>
          </div>
          <div className="topbar-actions">
            <button
              className="search-trigger"
              aria-label="Search your lab"
              onClick={() => setOverlay({ kind: "search" })}
            >
              <Search size={16} />
              <span>Search your lab…</span>
              <kbd>Ctrl K</kbd>
            </button>
            <span className="topbar-separator" />
            <button
              className="icon-button theme-toggle"
              aria-label={
                theme === "dark"
                  ? "Switch to light theme"
                  : "Switch to dark theme"
              }
              title="Toggle theme"
              onClick={() =>
                setTheme(
                  document.documentElement.dataset.theme === "dark"
                    ? "light"
                    : "dark",
                )
              }
            >
              {document.documentElement.dataset.theme === "light" ? (
                <Moon size={18} />
              ) : (
                <Sun size={18} />
              )}
            </button>
            <button
              className="avatar"
              onClick={() => navigate("settings")}
              aria-label="Open workspace settings"
            >
              LW
            </button>
          </div>
        </header>

        <main id="main-content" tabIndex={-1}>
          <div className="demo-banner">
            <span className="demo-label">
              <span />
              DEMO WORKSPACE
            </span>
            <p>Explore with sample data. Your machines aren’t connected yet.</p>
            <button onClick={() => navigate("runbooks")}>
              Set up your lab <ArrowRight size={14} />
            </button>
          </div>
          {connection === "offline" && (
            <div className="connection-banner" role="alert">
              <CircleAlert size={17} />
              <span>
                Go API is unavailable.
                {snapshot
                  ? " Showing the last received demo snapshot; actions are paused."
                  : " Start the API to load the workspace."}
              </span>
              <button onClick={() => void refresh()}>Retry connection</button>
            </div>
          )}
          <div className="page-heading">
            <div>
              <div className="page-eyebrow">
                <span className="small-square" />
                YOUR PRIVATE APPLICATION PLATFORM
              </div>
              <h1>{page === "overview" ? "Lab overview" : pageTitles[page]}</h1>
              <p>
                {
                  {
                    overview: "A clear view of everything you’re building.",
                    applications:
                      "Your services, their health, and what’s running where.",
                    servers:
                      "The machines behind your platform. All sample infrastructure for now.",
                    deployments:
                      "Every release, from the first check to the final outcome.",
                    runbooks:
                      "Build deliberately. Break safely. Understand every layer.",
                    settings: "Make this workspace feel like yours.",
                  }[page]
                }
              </p>
            </div>
            <div className="page-actions">
              {page === "overview" && (
                <button
                  className="button secondary refresh-button"
                  onClick={() => void refresh()}
                  disabled={refreshing}
                >
                  <RefreshCw size={15} className={refreshing ? "spin" : ""} />
                  Refresh
                </button>
              )}
              {["overview", "applications", "deployments"].includes(page) && (
                <button
                  className="button primary"
                  disabled={!online || !snapshot}
                  onClick={() => newDeployment()}
                >
                  <Plus size={17} />
                  New deployment
                </button>
              )}
              {page === "servers" && (
                <button
                  className="button primary"
                  onClick={() => navigate("runbooks")}
                >
                  <BookOpen size={16} />
                  Enrollment guide
                </button>
              )}
            </div>
          </div>

          {!snapshot && !["runbooks", "settings"].includes(page) ? (
            <div className="loading-workspace">
              {connection === "connecting" ? (
                <>
                  <Spinner />
                  <h2>Connecting to your control plane</h2>
                  <p>Loading the local Go API…</p>
                </>
              ) : (
                <>
                  <Terminal size={28} />
                  <h2>Your control plane is offline</h2>
                  <p>
                    Run the development launcher to start the API and dashboard
                    together.
                  </p>
                  <code>.\scripts\dev.ps1</code>
                  <button
                    className="button secondary"
                    onClick={() => void refresh()}
                  >
                    Try again
                  </button>
                </>
              )}
            </div>
          ) : (
            <>
              {page === "overview" && snapshot && (
                <Overview
                  data={snapshot}
                  navigate={navigate}
                  openApp={(id) => setOverlay({ kind: "application", id })}
                  openDeployment={(id) =>
                    setOverlay({ kind: "deployment", id })
                  }
                />
              )}
              {page === "applications" && snapshot && (
                <Applications
                  data={snapshot}
                  openApp={(id) => setOverlay({ kind: "application", id })}
                />
              )}
              {page === "servers" && snapshot && (
                <Servers
                  data={snapshot}
                  openServer={(id) => setOverlay({ kind: "server", id })}
                />
              )}
              {page === "deployments" && snapshot && (
                <Deployments
                  data={snapshot}
                  openDeployment={(id) =>
                    setOverlay({ kind: "deployment", id })
                  }
                />
              )}
              {page === "runbooks" && <LabGuide />}
              {page === "settings" && (
                <SettingsPage
                  theme={theme}
                  setTheme={setTheme}
                  online={online}
                />
              )}
            </>
          )}
          <footer className="page-footer">
            <span>
              <span className={`connection-dot ${online ? "online" : ""}`} />
              Go API{" "}
              {connection === "online"
                ? "connected"
                : connection === "connecting"
                  ? "connecting"
                  : "offline"}
            </span>
            <span>
              Sample infrastructure ·{" "}
              {snapshot
                ? `Updated ${new Date(snapshot.generated_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}`
                : "Waiting for data"}
              <span className="footer-divider">/</span>Forge Lab v0.1.0
            </span>
          </footer>
        </main>
      </div>

      {overlay?.kind === "search" && (
        <CommandPalette
          data={snapshot}
          onClose={() => setOverlay(null)}
          navigate={navigate}
          openApp={(id) => setOverlay({ kind: "application", id })}
        />
      )}
      {overlay?.kind === "deploy" && snapshot && (
        <DeploymentForm
          apps={snapshot.applications}
          initialApp={overlay.appId}
          online={online}
          onClose={() => setOverlay(null)}
          onCreated={async (deployment) => {
            await refresh(true);
            setOverlay({ kind: "deployment", id: deployment.id });
            setToast("Demo simulation started. No infrastructure was changed.");
          }}
        />
      )}
      {overlay?.kind === "application" && snapshot && (
        <ApplicationDrawer
          app={snapshot.applications.find((app) => app.id === overlay.id)!}
          data={snapshot}
          onClose={() => setOverlay(null)}
          deploy={(id) => newDeployment(id)}
          openDeployment={(id) => setOverlay({ kind: "deployment", id })}
          online={online}
        />
      )}
      {overlay?.kind === "deployment" && snapshot && (
        <DeploymentDrawer
          deployment={snapshot.deployments.find(
            (deployment) => deployment.id === overlay.id,
          )}
          onClose={() => setOverlay(null)}
        />
      )}
      {overlay?.kind === "server" && snapshot && (
        <ServerDrawer
          server={snapshot.servers.find((server) => server.id === overlay.id)!}
          onClose={() => setOverlay(null)}
          openGuide={() => navigate("runbooks")}
        />
      )}
      {toast && (
        <div className="toast" role="status">
          <CheckCircle2 size={19} />
          <span>{toast}</span>
          <button
            className="icon-button"
            onClick={() => setToast("")}
            aria-label="Dismiss notification"
          >
            <X size={16} />
          </button>
        </div>
      )}
    </>
  );
}

function Overview({
  data,
  navigate,
  openApp,
  openDeployment,
}: {
  data: Snapshot;
  navigate: (page: Page) => void;
  openApp: (id: string) => void;
  openDeployment: (id: string) => void;
}) {
  const healthy = data.applications.filter(
    (app) => app.status === "healthy",
  ).length;
  const memory = data.servers.reduce(
    (sum, server) => sum + server.memory_used_gb,
    0,
  );
  const capacity = data.servers.reduce(
    (sum, server) => sum + server.memory_gb,
    0,
  );
  const rate = successRate(data.deployments);
  const metrics: {
    label: string;
    value: string;
    icon: LucideIcon;
    detail: string;
    tone?: string;
    bars?: boolean;
  }[] = [
    {
      label: "Applications",
      value: String(data.applications.length).padStart(2, "0"),
      icon: Box,
      detail: `${healthy} healthy · ${data.applications.length - healthy} need attention`,
      tone: "good",
    },
    {
      label: "Servers",
      value: String(data.servers.length).padStart(2, "0"),
      icon: ServerIcon,
      detail: `${data.servers.filter((server) => server.status === "ready").length} ready · mixed architecture`,
      tone: "neutral",
    },
    {
      label: "Deploy success rate",
      value: rate === null ? "—" : `${rate}%`,
      icon: Rocket,
      detail: `${data.deployments.length} demo releases in this session`,
      tone: "neutral",
    },
    {
      label: "Memory usage",
      value: `${memory.toFixed(1)}`,
      icon: Cpu,
      detail: `of ${capacity} GB sample capacity`,
      bars: true,
    },
  ];
  return (
    <>
      <section className="metric-grid" aria-label="Sample lab statistics">
        {metrics.map((metric) => (
          <div className="metric-card" key={metric.label}>
            <div className="metric-label">
              {metric.label}
              <metric.icon size={17} />
            </div>
            <div className="metric-value">
              {metric.value}
              {metric.bars && <span>GB</span>}
              {metric.bars && (
                <div className="mini-bars" aria-hidden="true">
                  {Array.from({ length: 16 }, (_, i) => (
                    <i
                      key={i}
                      className={
                        i < Math.round((memory / capacity) * 16) ? "filled" : ""
                      }
                    />
                  ))}
                </div>
              )}
            </div>
            <div className={`metric-detail ${metric.tone || ""}`}>
              {metric.tone === "good" && <span className="status-dot" />}
              {metric.detail}
            </div>
          </div>
        ))}
      </section>
      <div className="overview-middle">
        <section className="panel traffic-panel">
          <TrafficChart points={data.traffic} />
        </section>
        <section className="panel activity-panel">
          <PanelTitle
            title="Activity feed"
            action={<span className="quiet-badge">Sample events</span>}
          />
          <div className="activity-list">
            {data.activity.slice(0, 4).map((event) => (
              <div className="activity-item" key={event.id}>
                <span className={`event-icon ${statusTone(event.kind)}`}>
                  {event.kind === "failed" || event.kind === "warning" ? (
                    <CircleAlert size={15} />
                  ) : (
                    <Check size={15} />
                  )}
                </span>
                <div>
                  <strong>{event.title}</strong>
                  <p>{event.description}</p>
                  <time dateTime={event.at}>{relativeTime(event.at)}</time>
                </div>
              </div>
            ))}
          </div>
          <button
            className="activity-footer"
            onClick={() => navigate("deployments")}
          >
            View deployment history
            <ArrowRight size={14} />
          </button>
        </section>
      </div>
      <section className="panel application-panel">
        <PanelTitle
          title="Applications"
          action={
            <InlineLink onClick={() => navigate("applications")}>
              View all applications
            </InlineLink>
          }
        />
        <ApplicationTable apps={data.applications} openApp={openApp} />
        <div className="table-footnote">
          <span className="status-dot good" />
          Health and resource values shown here are simulated.
        </div>
      </section>
      <section className="panel deployment-panel">
        <PanelTitle
          title="Recent deployments"
          action={
            <InlineLink onClick={() => navigate("deployments")}>
              View all deployments
            </InlineLink>
          }
        />
        <DeploymentTable
          items={data.deployments.slice(0, 3)}
          openDeployment={openDeployment}
          compact
        />
      </section>
      <div className="next-step-strip">
        <span className="next-step-icon">
          <Terminal size={21} />
        </span>
        <div>
          <strong>Turn the demo into your infrastructure.</strong>
          <p>Connect your first Linux server to begin the real lab.</p>
        </div>
        <button
          className="button secondary"
          onClick={() => navigate("runbooks")}
        >
          Start with the lab guide <ArrowRight size={15} />
        </button>
      </div>
    </>
  );
}

function TrafficChart({ points }: { points: TrafficPoint[] }) {
  const [range, setRange] = useState(24);
  const shown = points.slice(-range * 2);
  const width = 720,
    height = 206,
    left = 36,
    right = 16,
    top = 15,
    bottom = 33;
  const max =
    Math.ceil(Math.max(...shown.map((point) => point.requests)) / 100) * 100;
  const x = (i: number) =>
    left + (i / Math.max(1, shown.length - 1)) * (width - left - right);
  const y = (value: number) =>
    top + (1 - value / max) * (height - top - bottom);
  const line = shown
    .map((point, i) => `${i ? "L" : "M"}${x(i)},${y(point.requests)}`)
    .join(" ");
  const area = `${line} L${x(shown.length - 1)},${height - bottom} L${left},${height - bottom} Z`;
  const latest = shown[shown.length - 1];
  return (
    <>
      <PanelTitle
        title="Application traffic"
        action={
          <select
            className="small-select"
            aria-label="Traffic time range"
            value={range}
            onChange={(event) => setRange(Number(event.target.value))}
          >
            <option value={6}>Last 6 hours</option>
            <option value={12}>Last 12 hours</option>
            <option value={24}>Last 24 hours</option>
          </select>
        }
      />
      <div className="traffic-summary">
        <strong>
          {latest.requests.toLocaleString()}
          <span>req / min</span>
        </strong>
        <span className="chart-sample">
          <span />
          Sample traffic
        </span>
      </div>
      <svg
        className="traffic-chart"
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label={`Sample request volume over ${range} hours; latest value ${latest.requests} requests per minute`}
      >
        <defs>
          <linearGradient id="traffic-fill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--accent)" stopOpacity="0.2" />
            <stop offset="100%" stopColor="var(--accent)" stopOpacity="0.015" />
          </linearGradient>
        </defs>
        {[0, 0.333, 0.666, 1].map((fraction) => (
          <g key={fraction}>
            <line
              className="chart-gridline"
              x1={left}
              x2={width - right}
              y1={y(max * fraction)}
              y2={y(max * fraction)}
            />
            <text
              className="chart-axis"
              x={left - 10}
              y={y(max * fraction) + 4}
              textAnchor="end"
            >
              {Math.round(max * fraction)}
            </text>
          </g>
        ))}
        <path d={area} fill="url(#traffic-fill)" />
        <path
          d={line}
          fill="none"
          stroke="var(--accent)"
          strokeWidth="2.4"
          strokeLinejoin="round"
          strokeLinecap="round"
        />
        <circle
          cx={x(shown.length - 1)}
          cy={y(latest.requests)}
          r="4"
          fill="var(--accent)"
          stroke="var(--surface)"
          strokeWidth="2"
        />
        {[0, 0.25, 0.5, 0.75, 1].map((fraction) => {
          const index = Math.round((shown.length - 1) * fraction);
          return (
            <text
              key={fraction}
              className="chart-axis"
              x={x(index)}
              y={height - 8}
              textAnchor={
                fraction === 0 ? "start" : fraction === 1 ? "end" : "middle"
              }
            >
              {new Date(shown[index].at).toLocaleTimeString([], {
                hour: "2-digit",
                minute: "2-digit",
                hour12: false,
              })}
            </text>
          );
        })}
      </svg>
      <div className="chart-footer">
        <span>
          <i />
          Requests across demo applications
        </span>
        <span>30-minute samples</span>
      </div>
    </>
  );
}

function ApplicationTable({
  apps,
  openApp,
}: {
  apps: Application[];
  openApp: (id: string) => void;
}) {
  return (
    <div className="table-scroll">
      <table className="application-table">
        <thead>
          <tr>
            <th>Application</th>
            <th>Status</th>
            <th>Environment</th>
            <th>CPU</th>
            <th>Memory</th>
            <th>Last deployed</th>
            <th>
              <span className="sr-only">Details</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {apps.map((app) => (
            <tr key={app.id}>
              <td>
                <button
                  className="application-name"
                  onClick={() => openApp(app.id)}
                >
                  <AppIcon name={app.name} />
                  <span>
                    <strong>{app.name}</strong>
                    <small>{app.description}</small>
                  </span>
                </button>
              </td>
              <td>
                <StatusBadge status={app.status} />
              </td>
              <td>
                <span className={`environment env-${app.environment}`}>
                  <span />
                  {app.environment}
                </span>
              </td>
              <td>
                <span className="resource-cell">
                  <span className="resource-track">
                    <i style={{ width: `${app.cpu}%` }} />
                  </span>
                  {app.cpu}%
                </span>
              </td>
              <td className="mono muted">{app.memory_mb} MB</td>
              <td className="muted">{relativeTime(app.updated_at)}</td>
              <td>
                <button
                  className="icon-button row-arrow"
                  aria-label={`View ${app.name}`}
                  onClick={() => openApp(app.id)}
                >
                  <ArrowUpRight size={16} />
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Applications({
  data,
  openApp,
}: {
  data: Snapshot;
  openApp: (id: string) => void;
}) {
  const [query, setQuery] = useState(""),
    [environment, setEnvironment] = useState("all"),
    [status, setStatus] = useState("all");
  const apps = filterApplications(
    data.applications,
    query,
    environment,
    status,
  );
  return (
    <section className="panel">
      <div className="filter-bar">
        <label className="filter-search">
          <Search size={16} />
          <input
            aria-label="Search applications"
            placeholder="Search applications…"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
        </label>
        <div className="filter-controls">
          <select
            aria-label="Filter application environment"
            value={environment}
            onChange={(event) => setEnvironment(event.target.value)}
          >
            <option value="all">All environments</option>
            {["production", "staging", "development"].map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </select>
          <select
            aria-label="Filter application status"
            value={status}
            onChange={(event) => setStatus(event.target.value)}
          >
            <option value="all">All statuses</option>
            <option value="healthy">Healthy</option>
            <option value="degraded">Degraded</option>
            <option value="deploying">Deploying</option>
          </select>
        </div>
      </div>
      {apps.length ? (
        <ApplicationTable apps={apps} openApp={openApp} />
      ) : (
        <EmptyState>Try a different name, environment, or status.</EmptyState>
      )}
      <div className="table-footnote">
        {apps.length} of {data.applications.length} sample applications · Select
        an application to inspect its release history.
      </div>
    </section>
  );
}

function Servers({
  data,
  openServer,
}: {
  data: Snapshot;
  openServer: (id: string) => void;
}) {
  return (
    <>
      <Notice>
        The server cards below are fixtures, not telemetry from your Mac,
        Gateway, or Dell. Real enrollment comes after Linux networking is ready.
      </Notice>
      <div className="server-grid">
        {data.servers.map((server) => (
          <section className="panel server-card" key={server.id}>
            <div className="server-top">
              <span className="server-icon">
                <ServerIcon size={22} strokeWidth={1.6} />
              </span>
              <StatusBadge status={server.status} />
            </div>
            <h2>
              <button onClick={() => openServer(server.id)}>
                {server.name}
                <ArrowUpRight size={16} />
              </button>
            </h2>
            <p>{server.role}</p>
            <div className="server-tags">
              <span>{server.os}</span>
              <span className="mono">{server.arch}</span>
            </div>
            <div className="server-resources">
              <ResourceBar
                label="CPU"
                value={server.cpu}
                text={`${server.cpu}%`}
              />
              <ResourceBar
                label="Memory"
                value={(server.memory_used_gb / server.memory_gb) * 100}
                text={`${server.memory_used_gb} / ${server.memory_gb} GB`}
              />
              <ResourceBar
                label="Storage"
                value={(server.disk_used_gb / server.disk_gb) * 100}
                text={`${server.disk_used_gb} / ${server.disk_gb} GB`}
                warn={server.disk_used_gb / server.disk_gb > 0.75}
              />
            </div>
            <div className="server-card-footer">
              <span>
                <Box size={14} />
                {server.workloads} sample workloads
              </span>
              <button
                className="text-button"
                onClick={() => openServer(server.id)}
              >
                Inspect
                <ArrowRight size={14} />
              </button>
            </div>
          </section>
        ))}
      </div>
    </>
  );
}
function ResourceBar({
  label,
  value,
  text,
  warn = false,
}: {
  label: string;
  value: number;
  text: string;
  warn?: boolean;
}) {
  return (
    <div className={`resource-bar ${warn ? "warn" : ""}`}>
      <div>
        <span>{label}</span>
        <span className="mono">{text}</span>
      </div>
      <div
        className="meter"
        role="meter"
        aria-label={`${label} sample usage`}
        aria-valuenow={Math.round(value)}
        aria-valuemin={0}
        aria-valuemax={100}
      >
        <i style={{ width: `${Math.min(100, value)}%` }} />
      </div>
    </div>
  );
}

function DeploymentTable({
  items,
  openDeployment,
  compact = false,
}: {
  items: Deployment[];
  openDeployment: (id: string) => void;
  compact?: boolean;
}) {
  return (
    <div className="table-scroll">
      <table className="deployment-table">
        <thead>
          <tr>
            <th>Application / release</th>
            <th>Status</th>
            <th>Environment</th>
            {!compact && <th>Change</th>}
            <th>Duration</th>
            <th>Started</th>
            <th>
              <span className="sr-only">Logs</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {items.map((item) => (
            <tr key={item.id}>
              <td>
                <button
                  className="deployment-name"
                  onClick={() => openDeployment(item.id)}
                >
                  <span className={`release-icon ${statusTone(item.status)}`}>
                    {item.status === "failed" ? (
                      <X size={14} />
                    ) : item.status === "succeeded" ? (
                      <Check size={14} />
                    ) : (
                      <RefreshCw size={14} className="spin" />
                    )}
                  </span>
                  <span>
                    <strong>
                      {item.app_name}
                      <span className="version-label">{item.version}</span>
                    </strong>
                    <small>
                      <GitBranch size={11} />
                      {item.commit}
                      <span>·</span>
                      {item.id.startsWith("sim-")
                        ? "Interactive simulation"
                        : "Sample history"}
                    </small>
                  </span>
                </button>
              </td>
              <td>
                <StatusBadge status={item.status} />
              </td>
              <td>
                <span className={`environment env-${item.environment}`}>
                  <span />
                  {item.environment}
                </span>
              </td>
              {!compact && (
                <td className="muted change-cell">{item.message}</td>
              )}
              <td className="mono muted">{item.duration_seconds}s</td>
              <td className="muted">{relativeTime(item.created_at)}</td>
              <td>
                <button
                  className="icon-button row-arrow"
                  onClick={() => openDeployment(item.id)}
                  aria-label={`View deployment ${item.id}`}
                >
                  <ArrowUpRight size={16} />
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
function Deployments({
  data,
  openDeployment,
}: {
  data: Snapshot;
  openDeployment: (id: string) => void;
}) {
  const [query, setQuery] = useState(""),
    [status, setStatus] = useState("all");
  const items = filterDeployments(data.deployments, query, status);
  return (
    <>
      <Notice>
        Interactive runs simulate a release lifecycle in the Go API. They never
        build images or deploy to a machine. Session history resets when the API
        restarts.
      </Notice>
      <section className="panel">
        <div className="filter-bar">
          <label className="filter-search">
            <Search size={16} />
            <input
              aria-label="Search deployments"
              placeholder="Search application, version, or commit…"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
          </label>
          <select
            aria-label="Filter deployment status"
            value={status}
            onChange={(event) => setStatus(event.target.value)}
          >
            <option value="all">All statuses</option>
            {["succeeded", "failed", "queued", "building", "deploying"].map(
              (value) => (
                <option key={value} value={value}>
                  {value.charAt(0).toUpperCase() + value.slice(1)}
                </option>
              ),
            )}
          </select>
        </div>
        {items.length ? (
          <DeploymentTable items={items} openDeployment={openDeployment} />
        ) : (
          <EmptyState>No deployments match these filters.</EmptyState>
        )}
        <div className="table-footnote">
          {items.length} matching releases · All entries are demo data.
        </div>
      </section>
    </>
  );
}

function ApplicationDrawer({
  app,
  data,
  onClose,
  deploy,
  openDeployment,
  online,
}: {
  app: Application;
  data: Snapshot;
  onClose: () => void;
  deploy: (id: string) => void;
  openDeployment: (id: string) => void;
  online: boolean;
}) {
  const history = data.deployments.filter((item) => item.app_id === app.id);
  return (
    <Dialog title="Application details" onClose={onClose} drawer>
      <div className="drawer-hero">
        <AppIcon name={app.name} large />
        <h3>{app.name}</h3>
        <p>{app.description}</p>
        <StatusBadge status={app.status} />
      </div>
      <div className="detail-grid">
        <Detail label="Environment" value={app.environment} />
        <Detail label="Runtime" value={app.runtime} />
        <Detail label="Current demo version" value={app.version} />
        <Detail label="Replicas" value={String(app.replicas)} />
      </div>
      <Notice>
        All application state is simulated. No application has been enrolled or
        deployed to your lab yet.
      </Notice>
      <h3 className="section-heading">Sample resource usage</h3>
      <ResourceBar label="CPU" value={app.cpu} text={`${app.cpu}%`} />
      <div className="detail-row">
        <span>Memory working set</span>
        <strong className="mono">{app.memory_mb} MB</strong>
      </div>
      <h3 className="section-heading">Release history</h3>
      <div className="release-history">
        {history.slice(0, 6).map((item) => (
          <button key={item.id} onClick={() => openDeployment(item.id)}>
            <span>
              <strong>{item.version}</strong>
              <small>{relativeTime(item.created_at)}</small>
            </span>
            <StatusBadge status={item.status} />
            <ChevronRight size={15} />
          </button>
        ))}
      </div>
      <button
        className="button primary full-width"
        disabled={!online}
        onClick={() => deploy(app.id)}
      >
        <Rocket size={16} />
        Simulate a deployment
      </button>
    </Dialog>
  );
}
function Detail({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}
function DeploymentDrawer({
  deployment,
  onClose,
}: {
  deployment?: Deployment;
  onClose: () => void;
}) {
  return (
    <Dialog title="Deployment details" onClose={onClose} drawer>
      {!deployment ? (
        <EmptyState title="Run not available">
          This session may have restarted. Close this panel and start a new
          simulation.
        </EmptyState>
      ) : (
        <>
          <div className="deployment-detail-title">
            <AppIcon name={deployment.app_name} large />
            <div>
              <h3>{deployment.app_name}</h3>
              <p className="mono">
                {deployment.version} · {deployment.id}
              </p>
            </div>
          </div>
          <div className="detail-status">
            <StatusBadge status={deployment.status} />
            <span className="mono">{deployment.duration_seconds}s</span>
          </div>
          <Notice tone={deployment.status === "failed" ? "warn" : "info"}>
            {deployment.scenario === "fixture"
              ? "This is sample release history. Its logs describe a fixture, not an executed build."
              : "This run is a timed simulation. No server, container, or Git repository is being changed."}
          </Notice>
          <div className="detail-grid">
            <Detail label="Environment" value={deployment.environment} />
            <Detail
              label="Started"
              value={new Date(deployment.created_at).toLocaleTimeString()}
            />
            <Detail label="Source" value={deployment.commit} />
            <Detail
              label="Scenario"
              value={
                deployment.scenario === "health-check-failure"
                  ? "Failed health check"
                  : deployment.scenario === "fixture"
                    ? "Sample history"
                    : "Successful release"
              }
            />
          </div>
          <h3 className="section-heading">
            <Terminal size={16} />
            Execution log<span className="quiet-badge">Demo</span>
          </h3>
          <div
            className="terminal-log"
            role="log"
            aria-label="Simulated deployment log"
          >
            {deployment.logs.map((line, i) => (
              <div
                className={line.level === "error" ? "log-error" : ""}
                key={i}
              >
                <time>
                  {new Date(line.at).toLocaleTimeString([], { hour12: false })}
                </time>
                <span>{line.message}</span>
              </div>
            ))}
            {!["succeeded", "failed"].includes(deployment.status) && (
              <div className="log-waiting">
                <Spinner />
                Waiting for next simulated stage…
              </div>
            )}
          </div>
          {deployment.status === "failed" && (
            <div className="failure-note">
              <ShieldCheck size={19} />
              <div>
                <strong>Previous demo release retained</strong>
                <p>
                  A failed readiness check does not replace the last successful
                  release.
                </p>
              </div>
            </div>
          )}
        </>
      )}
    </Dialog>
  );
}
function ServerDrawer({
  server,
  onClose,
  openGuide,
}: {
  server: Server;
  onClose: () => void;
  openGuide: () => void;
}) {
  return (
    <Dialog title="Server details" onClose={onClose} drawer>
      <div className="drawer-hero">
        <span className="server-icon large">
          <ServerIcon size={28} />
        </span>
        <h3>{server.name}</h3>
        <p>{server.role}</p>
        <StatusBadge status={server.status} />
      </div>
      <Notice>
        This server is a sample record. It is not a connection to one of your
        physical machines.
      </Notice>
      <div className="detail-grid">
        <Detail label="Operating system" value={server.os} />
        <Detail label="Architecture" value={server.arch} />
        <Detail label="Memory capacity" value={`${server.memory_gb} GB`} />
        <Detail label="Sample workloads" value={String(server.workloads)} />
      </div>
      <h3 className="section-heading">Sample capacity</h3>
      <ResourceBar label="CPU" value={server.cpu} text={`${server.cpu}%`} />
      <ResourceBar
        label="Memory"
        value={(server.memory_used_gb / server.memory_gb) * 100}
        text={`${server.memory_used_gb} / ${server.memory_gb} GB`}
      />
      <ResourceBar
        label="Storage"
        value={(server.disk_used_gb / server.disk_gb) * 100}
        text={`${server.disk_used_gb} / ${server.disk_gb} GB`}
        warn={server.disk_used_gb / server.disk_gb > 0.75}
      />
      <div className="drawer-bottom">
        <button className="button primary full-width" onClick={openGuide}>
          <ArrowRight size={16} />
          Prepare a real Linux server
        </button>
      </div>
    </Dialog>
  );
}

function DeploymentForm({
  apps,
  initialApp,
  online,
  onClose,
  onCreated,
}: {
  apps: Application[];
  initialApp?: string;
  online: boolean;
  onClose: () => void;
  onCreated: (deployment: Deployment) => Promise<void>;
}) {
  const app = apps.find((item) => item.id === initialApp) ?? apps[0];
  const [input, setInput] = useState<SimulationInput>({
    app_id: app.id,
    version: "v0.4.3",
    environment: app.environment,
    scenario: "success",
  });
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const key = useRef(crypto.randomUUID());
  const change = (field: keyof SimulationInput, value: string) => {
    key.current = crypto.randomUUID();
    setError("");
    setInput((previous) => ({ ...previous, [field]: value }));
  };
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const deployment = await startSimulation(input, key.current);
      await onCreated(deployment);
    } catch (failure) {
      setError(
        failure instanceof Error
          ? failure.message
          : "The simulation could not be started.",
      );
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog
      title="New demo deployment"
      onClose={() => {
        if (!busy) onClose();
      }}
    >
      <p className="dialog-description">
        Explore how a release moves through the platform.
      </p>
      <Notice>
        This is a simulation, not an infrastructure deployment. State is held in
        memory until the Go API restarts.
      </Notice>
      <form onSubmit={submit} className="deployment-form">
        <label>
          Application
          <select
            value={input.app_id}
            disabled={busy}
            onChange={(event) => change("app_id", event.target.value)}
          >
            {apps.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
          </select>
        </label>
        <div className="form-columns">
          <label>
            Environment
            <select
              value={input.environment}
              disabled={busy}
              onChange={(event) => change("environment", event.target.value)}
            >
              {["development", "staging", "production"].map((value) => (
                <option key={value} value={value}>
                  {value}
                </option>
              ))}
            </select>
          </label>
          <label>
            Version tag
            <input
              value={input.version}
              disabled={busy}
              required
              maxLength={64}
              pattern="[a-zA-Z0-9][a-zA-Z0-9._\-]{0,63}"
              onChange={(event) => change("version", event.target.value)}
              placeholder="v0.4.3"
            />
          </label>
        </div>
        <label>
          Simulation scenario
          <select
            value={input.scenario}
            disabled={busy}
            onChange={(event) => change("scenario", event.target.value)}
          >
            <option value="success">Successful release</option>
            <option value="health-check-failure">Failed readiness check</option>
          </select>
        </label>
        <p className="form-hint">
          <Clock3 size={14} />
          Runs through queued, build, rollout, and health-check stages in about
          9 seconds.
        </p>
        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}
        {!online && (
          <p className="form-error" role="alert">
            The API is offline. Reconnect before starting a simulation.
          </p>
        )}
        <div className="dialog-actions">
          <button
            type="button"
            className="button secondary"
            disabled={busy}
            onClick={onClose}
          >
            Cancel
          </button>
          <button
            type="submit"
            className="button primary"
            disabled={busy || !online}
          >
            {busy ? <Spinner /> : <Rocket size={16} />}
            {busy ? "Starting…" : "Start simulation"}
          </button>
        </div>
      </form>
    </Dialog>
  );
}

function CommandPalette({
  data,
  onClose,
  navigate,
  openApp,
}: {
  data: Snapshot | null;
  onClose: () => void;
  navigate: (page: Page) => void;
  openApp: (id: string) => void;
}) {
  const [query, setQuery] = useState("");
  const matches = pages.filter((page) =>
    pageTitles[page].toLowerCase().includes(query.toLowerCase()),
  );
  const apps =
    data?.applications.filter((app) =>
      app.name.includes(query.toLowerCase()),
    ) ?? [];
  return (
    <Dialog title="Search your lab" onClose={onClose}>
      <label className="command-input">
        <Search size={19} />
        <input
          autoFocus
          data-autofocus
          placeholder="Find a page or application…"
          aria-label="Search pages and applications"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
        />
      </label>
      <div className="command-results">
        <span className="nav-label">PAGES</span>
        {matches.map((page) => (
          <button key={page} onClick={() => navigate(page)}>
            <ArrowUpRight size={16} />
            <span>{pageTitles[page]}</span>
            <ChevronRight size={14} />
          </button>
        ))}
        {apps.length > 0 && <span className="nav-label">APPLICATIONS</span>}
        {apps.map((app) => (
          <button key={app.id} onClick={() => openApp(app.id)}>
            <Box size={16} />
            <span>{app.name}</span>
            <StatusBadge status={app.status} />
          </button>
        ))}
        {!matches.length && !apps.length && (
          <EmptyState>Try another page or application name.</EmptyState>
        )}
      </div>
      <div className="command-footer">
        <kbd>Tab</kbd> to navigate
        <span />
        <kbd>Esc</kbd> to close
      </div>
    </Dialog>
  );
}

const guideSections = [
  {
    id: "server",
    icon: ServerIcon,
    label: "01 / Server foundation",
    title: "Prepare the first Linux server",
    description:
      "Finish the Mac inventory, select an ARM64 Linux VM, and verify connectivity from the Gateway.",
    steps: [
      "Record the Mac’s RAM, free SSD space, and macOS version.",
      "Choose compatible virtualization and a resource budget before creating the Linux VM.",
      "Configure a stable hostname, private address, and SSH key access.",
      "Verify SSH and a small HTTP service from the Gateway.",
    ],
    command: "system_profiler SPHardwareDataType | grep -E 'Chip:|Memory:'",
    state: "Next milestone",
  },
  {
    id: "api",
    icon: Terminal,
    label: "02 / Working control plane",
    title: "Inspect the local Go API",
    description:
      "The dashboard is connected to a real local HTTP API. Its inventory and release events are explicitly simulated.",
    steps: [
      "Inspect /healthz to verify the API process is responding.",
      "Inspect /api/v1/snapshot for the demo data contract.",
      "Start a successful simulation, then inspect its staged log.",
      "Run a failed-readiness scenario and verify the prior release is retained.",
    ],
    command: "curl http://127.0.0.1:8080/healthz",
    state: "Available now",
  },
  {
    id: "recovery",
    icon: ShieldCheck,
    label: "03 / Recovery discipline",
    title: "Prove a backup can restore",
    description:
      "This is a future exercise. Backups, PostgreSQL persistence, and restore jobs are not implemented in this slice.",
    steps: [
      "Deploy PostgreSQL with persistent storage and synthetic application data.",
      "Write an encrypted backup to a separate physical machine.",
      "Restore onto a clean test target and run correctness checks.",
      "Measure recovery time and the actual recovered data point.",
    ],
    command: "",
    state: "Planned",
  },
];
function LabGuide() {
  const [selected, setSelected] = useState("server");
  const item = guideSections.find((section) => section.id === selected)!;
  return (
    <>
      <div className="guide-intro">
        <span className="guide-intro-icon">
          <BookOpen size={26} />
        </span>
        <div>
          <span className="eyebrow">THE FORGE WAY</span>
          <h2>Working software. Explained failures. Recorded evidence.</h2>
          <p>
            Each milestone ends with a demonstration and a recovery exercise.
          </p>
        </div>
        <span className="quiet-badge">Learning capstone</span>
      </div>
      <div className="guide-layout">
        <div className="guide-navigation">
          {guideSections.map((section) => (
            <button
              key={section.id}
              className={selected === section.id ? "selected" : ""}
              onClick={() => setSelected(section.id)}
            >
              <section.icon size={18} />
              <span>
                {section.label}
                <small>{section.state}</small>
              </span>
              <ChevronRight size={15} />
            </button>
          ))}
        </div>
        <section className="panel guide-content">
          <span className="eyebrow">{item.state}</span>
          <h2>{item.title}</h2>
          <p>{item.description}</p>
          <ol>
            {item.steps.map((step) => (
              <li key={step}>{step}</li>
            ))}
          </ol>
          {item.command && (
            <div className="command-block">
              <code>{item.command}</code>
              <CopyButton text={item.command} label="Copy guide command" />
            </div>
          )}
          <div className="guide-evidence">
            <ShieldCheck size={18} />
            <span>
              Record the topology, commands, observed result, and recovery
              procedure in the project docs.
            </span>
          </div>
        </section>
      </div>
    </>
  );
}
function SettingsPage({
  theme,
  setTheme,
  online,
}: {
  theme: Theme;
  setTheme: (theme: Theme) => void;
  online: boolean;
}) {
  const options: { id: Theme; icon: LucideIcon; title: string }[] = [
    { id: "light", icon: Sun, title: "Light" },
    { id: "dark", icon: Moon, title: "Dark" },
    { id: "system", icon: Monitor, title: "System" },
  ];
  return (
    <div className="settings-layout">
      <section className="panel settings-panel">
        <PanelTitle title="Appearance" eyebrow="PERSONAL PREFERENCES" />
        <p className="muted">
          Choose how Forge looks on this browser. Your preference is saved
          locally.
        </p>
        <div
          className="theme-options"
          role="radiogroup"
          aria-label="Color theme"
        >
          {options.map((option) => (
            <button
              key={option.id}
              role="radio"
              aria-checked={theme === option.id}
              className={`theme-option ${option.id} ${theme === option.id ? "selected" : ""}`}
              onClick={() => setTheme(option.id)}
            >
              <div className="theme-preview">
                <i />
                <div>
                  <span />
                  <span />
                  <span />
                </div>
              </div>
              <span>
                <option.icon size={16} />
                {option.title}
                {theme === option.id && <Check size={15} />}
              </span>
            </button>
          ))}
        </div>
      </section>
      <section className="panel settings-panel">
        <PanelTitle
          title="Workspace details"
          eyebrow="LOCAL LEARNING ENVIRONMENT"
        />
        <div className="settings-row">
          <span>Workspace</span>
          <strong>Forge lab</strong>
        </div>
        <div className="settings-row">
          <span>Data source</span>
          <strong>
            <span className={`connection-dot ${online ? "online" : ""}`} />
            Local Go API · {online ? "connected" : "offline"}
          </strong>
        </div>
        <div className="settings-row">
          <span>Inventory & telemetry</span>
          <strong>Sample data only</strong>
        </div>
        <div className="settings-row">
          <span>Simulation storage</span>
          <strong>In memory · resets on API restart</strong>
        </div>
        <div className="settings-row">
          <span>Real server agents</span>
          <strong>Not connected</strong>
        </div>
        <div className="settings-row">
          <span>Version</span>
          <strong className="mono">0.1.0</strong>
        </div>
        <a
          className="button secondary health-link"
          href="/healthz"
          target="_blank"
          rel="noreferrer"
        >
          Inspect API health
          <ExternalLink size={15} />
        </a>
      </section>
      <section className="panel settings-panel">
        <PanelTitle title="Foundation checklist" />
        <ChecklistItem done>
          Local React dashboard and Go health API
        </ChecklistItem>
        <ChecklistItem done>
          Typed demo inventory and deployment simulation
        </ChecklistItem>
        <ChecklistItem done>Light, dark, and system appearance</ChecklistItem>
        <ChecklistItem done={false}>
          Linux server enrollment and authentication
        </ChecklistItem>
        <ChecklistItem done={false}>
          PostgreSQL persistence and real deployment worker
        </ChecklistItem>
        <ChecklistItem done={false}>
          Live metrics, backups, and recovery execution
        </ChecklistItem>
      </section>
    </div>
  );
}
