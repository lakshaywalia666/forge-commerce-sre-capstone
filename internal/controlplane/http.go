package controlplane

import (
	"encoding/json"
	"errors"
	"io"
	"mime"
	"net/http"
	"time"
)

func Handler(store *Store) http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, r *http.Request) {
		writeJSON(w, http.StatusOK, map[string]any{"status": "ok", "service": "forge-api", "version": "0.1.0", "mode": "demo", "uptime_seconds": max(0, int(store.now().Sub(store.started).Seconds()))})
	})
	mux.HandleFunc("GET /api/v1/snapshot", func(w http.ResponseWriter, r *http.Request) {
		writeJSON(w, http.StatusOK, store.Snapshot())
	})
	mux.HandleFunc("POST /api/v1/simulations", func(w http.ResponseWriter, r *http.Request) {
		// This unauthenticated learning API is loopback-only. Reject browser
		// writes from other origins rather than treating CORS as authentication.
		origin := r.Header.Get("Origin")
		if origin != "" && origin != "http://127.0.0.1:5173" && origin != "http://localhost:5173" {
			writeError(w, http.StatusForbidden, "origin_denied", "This origin is not allowed to start a demo simulation.")
			return
		}
		mediaType, _, mediaErr := mime.ParseMediaType(r.Header.Get("Content-Type"))
		if mediaErr != nil || mediaType != "application/json" {
			writeError(w, http.StatusUnsupportedMediaType, "content_type", "Send application/json.")
			return
		}
		r.Body = http.MaxBytesReader(w, r.Body, 8192)
		decoder := json.NewDecoder(r.Body)
		decoder.DisallowUnknownFields()
		var input SimulationRequest
		if err := decoder.Decode(&input); err != nil {
			writeError(w, http.StatusBadRequest, "invalid_json", "Supply a single valid simulation request.")
			return
		}
		if err := decoder.Decode(&struct{}{}); err != io.EOF {
			writeError(w, http.StatusBadRequest, "invalid_json", "Only one JSON object is allowed.")
			return
		}
		deployment, replayed, err := store.Start(input, r.Header.Get("Idempotency-Key"))
		if err != nil {
			status, code := http.StatusBadRequest, "invalid_request"
			if errors.Is(err, ErrConflict) || errors.Is(err, ErrKeyReuse) {
				status, code = http.StatusConflict, "conflict"
			}
			if errors.Is(err, ErrCapacity) {
				status, code = http.StatusTooManyRequests, "session_full"
			}
			writeError(w, status, code, err.Error())
			return
		}
		status := http.StatusCreated
		if replayed {
			status = http.StatusOK
		}
		writeJSON(w, status, deployment)
	})
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("X-Content-Type-Options", "nosniff")
		w.Header().Set("Cache-Control", "no-store")
		mux.ServeHTTP(w, r)
	})
}

func writeJSON(w http.ResponseWriter, status int, body any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(body)
}

func writeError(w http.ResponseWriter, status int, code, message string) {
	writeJSON(w, status, map[string]any{"error": map[string]string{"code": code, "message": message}})
}

func NewDemoHandler() http.Handler { return Handler(NewStore(time.Now)) }
