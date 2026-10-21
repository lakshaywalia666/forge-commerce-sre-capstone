// Runs the isolated PostgreSQL acceptance suite in a dedicated test image.
package main

import (
	"fmt"
	"os"
	"os/exec"

	"forge.local/lab/internal/runtimeconfig"
)

func main() {
	url, err := runtimeconfig.Secret("COMMERCE_ADMIN_DATABASE_URL")
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	password, err := runtimeconfig.Secret("COMMERCE_APP_PASSWORD")
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	command := exec.Command("/commerce.test", "-test.v", "-test.timeout=300s")
	command.Env = append(os.Environ(), "COMMERCE_TEST_ADMIN_DATABASE_URL="+url, "COMMERCE_APP_PASSWORD="+password)
	for _, name := range []string{"COMMERCE_JOBS_PASSWORD", "COMMERCE_TEST_RELAY_URL", "COMMERCE_TEST_WORKER_URL"} {
		if os.Getenv(name) != "" || os.Getenv(name+"_FILE") != "" {
			value, err := runtimeconfig.Secret(name)
			if err != nil {
				fmt.Fprintln(os.Stderr, err)
				os.Exit(1)
			}
			command.Env = append(command.Env, name+"="+value)
		}
	}
	command.Stdout, command.Stderr = os.Stdout, os.Stderr
	if err := command.Run(); err != nil {
		os.Exit(1)
	}
}
