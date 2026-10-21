package commerce

import (
	"context"
	"errors"
	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"
)

func ConfigureJobsRole(ctx context.Context, pool *pgxpool.Pool, password string) error {
	if len(password) < 32 || len(password) > 128 {
		return errors.New("invalid jobs password length")
	}
	tx, err := pool.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(context.Background())
	if _, err = tx.Exec(ctx, "SELECT pg_advisory_xact_lock($1)", migrationLock+2); err != nil {
		return err
	}
	var exists bool
	if err = tx.QueryRow(ctx, "SELECT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='forge_jobs')").Scan(&exists); err != nil {
		return err
	}
	verb := "CREATE"
	if exists {
		verb = "ALTER"
	}
	var statement string
	if err = tx.QueryRow(ctx, "SELECT format('"+verb+" ROLE forge_jobs WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD %L',$1::text)", password).Scan(&statement); err != nil {
		return err
	}
	if _, err = tx.Exec(ctx, statement); err != nil {
		return err
	}
	var database string
	if err = tx.QueryRow(ctx, "SELECT current_database()").Scan(&database); err != nil {
		return err
	}
	if _, err = tx.Exec(ctx, "GRANT CONNECT ON DATABASE "+pgx.Identifier{database}.Sanitize()+" TO forge_jobs"); err != nil {
		return err
	}
	_, err = tx.Exec(ctx, `GRANT USAGE ON SCHEMA commerce TO forge_jobs;
 GRANT SELECT ON commerce.schema_migrations,commerce.orders,commerce.order_items,commerce.payments,commerce.outbox_events,commerce.payment_inbox,commerce.fake_charges TO forge_jobs;
 GRANT UPDATE(status) ON commerce.orders TO forge_jobs;
 GRANT SELECT,UPDATE(available,updated_at) ON commerce.inventory TO forge_jobs;
 GRANT UPDATE(status,attempts,updated_at) ON commerce.payments TO forge_jobs;
 GRANT INSERT(id,payment_id,generation,available_at,traceparent),UPDATE(published_at,publish_attempts) ON commerce.outbox_events TO forge_jobs;
 GRANT INSERT ON commerce.payment_inbox TO forge_jobs;
 GRANT INSERT,UPDATE(outcome,requests,updated_at) ON commerce.fake_charges TO forge_jobs;`)
	if err != nil {
		return err
	}
	return tx.Commit(ctx)
}
