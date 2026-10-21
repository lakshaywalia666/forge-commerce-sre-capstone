package controlplane

import (
	"errors"
	"fmt"
	"regexp"
	"slices"
	"sync"
	"time"
)

var (
	ErrInvalid  = errors.New("invalid simulation request")
	ErrConflict = errors.New("a simulation already owns this application")
	ErrKeyReuse = errors.New("idempotency key was used for different inputs")
	ErrCapacity = errors.New("demo session has reached its 100 simulation limit")
	versionTag  = regexp.MustCompile(`^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$`)
	keyPattern  = regexp.MustCompile(`^[a-zA-Z0-9_-]{8,128}$`)
)

type simulation struct {
	ID      string
	Key     string
	Request SimulationRequest
	Created time.Time
}

// Store is deliberately session-local. It never contacts a server or runs builds.
// Injecting the clock makes retries and state transitions testable without sleeps.
type Store struct {
	mu      sync.Mutex
	now     func() time.Time
	started time.Time
	jobs    []simulation
}

func NewStore(now func() time.Time) *Store {
	return &Store{now: now, started: now().UTC(), jobs: []simulation{}}
}

func (s *Store) Start(req SimulationRequest, key string) (Deployment, bool, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if !keyPattern.MatchString(key) || !versionTag.MatchString(req.Version) ||
		!slices.Contains([]string{"development", "staging", "production"}, req.Environment) ||
		!slices.Contains([]string{"success", "health-check-failure"}, req.Scenario) {
		return Deployment{}, false, ErrInvalid
	}
	apps := sampleApplications(s.started)
	if !slices.ContainsFunc(apps, func(a Application) bool { return a.ID == req.AppID }) {
		return Deployment{}, false, ErrInvalid
	}
	now := s.now().UTC()
	for _, job := range s.jobs {
		if job.Key == key {
			if job.Request != req {
				return Deployment{}, false, ErrKeyReuse
			}
			return project(job, now, apps), true, nil
		}
	}
	for _, job := range s.jobs {
		if job.Request.AppID == req.AppID && now.Sub(job.Created) < 9*time.Second {
			return Deployment{}, false, ErrConflict
		}
	}
	if len(s.jobs) >= 100 {
		return Deployment{}, false, ErrCapacity
	}
	job := simulation{ID: fmt.Sprintf("sim-%04d", len(s.jobs)+1), Key: key, Request: req, Created: now}
	s.jobs = append(s.jobs, job)
	return project(job, now, apps), false, nil
}

func (s *Store) Snapshot() Snapshot {
	s.mu.Lock()
	defer s.mu.Unlock()
	now := s.now().UTC()
	apps := sampleApplications(s.started)
	deployments := []Deployment{}
	events := []Event{}
	for i := len(s.jobs) - 1; i >= 0; i-- {
		job := s.jobs[i]
		d := project(job, now, apps)
		deployments = append(deployments, d)
		events = append(events, Event{ID: d.ID, Title: "Simulation " + d.Status, Description: d.AppName + " · " + d.Version, Kind: d.Status, At: d.CreatedAt})
	}
	// Apply successful releases in chronological order. A later failure must
	// retain the last success, not reset the application to its seeded fixture.
	for i := len(s.jobs) - 1; i >= 0; i-- {
		d := deployments[i]
		for j := range apps {
			if apps[j].ID == d.AppID && apps[j].Environment == d.Environment && d.Status == "succeeded" {
				apps[j].Version, apps[j].UpdatedAt, apps[j].Status = d.Version, d.CreatedAt, "healthy"
			}
		}
	}
	// The most recent run for the displayed environment owns active status.
	seen := map[string]bool{}
	for _, d := range deployments {
		key := d.AppID + ":" + d.Environment
		if seen[key] {
			continue
		}
		seen[key] = true
		for i := range apps {
			if apps[i].ID == d.AppID && apps[i].Environment == d.Environment && d.Status != "succeeded" && d.Status != "failed" {
				apps[i].Status = "deploying"
			}
		}
	}
	deployments = append(deployments, sampleDeployments(s.started)...)
	events = append(events, sampleEvents(s.started)...)
	return Snapshot{Mode: "demo", Workspace: "Forge lab", GeneratedAt: now, StartedAt: s.started,
		Applications: apps, Servers: sampleServers(), Deployments: deployments, Activity: events, Traffic: sampleTraffic(s.started)}
}

func project(job simulation, now time.Time, apps []Application) Deployment {
	seconds := max(0, int(now.Sub(job.Created).Seconds()))
	status := "queued"
	logs := []LogEntry{{job.Created, "info", "Demo simulation queued. No infrastructure will be changed."}}
	steps := []struct {
		after   int
		status  string
		message string
	}{{1, "building", "Simulating artifact checks for the selected version."},
		{4, "deploying", "Simulating rollout to the selected demo environment."},
		{7, "deploying", "Evaluating the simulated readiness check."}}
	for _, step := range steps {
		if seconds >= step.after {
			status = step.status
			logs = append(logs, LogEntry{job.Created.Add(time.Duration(step.after) * time.Second), "info", step.message})
		}
	}
	if seconds >= 9 {
		status, message, level := "succeeded", "Simulated readiness checks passed. Demo release recorded.", "info"
		if job.Request.Scenario == "health-check-failure" {
			status, message, level = "failed", "Simulated readiness check failed. Previous demo release retained.", "error"
		}
		logs = append(logs, LogEntry{job.Created.Add(9 * time.Second), level, message})
		return deploymentFor(job, apps, status, 9, logs)
	}
	return deploymentFor(job, apps, status, seconds, logs)
}

