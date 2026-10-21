package runtimeconfig

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestSecretSourcesAndRedaction(t *testing.T) {
	const name = "FORGE_TEST_CREDENTIAL"
	t.Setenv(name, "")
	t.Setenv(name+"_FILE", "")
	if _, err := Secret(name); err == nil {
		t.Fatal("missing credential accepted")
	}
	t.Setenv(name, "test-value")
	if got, err := Secret(name); err != nil || got != "test-value" {
		t.Fatal("environment source failed")
	}
	file := filepath.Join(t.TempDir(), "sensitive-location")
	if err := os.WriteFile(file, []byte("file-value\n"), 0600); err != nil {
		t.Fatal(err)
	}
	t.Setenv(name+"_FILE", file)
	if _, err := Secret(name); err == nil {
		t.Fatal("ambiguous sources accepted")
	}
	t.Setenv(name, "")
	if got, err := Secret(name); err != nil || got != "file-value" {
		t.Fatal("mounted source failed")
	}
	t.Setenv(name+"_FILE", file+"-missing")
	_, err := Secret(name)
	if err == nil || strings.Contains(err.Error(), file) || strings.Contains(err.Error(), "file-value") {
		t.Fatal("unreadable credential was accepted or leaked")
	}
	if err := os.WriteFile(file, []byte("\n"), 0600); err != nil {
		t.Fatal(err)
	}
	t.Setenv(name+"_FILE", file)
	if _, err := Secret(name); err == nil {
		t.Fatal("blank credential accepted")
	}
}
