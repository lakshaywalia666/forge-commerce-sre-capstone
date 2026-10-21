package commerce

import (
	"context"
	"crypto/sha256"
	"embed"
	"encoding/hex"
	"errors"
	"fmt"
	"io/fs"
	"slices"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"
)

//go:embed migrations/*.sql seed.sql
var sqlFiles embed.FS

const migrationLock int64 = 77238289024257

func ApplyMigrations(ctx context.Context, pool *pgxpool.Pool) error {
	conn, err := pool.Acquire(ctx)
	if err != nil {
		return err
	}
	defer conn.Release()
	if _, err = conn.Exec(ctx, "SELECT pg_advisory_lock($1)", migrationLock); err != nil {
		return err
	}
	defer func() {
		cleanup, cancel := context.WithTimeout(context.Background(), 3*time.Second)
		defer cancel()
		if _, err := conn.Exec(cleanup, "SELECT pg_advisory_unlock($1)", migrationLock); err != nil {
			// Never return a connection carrying a session lock to the pool.
			_ = conn.Conn().Close(cleanup)
		}
	}()
	_, err = conn.Exec(ctx, `CREATE SCHEMA IF NOT EXISTS commerce;
CREATE TABLE IF NOT EXISTS commerce.schema_migrations (
version text PRIMARY KEY, checksum text NOT NULL, applied_at timestamptz NOT NULL DEFAULT now());`)
	if err != nil {
		return err
	}
	names, err := fs.Glob(sqlFiles, "migrations/*.sql")
	if err != nil {
		return err
	}
	slices.Sort(names)
	known := map[string]string{}
	for _, name := range names {
		body, _ := sqlFiles.ReadFile(name)
		hash := sha256.Sum256(body)
		known[name] = hex.EncodeToString(hash[:])
	}
	rows, err := conn.Query(ctx, "SELECT version, checksum FROM commerce.schema_migrations")
	if err != nil {
		return err
	}
	for rows.Next() {
		var name, checksum string
		if err = rows.Scan(&name, &checksum); err != nil {
			rows.Close()
			return err
		}
		if expected, exists := known[name]; !exists || checksum != expected {
			rows.Close()
			return fmt.Errorf("migration history mismatch for %s; refusing to continue", name)
		}
	}
	rows.Close()
	if err = rows.Err(); err != nil {
		return err
	}
	for _, name := range names {
		var exists bool
		if err = conn.QueryRow(ctx, "SELECT EXISTS (SELECT 1 FROM commerce.schema_migrations WHERE version=$1)", name).Scan(&exists); err != nil {
			return err
		}
		if exists {
			continue
		}
		tx, err := conn.Begin(ctx)
		if err != nil {
			return err
		}
		body, _ := sqlFiles.ReadFile(name)
		if _, err = tx.Exec(ctx, string(body)); err == nil {
			_, err = tx.Exec(ctx, "INSERT INTO commerce.schema_migrations(version, checksum) VALUES($1,$2)", name, known[name])
		}
		if err != nil {
			_ = tx.Rollback(ctx)
			return fmt.Errorf("apply %s: %w", name, err)
		}
		if err = tx.Commit(ctx); err != nil {
			return err
		}
	}
	return nil
}

// ConfigureRuntimeRole executes as the migration owner. Passwords are quoted by
// PostgreSQL itself, never interpolated or logged by the launcher.
func ConfigureRuntimeRole(ctx context.Context, pool *pgxpool.Pool, password string) error {
	if len(password) < 32 || len(password) > 128 {
		return errors.New("runtime password must have 32-128 characters")
	}
	tx, err := pool.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(context.Background())
	if _, err = tx.Exec(ctx, "SELECT pg_advisory_xact_lock($1)", migrationLock+1); err != nil {
		return err
	}
	var exists bool
	if err = tx.QueryRow(ctx, "SELECT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='forge_app')").Scan(&exists); err != nil {
		return err
	}
	verb := "CREATE"
	if exists {
		verb = "ALTER"
	}
	var statement string
	if err = tx.QueryRow(ctx, "SELECT format('"+verb+" ROLE forge_app WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD %L', $1::text)", password).Scan(&statement); err != nil {
		return err
	}
	if _, err = tx.Exec(ctx, statement); err != nil {
		return err
	}
	var database string
	if err = tx.QueryRow(ctx, "SELECT current_database()").Scan(&database); err != nil {
		return err
	}
	db := pgx.Identifier{database}.Sanitize()
	if _, err = tx.Exec(ctx, "REVOKE ALL ON DATABASE "+db+" FROM PUBLIC; GRANT CONNECT ON DATABASE "+db+" TO forge_app"); err != nil {
		return err
	}
	_, err = tx.Exec(ctx, `REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA commerce TO forge_app;
GRANT SELECT ON commerce.products, commerce.schema_migrations TO forge_app;
GRANT SELECT, UPDATE(available, updated_at) ON commerce.inventory TO forge_app;
GRANT SELECT ON commerce.orders, commerce.payments TO forge_app;
REVOKE INSERT ON commerce.orders FROM forge_app;
GRANT INSERT(id,currency,total_minor) ON commerce.orders TO forge_app;
GRANT SELECT, INSERT ON commerce.order_items, commerce.order_requests TO forge_app;
GRANT INSERT(id,order_id,scenario) ON commerce.payments TO forge_app;
GRANT INSERT(id,payment_id,generation,traceparent) ON commerce.outbox_events TO forge_app;`)
	if err != nil {
		return err
	}
	return tx.Commit(ctx)
}

func Seed(ctx context.Context, pool *pgxpool.Pool) error {
	body, err := sqlFiles.ReadFile("seed.sql")
	if err != nil {
		return err
	}
	tx, err := pool.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(context.Background())
	if _, err = tx.Exec(ctx, string(body)); err != nil {
		return err
	}
	return tx.Commit(ctx)
}
