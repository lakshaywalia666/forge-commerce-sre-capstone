package commerce

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"log/slog"
	"mime"
	"net/http"
	"net/url"
	"regexp"
	"strconv"
	"strings"
	"time"

	"forge.local/lab/internal/telemetry"
)

// Handler retains the local development origin policy.
func Handler(store *Store, logger *slog.Logger, instanceID string) http.Handler {
	return handler(store, logger, instanceID, allowedOrigin)
}

// HandlerWithPublicOrigin adds one operator-selected HTTPS origin. Neither Host
// nor proxy-supplied headers are authority for accepting browser writes.
func HandlerWithPublicOrigin(store *Store, logger *slog.Logger, instanceID, origin string) (http.Handler, error) {
	allowed, err := originPolicy(origin)
	if err != nil {
		return nil, err
	}
	return handler(store, logger, instanceID, allowed), nil
}

func handler(store *Store, logger *slog.Logger, instanceID string, allowOrigin func(string) bool) http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, r *http.Request) {
		writeJSON(w, http.StatusOK, map[string]any{"status": "ok", "service": "forge-commerce", "instance_id": instanceID})
	})
	mux.HandleFunc("GET /readyz", func(w http.ResponseWriter, r *http.Request) {
		ctx, cancel := context.WithTimeout(r.Context(), 2*time.Second)
		defer cancel()
		if err := store.Ready(ctx); err != nil {
			writeError(w, http.StatusServiceUnavailable, "not_ready", "commerce database is not ready")
			return
		}
		writeJSON(w, http.StatusOK, map[string]any{"status": "ready", "instance_id": instanceID})
	})
	mux.HandleFunc("GET /api/v1/products", func(w http.ResponseWriter, r *http.Request) {
		ctx, cancel := context.WithTimeout(r.Context(), 5*time.Second)
		defer cancel()
		products, err := store.Products(ctx)
		if err != nil {
			respondError(w, logger, err)
			return
		}
		writeJSON(w, http.StatusOK, map[string]any{"products": products})
	})
	mux.HandleFunc("GET /api/v1/orders/{id}", func(w http.ResponseWriter, r *http.Request) {
		ctx, cancel := context.WithTimeout(r.Context(), 5*time.Second)
		defer cancel()
		order, err := store.Order(ctx, r.PathValue("id"))
		if err != nil {
			respondError(w, logger, err)
			return
		}
		writeJSON(w, http.StatusOK, map[string]any{"order": order})
	})
	mux.HandleFunc("GET /api/v1/orders/{id}/payment", func(w http.ResponseWriter, r *http.Request) {
		ctx, cancel := context.WithTimeout(r.Context(), 5*time.Second)
		defer cancel()
		payment, err := store.Payment(ctx, r.PathValue("id"))
		if err != nil {
			respondError(w, logger, err)
			return
		}
		writeJSON(w, http.StatusOK, map[string]any{"payment": payment, "simulated": true})
	})
	mux.HandleFunc("POST /api/v1/orders", func(w http.ResponseWriter, r *http.Request) {
		origin := r.Header.Get("Origin")
		if len(r.Header.Values("Origin")) > 1 || !allowOrigin(origin) {
			writeError(w, http.StatusForbidden, "origin_rejected", "use the configured commerce storefront origin")
			return
		}
		mediaType, _, err := mime.ParseMediaType(r.Header.Get("Content-Type"))
		if err != nil || mediaType != "application/json" {
			writeError(w, http.StatusUnsupportedMediaType, "json_required", "Content-Type must be application/json")
			return
		}
		key := r.Header.Get("Idempotency-Key")
		if !keyPattern.MatchString(key) {
			writeError(w, http.StatusBadRequest, "invalid_key", "Idempotency-Key must contain 8-128 letters, numbers, underscores or hyphens")
			return
		}
		r.Body = http.MaxBytesReader(w, r.Body, 16*1024)
		defer r.Body.Close()
		decoder := json.NewDecoder(r.Body)
		decoder.DisallowUnknownFields()
		var input OrderInput
		if err = decoder.Decode(&input); err != nil {
			writeError(w, http.StatusBadRequest, "invalid_json", "supply a JSON order containing only items, product_id and quantity")
			return
		}
		var extra any
		if err = decoder.Decode(&extra); !errors.Is(err, io.EOF) {
			writeError(w, http.StatusBadRequest, "invalid_json", "supply exactly one JSON order")
			return
		}
		ctx, cancel := context.WithTimeout(r.Context(), 10*time.Second)
		defer cancel()
		order, replayed, err := store.CreateOrder(ctx, input, key)
		if err != nil {
			respondError(w, logger, err)
			return
		}
		status := http.StatusCreated
		w.Header().Set("Idempotency-Replayed", "false")
		if replayed {
			status = http.StatusOK
			w.Header().Set("Idempotency-Replayed", "true")
		}
		w.Header().Set("Location", "/api/v1/orders/"+order.ID)
		writeJSON(w, status, map[string]any{"order": order, "idempotency": map[string]bool{"replayed": replayed}})
	})
	observed := telemetry.HTTP(mux, logger)
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Cache-Control", "no-store")
		w.Header().Set("X-Content-Type-Options", "nosniff")
		observed.ServeHTTP(w, r)
	})
}

