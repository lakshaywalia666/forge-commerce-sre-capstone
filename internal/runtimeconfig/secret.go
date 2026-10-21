// Package runtimeconfig reads operational settings without logging secrets.
package runtimeconfig

import (
	"fmt"
	"os"
	"strings"
)

// Secret accepts either NAME or NAME_FILE. Both forms together are rejected so
// a stale environment value cannot silently override a mounted credential.
func Secret(name string) (string, error) {
	value, file := os.Getenv(name), os.Getenv(name+"_FILE")
	if value != "" && file != "" {
		return "", fmt.Errorf("configure only one source for %s", name)
	}
	if file != "" {
		data, err := os.ReadFile(file)
		if err != nil {
			return "", fmt.Errorf("could not read credential file for %s", name)
		}
		value = string(data)
	}
	value = strings.TrimSpace(value)
	if value == "" {
		return "", fmt.Errorf("%s or its credential file is required", name)
	}
	return value, nil
}
