package controlplane

import "time"

type Application struct {
	ID          string    `json:"id"`
	Name        string    `json:"name"`
	Description string    `json:"description"`
	Runtime     string    `json:"runtime"`
	Environment string    `json:"environment"`
	Status      string    `json:"status"`
	Version     string    `json:"version"`
	CPU         float64   `json:"cpu"`
	MemoryMB    int       `json:"memory_mb"`
	Replicas    int       `json:"replicas"`
	UpdatedAt   time.Time `json:"updated_at"`
}

type Server struct {
	ID         string  `json:"id"`
	Name       string  `json:"name"`
	Role       string  `json:"role"`
	Arch       string  `json:"arch"`
	OS         string  `json:"os"`
	Status     string  `json:"status"`
	CPU        float64 `json:"cpu"`
	MemoryUsed float64 `json:"memory_used_gb"`
	MemoryGB   float64 `json:"memory_gb"`
	DiskUsed   float64 `json:"disk_used_gb"`
	DiskGB     float64 `json:"disk_gb"`
	Workloads  int     `json:"workloads"`
}

type LogEntry struct {
	At      time.Time `json:"at"`
	Level   string    `json:"level"`
	Message string    `json:"message"`
}

type Deployment struct {
	ID          string     `json:"id"`
	AppID       string     `json:"app_id"`
	AppName     string     `json:"app_name"`
	Version     string     `json:"version"`
	Environment string     `json:"environment"`
	Status      string     `json:"status"`
	Scenario    string     `json:"scenario"`
	Commit      string     `json:"commit"`
	Message     string     `json:"message"`
	CreatedAt   time.Time  `json:"created_at"`
	Duration    int        `json:"duration_seconds"`
	Logs        []LogEntry `json:"logs"`
}

type Event struct {
	ID          string    `json:"id"`
	Title       string    `json:"title"`
	Description string    `json:"description"`
	Kind        string    `json:"kind"`
	At          time.Time `json:"at"`
}

type TrafficPoint struct {
	At       time.Time `json:"at"`
	Requests int       `json:"requests"`
	Errors   int       `json:"errors"`
}

type Snapshot struct {
	Mode         string         `json:"mode"`
	Workspace    string         `json:"workspace"`
	GeneratedAt  time.Time      `json:"generated_at"`
	StartedAt    time.Time      `json:"started_at"`
	Applications []Application  `json:"applications"`
	Servers      []Server       `json:"servers"`
	Deployments  []Deployment   `json:"deployments"`
	Activity     []Event        `json:"activity"`
	Traffic      []TrafficPoint `json:"traffic"`
}

type SimulationRequest struct {
	AppID       string `json:"app_id"`
	Version     string `json:"version"`
	Environment string `json:"environment"`
	Scenario    string `json:"scenario"`
}