func allowedOrigin(origin string) bool {
	switch origin {
	case "", "http://127.0.0.1:8081", "http://localhost:8081", "http://127.0.0.1:5174", "http://localhost:5174":
		return true
	default:
		return false
	}
}

var httpsOriginPattern = regexp.MustCompile(`^https://[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?(?::[0-9]{1,5})?$`)

func originPolicy(origin string) (func(string) bool, error) {
	if origin == "" {
		return allowedOrigin, nil
	}
	u, err := url.Parse(origin)
	if err != nil || !httpsOriginPattern.MatchString(origin) || len(u.Hostname()) > 253 {
		return nil, errors.New("COMMERCE_PUBLIC_ORIGIN must be one canonical HTTPS DNS origin without a path")
	}
	for _, label := range strings.Split(u.Hostname(), ".") {
		if len(label) == 0 || len(label) > 63 || label[0] == '-' || label[len(label)-1] == '-' {
			return nil, errors.New("COMMERCE_PUBLIC_ORIGIN contains an invalid DNS label")
		}
	}
	if port := u.Port(); port != "" {
		n, err := strconv.Atoi(port)
		if err != nil || n < 1 || n > 65535 || n == 443 || strconv.Itoa(n) != port {
			return nil, errors.New("COMMERCE_PUBLIC_ORIGIN must omit the default HTTPS port and use a canonical port")
		}
	}
	return func(candidate string) bool { return allowedOrigin(candidate) || candidate == origin }, nil
}

func respondError(w http.ResponseWriter, logger *slog.Logger, err error) {
	switch {
	case errors.Is(err, ErrInvalid):
		writeError(w, 400, "invalid_order", ErrInvalid.Error())
	case errors.Is(err, ErrNotFound):
		writeError(w, 404, "not_found", ErrNotFound.Error())
	case errors.Is(err, ErrOutOfStock):
		writeError(w, 409, "out_of_stock", ErrOutOfStock.Error())
	case errors.Is(err, ErrKeyConflict):
		writeError(w, 409, "idempotency_conflict", ErrKeyConflict.Error())
	default:
		// SQL errors can contain request values. Do not put raw errors or keys in logs.
		logger.Warn("commerce database request failed", "retryable", true)
		w.Header().Set("Retry-After", "1")
		writeError(w, 503, "temporarily_unavailable", "retry this request with the same Idempotency-Key; the previous commit may have succeeded")
	}
}
func writeError(w http.ResponseWriter, status int, code, message string) {
	writeJSON(w, status, map[string]any{"error": map[string]string{"code": code, "message": message}})
}
func writeJSON(w http.ResponseWriter, status int, value any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(value)
}
