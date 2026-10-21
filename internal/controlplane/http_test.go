package controlplane

import (
	"bytes"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"
)

func TestReadEndpointsLabelDemoData(t *testing.T) {
	store := NewStore(time.Now)
	for _, route := range []string{"/healthz", "/api/v1/snapshot"} {
		t.Run(route, func(t *testing.T) {
			response := httptest.NewRecorder()
			Handler(store).ServeHTTP(response, httptest.NewRequest(http.MethodGet, route, nil))
			if response.Code != http.StatusOK {
				t.Fatalf("status = %d", response.Code)
			}
			if response.Header().Get("Cache-Control") != "no-store" {
				t.Fatal("snapshots must not be cached")
			}
			var body map[string]any
			if err := json.Unmarshal(response.Body.Bytes(), &body); err != nil {
				t.Fatal(err)
			}
			if body["mode"] != "demo" {
				t.Fatal("demo mode must be explicit")
			}
		})
	}
}

func TestSimulationRejectsInvalidInputs(t *testing.T) {
	valid := `{"app_id":"commerce-api","version":"v0.5.0","environment":"production","scenario":"success"}`
	tests := []struct {
		name, body, origin, key, contentType string
		status                               int
	}{
		{"cross-origin", valid, "https://untrusted.example", "request-0001", "application/json", 403},
		{"missing-key", valid, "", "", "application/json", 400},
		{"unknown-property", strings.TrimSuffix(valid, "}") + `,"command":"anything"}`, "", "request-0001", "application/json", 400},
		{"second-document", valid + ` {}`, "", "request-0001", "application/json", 400},
		{"invalid-version", strings.Replace(valid, "v0.5.0", "../../invalid", 1), "", "request-0001", "application/json", 400},
		{"unknown-application", strings.Replace(valid, "commerce-api", "not-enrolled", 1), "", "request-0001", "application/json", 400},
		{"wrong-content-type", valid, "", "request-0001", "text/plain", 415},
		{"oversize-body", `{"app_id":"` + strings.Repeat("a", 9000) + `"}`, "", "request-0001", "application/json", 400},
	}
	for _, test := range tests {
		t.Run(test.name, func(t *testing.T) {
			req := httptest.NewRequest(http.MethodPost, "/api/v1/simulations", strings.NewReader(test.body))
			req.Header.Set("Origin", test.origin)
			req.Header.Set("Idempotency-Key", test.key)
			req.Header.Set("Content-Type", test.contentType)
			response := httptest.NewRecorder()
			Handler(NewStore(time.Now)).ServeHTTP(response, req)
			if response.Code != test.status {
				t.Fatalf("status = %d, want %d: %s", response.Code, test.status, response.Body.String())
			}
		})
	}
}

func TestHTTPIdempotency(t *testing.T) {
	handler := Handler(NewStore(time.Now))
	input := SimulationRequest{"commerce-api", "v0.5.0", "production", "success"}
	body, _ := json.Marshal(input)
	var firstID string
	for i, status := range []int{201, 200} {
		req := httptest.NewRequest(http.MethodPost, "/api/v1/simulations", bytes.NewReader(body))
		req.Header.Set("Content-Type", "application/json")
		req.Header.Set("Idempotency-Key", "request-0001")
		response := httptest.NewRecorder()
		handler.ServeHTTP(response, req)
		if response.Code != status {
			t.Fatalf("status = %d, want %d", response.Code, status)
		}
		var result Deployment
		if err := json.Unmarshal(response.Body.Bytes(), &result); err != nil {
			t.Fatal(err)
		}
		if i == 0 {
			firstID = result.ID
		} else if firstID != result.ID {
			t.Fatal("retry created a second simulation")
		}
	}
}

func TestSimulationLifecycleAndFailedReleaseRetention(t *testing.T) {
	now := time.Date(2026, 10, 20, 12, 0, 0, 0, time.UTC)
	store := NewStore(func() time.Time { return now })
	input := SimulationRequest{"commerce-api", "v0.5.0", "production", "success"}
	created, _, err := store.Start(input, "request-0001")
	if err != nil {
		t.Fatal(err)
	}
	if created.Status != "queued" {
		t.Fatal("run must begin queued")
	}
	for _, step := range []struct {
		seconds int
		status  string
	}{{1, "building"}, {4, "deploying"}, {9, "succeeded"}} {
		now = created.CreatedAt.Add(time.Duration(step.seconds) * time.Second)
		if got := store.Snapshot().Deployments[0].Status; got != step.status {
			t.Fatalf("at %ds got %s", step.seconds, got)
		}
	}
	failed := input
	failed.Version = "v0.6.0"
	failed.Scenario = "health-check-failure"
	if _, _, err := store.Start(failed, "request-0002"); err != nil {
		t.Fatal(err)
	}
	now = now.Add(10 * time.Second)
	snapshot := store.Snapshot()
	if snapshot.Deployments[0].Status != "failed" {
		t.Fatal("failed scenario did not fail")
	}
	if snapshot.Applications[0].Version != "v0.5.0" {
		t.Fatalf("failed release replaced prior version: %s", snapshot.Applications[0].Version)
	}
	if snapshot.Applications[0].Status != "healthy" {
		t.Fatal("retained successful release should remain healthy")
	}
}

func TestConcurrentRetryHasOneOwner(t *testing.T) {
	store := NewStore(time.Now)
	input := SimulationRequest{"commerce-api", "v0.5.0", "production", "success"}
	var wg sync.WaitGroup
	for i := 0; i < 24; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			if _, _, err := store.Start(input, "shared-request-0001"); err != nil {
				t.Errorf("retry: %v", err)
			}
			_ = store.Snapshot()
		}()
	}
	wg.Wait()
	if len(store.Snapshot().Deployments) != len(sampleDeployments(store.started))+1 {
		t.Fatal("concurrent retries created more than one run")
	}
	changed := input
	changed.Version = "v0.6.0"
	if _, _, err := store.Start(changed, "shared-request-0001"); err != ErrKeyReuse {
		t.Fatalf("key reuse = %v", err)
	}
	if _, _, err := store.Start(input, "different-request"); err != ErrConflict {
		t.Fatalf("ownership conflict = %v", err)
	}
}

func TestOtherEnvironmentDoesNotReplaceProduction(t *testing.T) {
	now := time.Now()
	store := NewStore(func() time.Time { return now })
	_, _, err := store.Start(SimulationRequest{"commerce-api", "v99.0.0", "staging", "success"}, "staging-request")
	if err != nil {
		t.Fatal(err)
	}
	now = now.Add(10 * time.Second)
	if store.Snapshot().Applications[0].Version == "v99.0.0" {
		t.Fatal("staging run changed displayed production release")
	}
}
