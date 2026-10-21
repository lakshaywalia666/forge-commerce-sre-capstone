package commerce

import (
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestStorefrontOrigin(t *testing.T) {
	for _, origin := range []string{"", "http://127.0.0.1:8081", "http://localhost:8081", "http://127.0.0.1:5174", "http://localhost:5174"} {
		if !allowedOrigin(origin) {
			t.Errorf("rejected local commerce origin %q", origin)
		}
	}
	for _, origin := range []string{"null", "https://example.org", "http://127.0.0.1:5173", "http://localhost:5174.evil.example", "http://192.168.1.2:5174"} {
		if allowedOrigin(origin) {
			t.Errorf("accepted unrelated origin %q", origin)
		}
	}
}

func TestHTTPSOriginConfiguration(t *testing.T) {
	for _, origin := range []string{"", "https://forge.example.test", "https://forge.example.test:8443"} {
		if _, err := originPolicy(origin); err != nil {
			t.Errorf("rejected canonical origin %q: %v", origin, err)
		}
	}
	for _, origin := range []string{
		"*", "null", "http://forge.example.test", "https://Forge.example.test",
		"https://forge.example.test/", "https://forge.example.test/path",
		"https://forge.example.test?", "https://forge.example.test#fragment",
		"https://user@forge.example.test", "https://forge.example.test:443",
		"https://forge.example.test:08443", "https://forge.example.test:0", "https://forge.example.test:65536",
		"https://forge.example.test,https://other.test", "https://forge..test",
		"https://-forge.test", "https://forge-.test", "https://forge.test.",
		" https://forge.test", "https://forge.test\n", "https://" + strings.Repeat("a", 64) + ".test",
	} {
		if _, err := HandlerWithPublicOrigin(nil, nil, "test", origin); err == nil {
			t.Errorf("accepted invalid configuration %q", origin)
		}
	}
}

func TestHTTPSBrowserOriginBoundary(t *testing.T) {
	origin := "https://forge.example.test"
	logger := slog.New(slog.NewTextHandler(io.Discard, nil))
	h, err := HandlerWithPublicOrigin(nil, logger, "test", origin)
	if err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct {
		name    string
		origins []string
		want    int
	}{
		{"exact HTTPS", []string{origin}, http.StatusBadRequest},
		{"local dev retained", []string{"http://localhost:5174"}, http.StatusBadRequest},
		{"CLI retained", nil, http.StatusBadRequest},
		{"unrelated", []string{"https://other.test"}, http.StatusForbidden},
		{"suffix spoof", []string{origin + ".evil.test"}, http.StatusForbidden},
		{"port spoof", []string{origin + ":8443"}, http.StatusForbidden},
		{"scheme spoof", []string{"http://forge.example.test"}, http.StatusForbidden},
		{"opaque origin", []string{"null"}, http.StatusForbidden},
		{"duplicate origins", []string{origin, "https://other.test"}, http.StatusForbidden},
	} {
		t.Run(tc.name, func(t *testing.T) {
			r := httptest.NewRequest(http.MethodPost, origin+"/api/v1/orders", strings.NewReader("{}"))
			r.Header.Set("Content-Type", "application/json")
			for _, value := range tc.origins {
				r.Header.Add("Origin", value)
			}
			// Spoofed proxy headers must never broaden the configured allowlist.
			r.Header.Set("X-Forwarded-Host", "other.test")
			r.Header.Set("X-Forwarded-Proto", "https")
			r.Header.Set("Forwarded", "host=other.test;proto=https")
			w := httptest.NewRecorder()
			h.ServeHTTP(w, r)
			if w.Code != tc.want {
				t.Fatalf("status=%d want=%d body=%s", w.Code, tc.want, w.Body.String())
			}
		})
	}
	// An unconfigured deployment must keep rejecting non-local browser origins.
	local := Handler(nil, logger, "local")
	r := httptest.NewRequest(http.MethodPost, origin+"/api/v1/orders", nil)
	r.Header.Set("Origin", origin)
	w := httptest.NewRecorder()
	local.ServeHTTP(w, r)
	if w.Code != http.StatusForbidden {
		t.Fatalf("unconfigured origin status=%d", w.Code)
	}
}
