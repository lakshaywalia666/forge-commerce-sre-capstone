// commerce-db runs schema changes using the owner connection. The API never
// receives this connection or its password.
package main

import (
	"context"
	"fmt"
	"os"
	"time"

	"forge.local/lab/internal/commerce"
	"forge.local/lab/internal/runtimeconfig"
	"github.com/jackc/pgx/v5/pgxpool"
)

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
func run() error {
	url, err := runtimeconfig.Secret("COMMERCE_ADMIN_DATABASE_URL")
	if err != nil {
		return err
	}
	password, err := runtimeconfig.Secret("COMMERCE_APP_PASSWORD")
	if err != nil {
		return err
	}
	ctx, cancel := context.WithTimeout(context.Background(), 45*time.Second)
	defer cancel()
	config, err := pgxpool.ParseConfig(url)
	if err != nil {
		return fmt.Errorf("invalid owner database configuration")
	}
	config.MaxConns = 2
	config.ConnConfig.ConnectTimeout = 5 * time.Second
	pool, err := pgxpool.NewWithConfig(ctx, config)
	if err != nil {
		return fmt.Errorf("could not create owner connection")
	}
	defer pool.Close()
	if err = pool.Ping(ctx); err != nil {
		return fmt.Errorf("commerce database is unavailable")
	}
	// Do not print driver errors: role setup and connection diagnostics can
	// include credentials. The library returns details for integration tests.
	if err = commerce.ApplyMigrations(ctx, pool); err != nil {
		return fmt.Errorf("migration failed: check the database is running and applied migration files have not changed")
	}
	if err = commerce.ConfigureRuntimeRole(ctx, pool, password); err != nil {
		return fmt.Errorf("runtime database role setup failed")
	}
	if os.Getenv("COMMERCE_JOBS_PASSWORD") != "" || os.Getenv("COMMERCE_JOBS_PASSWORD_FILE") != "" {
		jobsPassword, err := runtimeconfig.Secret("COMMERCE_JOBS_PASSWORD")
		if err != nil {
			return err
		}
		if err = commerce.ConfigureJobsRole(ctx, pool, jobsPassword); err != nil {
			return fmt.Errorf("jobs database role setup failed")
		}
	}
	if err = commerce.Seed(ctx, pool); err != nil {
		return fmt.Errorf("synthetic catalogue initialization failed")
	}
	fmt.Println("Commerce schema ready; existing stock and orders preserved.")
	return nil
}
