package commerce

import "testing"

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
