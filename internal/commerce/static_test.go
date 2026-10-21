package commerce

import (
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"
)

func TestStorefrontReleaseBoundary(t *testing.T) {
	dir := t.TempDir()
	for name, body := range map[string]string{"index.html": "<html>Forge</html>", "assets/app-123.js": "console.log('forge')", ".secret": "private"} {
		file := filepath.Join(dir, name)
		if err := os.MkdirAll(filepath.Dir(file), 0755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(file, []byte(body), 0600); err != nil {
			t.Fatal(err)
		}
	}
	api := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(202) })
	handler, closeFiles, err := WithStorefront(api, dir)
	if err != nil {
		t.Fatal(err)
	}
	defer closeFiles()
	for _, tc := range []struct {
		method, path string
		status       int
	}{
		{"GET", "/", 200}, {"HEAD", "/", 200}, {"GET", "/assets/app-123.js", 200},
		{"GET", "/api/v1/products", 202}, {"POST", "/api/v1/orders", 202}, {"GET", "/readyz", 202},
		{"GET", "/assets/", 404}, {"GET", "/.secret", 404}, {"GET", "/../.secret", 404},
		{"GET", "/missing", 404}, {"GET", "/assets/../index.html", 404}, {"POST", "/", 405},
	} {
		w := httptest.NewRecorder()
		handler.ServeHTTP(w, httptest.NewRequest(tc.method, tc.path, nil))
		if w.Code != tc.status {
			t.Errorf("%s %s = %d, want %d", tc.method, tc.path, w.Code, tc.status)
		}
	}
	w := httptest.NewRecorder()
	handler.ServeHTTP(w, httptest.NewRequest("GET", "/assets/app-123.js", nil))
	if w.Header().Get("Content-Security-Policy") == "" || w.Header().Get("Cache-Control") != "public, max-age=31536000, immutable" {
		t.Fatal("missing release headers")
	}
}

func TestStorefrontRejectsSymlinkEscape(t *testing.T) {
	dir := t.TempDir()
	outside := filepath.Join(t.TempDir(), "outside.txt")
	if err := os.WriteFile(outside, []byte("outside"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "index.html"), []byte("Forge"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink(outside, filepath.Join(dir, "leak.txt")); err != nil {
		t.Skip("symlink creation unavailable: ", err)
	}
	handler, closeFiles, err := WithStorefront(http.NotFoundHandler(), dir)
	if err != nil {
		t.Fatal(err)
	}
	defer closeFiles()
	w := httptest.NewRecorder()
	handler.ServeHTTP(w, httptest.NewRequest("GET", "/leak.txt", nil))
	if w.Code != 404 {
		t.Fatalf("symlink escape returned %d", w.Code)
	}
}