func deploymentFor(job simulation, apps []Application, status string, seconds int, logs []LogEntry) Deployment {
	name := job.Request.AppID
	for _, app := range apps {
		if app.ID == job.Request.AppID {
			name = app.Name
		}
	}
	return Deployment{ID: job.ID, AppID: job.Request.AppID, AppName: name, Version: job.Request.Version,
		Environment: job.Request.Environment, Status: status, Scenario: job.Request.Scenario, Commit: "demo-run",
		Message: "Interactive deployment simulation", CreatedAt: job.Created, Duration: seconds, Logs: logs}
}

func sampleApplications(t time.Time) []Application {
	return []Application{
		{"commerce-api", "commerce-api", "Orders, inventory & checkout", "Go", "production", "healthy", "v0.4.2", 18, 148, 2, t.Add(-12 * time.Minute)},
		{"order-worker", "order-worker", "Asynchronous order processing", "Go", "production", "healthy", "v0.3.8", 12, 96, 2, t.Add(-48 * time.Minute)},
		{"forge-web", "forge-web", "Your platform control center", "React", "staging", "healthy", "v0.1.0", 6, 64, 1, t.Add(-2 * time.Hour)},
		{"payment-simulator", "payment-simulator", "Synthetic payments & failure scenarios", "Go", "development", "degraded", "v0.2.1", 32, 192, 1, t.Add(-3 * time.Hour)},
	}
}

func sampleServers() []Server {
	return []Server{
		{"control-01", "lab-control-01", "Control plane", "arm64", "Ubuntu Linux", "ready", 24, 3.2, 8, 28, 100, 4},
		{"worker-01", "lab-worker-01", "Application worker", "amd64", "Ubuntu Linux", "ready", 38, 2.4, 4, 19, 60, 3},
		{"backup-01", "lab-backup-01", "Backup & recovery", "amd64", "Ubuntu Linux", "attention", 8, 1.1, 3, 76, 100, 1},
	}
}

func sampleDeployments(t time.Time) []Deployment {
	items := []struct {
		id, app, name, version, env, status, commit, message string
		minutes, duration                                    int
	}{
		{"demo-042", "commerce-api", "commerce-api", "v0.4.2", "production", "succeeded", "8f3a2c1", "Add idempotency key validation", 12, 42},
		{"demo-041", "order-worker", "order-worker", "v0.3.8", "production", "succeeded", "a17e4d9", "Handle duplicate order events", 48, 36},
		{"demo-040", "forge-web", "forge-web", "v0.1.0", "staging", "succeeded", "c5b2e81", "Introduce the platform dashboard", 120, 28},
		{"demo-039", "payment-simulator", "payment-simulator", "v0.2.2", "development", "failed", "e9d42b6", "Readiness check failed", 155, 61},
		{"demo-038", "payment-simulator", "payment-simulator", "v0.2.1", "development", "succeeded", "7c8d1a3", "Add configurable payment delays", 180, 31},
	}
	result := make([]Deployment, 0, len(items))
	for _, item := range items {
		at := t.Add(-time.Duration(item.minutes) * time.Minute)
		logs := []LogEntry{{at, "info", "Sample history only; this build was not executed."}, {at.Add(5 * time.Second), "info", "Fixture: artifact verification completed."}}
		level, message := "info", "Fixture: release passed readiness checks."
		if item.status == "failed" {
			level, message = "error", "Fixture: readiness timed out; previous release retained."
		}
		logs = append(logs, LogEntry{at.Add(time.Duration(item.duration) * time.Second), level, message})
		result = append(result, Deployment{item.id, item.app, item.name, item.version, item.env, item.status, "fixture", item.commit, item.message, at, item.duration, logs})
	}
	return result
}

func sampleEvents(t time.Time) []Event {
	return []Event{
		{"event-4", "commerce-api deployed", "v0.4.2 promoted to production", "succeeded", t.Add(-12 * time.Minute)},
		{"event-3", "Storage needs attention", "lab-backup-01 is at 76% capacity", "warning", t.Add(-25 * time.Minute)},
		{"event-2", "order-worker deployed", "Duplicate-event handling updated", "succeeded", t.Add(-48 * time.Minute)},
		{"event-1", "Readiness check failed", "payment-simulator retained v0.2.1", "failed", t.Add(-155 * time.Minute)},
	}
}

func sampleTraffic(t time.Time) []TrafficPoint {
	values := []int{118, 124, 110, 96, 101, 116, 152, 176, 164, 189, 220, 198, 182, 194, 224, 272, 254, 236, 248, 281, 312, 286, 264, 278, 304, 343, 326, 308, 334, 376, 362, 338, 352, 392, 428, 402, 380, 408, 446, 424, 396, 412, 458, 482, 452, 428, 464, 486}
	points := make([]TrafficPoint, len(values))
	for i, value := range values {
		points[i] = TrafficPoint{t.Add(time.Duration(i-len(values)+1) * 30 * time.Minute), value, 1 + (i*7)%5}
	}
	return points
}
