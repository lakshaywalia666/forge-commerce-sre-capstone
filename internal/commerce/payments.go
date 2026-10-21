package commerce

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"forge.local/lab/internal/telemetry"
	"go.opentelemetry.io/otel/trace"
	"io"
	"time"

	"github.com/jackc/pgx/v5"
)

var ErrPoison = errors.New("invalid payment event")

type Payment struct {
	ID        string    `json:"id"`
	OrderID   string    `json:"order_id"`
	Scenario  string    `json:"scenario"`
	Status    string    `json:"status"`
	Attempts  int       `json:"attempts"`
	UpdatedAt time.Time `json:"updated_at"`
}
type PaymentEvent struct {
	ID        string `json:"id"`
	PaymentID string `json:"payment_id"`
	OrderID   string `json:"order_id"`
	Type      string `json:"type"`
}

// Hooks are injected by isolated tests only. Production does not read fault
// environment variables or expose a fault endpoint.
type JobHooks struct{ AfterConfirm, AfterProvider, AfterCommit func() }

func (s *Store) Payment(ctx context.Context, orderID string) (*Payment, error) {
	if !uuidPattern.MatchString(orderID) {
		return nil, ErrInvalid
	}
	var exists bool
	if err := s.pool.QueryRow(ctx, "SELECT EXISTS(SELECT 1 FROM commerce.orders WHERE id=$1)", orderID).Scan(&exists); err != nil {
		return nil, err
	}
	if !exists {
		return nil, ErrNotFound
	}
	var p Payment
	err := s.pool.QueryRow(ctx, "SELECT id::text,order_id::text,scenario,status,attempts,updated_at FROM commerce.payments WHERE order_id=$1", orderID).Scan(&p.ID, &p.OrderID, &p.Scenario, &p.Status, &p.Attempts, &p.UpdatedAt)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, nil
	}
	return &p, err
}

// A confirmed publish is recorded only after the broker accepts it. A crash in
// that gap republishes the same event ID. A 30s unprocessed-event sweep also
// recovers valid tasks after broker data loss; PostgreSQL is authoritative.
func (s *Store) PublishOne(ctx context.Context, b *Broker, hooks JobHooks) (sent bool, err error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return false, err
	}
	defer tx.Rollback(context.Background())
	if _, err = tx.Exec(ctx, "SET LOCAL idle_in_transaction_session_timeout='15s'"); err != nil {
		return false, err
	}
	var event PaymentEvent
	var parent string
	err = tx.QueryRow(ctx, `SELECT e.id::text,e.payment_id::text,p.order_id::text,e.traceparent
 FROM commerce.outbox_events e JOIN commerce.payments p ON p.id=e.payment_id
 WHERE p.status='pending' AND e.available_at<=now()
 AND (e.published_at IS NULL OR e.published_at<now()-interval '30 seconds')
 AND NOT EXISTS(SELECT 1 FROM commerce.payment_inbox i WHERE i.event_id=e.id)
 ORDER BY e.available_at,e.id FOR UPDATE OF e SKIP LOCKED LIMIT 1`).Scan(&event.ID, &event.PaymentID, &event.OrderID, &parent)
	if errors.Is(err, pgx.ErrNoRows) {
		return false, nil
	}
	if err != nil {
		return false, err
	}
	ctx, finish := telemetry.Start(telemetry.Parent(ctx, parent), "payment publish", trace.SpanKindProducer)
	defer func() { finish(err) }()
	event.Type = "payment.requested.v1"
	body, err := json.Marshal(event)
	if err != nil {
		return false, err
	}
	if err = b.Publish(ctx, event.ID, body); err != nil {
		return false, err
	}
	if hooks.AfterConfirm != nil {
		hooks.AfterConfirm()
	}
	if _, err = tx.Exec(ctx, "UPDATE commerce.outbox_events SET published_at=now(),publish_attempts=publish_attempts+1 WHERE id=$1", event.ID); err != nil {
		return false, err
	}
	return true, tx.Commit(ctx)
}

func decodePaymentEvent(body []byte) (PaymentEvent, error) {
	var e PaymentEvent
	if len(body) > 1024 {
		return e, ErrPoison
	}
	d := json.NewDecoder(bytes.NewReader(body))
	d.DisallowUnknownFields()
	if d.Decode(&e) != nil || e.Type != "payment.requested.v1" || !uuidPattern.MatchString(e.ID) || !uuidPattern.MatchString(e.PaymentID) || !uuidPattern.MatchString(e.OrderID) {
		return e, ErrPoison
	}
	var extra any
	if !errors.Is(d.Decode(&extra), io.EOF) {
		return e, ErrPoison
	}
	return e, nil
}

// FakeCharge is a separate durable transaction, deliberately outside settlement.
// Its unique payment key models an idempotent provider, not a real payment API.
func (s *Store) fakeCharge(ctx context.Context, paymentID, scenario string, total int64) (outcome string, err error) {
	ctx, finish := telemetry.Start(ctx, "simulated provider transaction", trace.SpanKindClient)
	defer func() { finish(err) }()
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return "", err
	}
	defer tx.Rollback(context.Background())
	_, err = tx.Exec(ctx, `INSERT INTO commerce.fake_charges(payment_id,total_minor,currency,scenario) VALUES($1,$2,'INR',$3) ON CONFLICT(payment_id) DO NOTHING`, paymentID, total, scenario)
	if err != nil {
		return "", err
	}
	var storedTotal int64
	var storedScenario string
	var requests int
	err = tx.QueryRow(ctx, `SELECT total_minor,scenario,outcome,requests FROM commerce.fake_charges WHERE payment_id=$1 FOR UPDATE`, paymentID).Scan(&storedTotal, &storedScenario, &outcome, &requests)
	if err != nil {
		return "", err
	}
	if total != storedTotal || scenario != storedScenario {
		return "", ErrPoison
	}
	if outcome == "retry" {
		outcome = "approved"
		if scenario == "decline" {
			outcome = "declined"
		}
		if scenario == "always_fail" || (scenario == "retry_once" && requests == 0) {
			outcome = "retry"
		}
		_, err = tx.Exec(ctx, `UPDATE commerce.fake_charges SET outcome=$2,requests=requests+1,updated_at=now() WHERE payment_id=$1`, paymentID, outcome)
		if err != nil {
			return "", err
		}
	}
	if err = tx.Commit(ctx); err != nil {
		return "", err
	}
	return outcome, nil
}

func (s *Store) ProcessPayment(ctx context.Context, body []byte, hooks JobHooks) (outcome string, err error) {
	e, err := decodePaymentEvent(body)
	if err != nil {
		return "", err
	}
	ctx, finish := telemetry.Start(ctx, "payment settle", trace.SpanKindInternal)
	defer func() { finish(err) }()
	var scenario, status string
	var total int64
	var generation int
	var processed bool
	err = s.pool.QueryRow(ctx, `SELECT p.scenario,p.status,o.total_minor,e.generation,
 EXISTS(SELECT 1 FROM commerce.payment_inbox i WHERE i.event_id=e.id)
 FROM commerce.outbox_events e JOIN commerce.payments p ON p.id=e.payment_id JOIN commerce.orders o ON o.id=p.order_id
 WHERE e.id=$1 AND p.id=$2 AND o.id=$3 AND e.available_at<=now()`, e.ID, e.PaymentID, e.OrderID).Scan(&scenario, &status, &total, &generation, &processed)
	if errors.Is(err, pgx.ErrNoRows) {
		return "", ErrPoison
	}
	if err != nil {
		return "", err
	}
	if processed {
		return "duplicate", nil
	}
	result := "duplicate"
	if status == "pending" {
		result, err = s.fakeCharge(ctx, e.PaymentID, scenario, total)
		if err != nil {
			return "", err
		}
		if hooks.AfterProvider != nil {
			hooks.AfterProvider()
		}
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return "", err
	}
	defer tx.Rollback(context.Background())
	if _, err = tx.Exec(ctx, "SET LOCAL lock_timeout='5s'; SET LOCAL statement_timeout='8s'"); err != nil {
		return "", err
	}
	var attempts int
	if err = tx.QueryRow(ctx, "SELECT status,attempts FROM commerce.payments WHERE id=$1 FOR UPDATE", e.PaymentID).Scan(&status, &attempts); err != nil {
		return "", err
	}
	if err = tx.QueryRow(ctx, "SELECT EXISTS(SELECT 1 FROM commerce.payment_inbox WHERE event_id=$1)", e.ID).Scan(&processed); err != nil {
		return "", err
	}
	if processed {
		return "duplicate", nil
	}
	outcome = "duplicate"
	if status == "pending" {
		if generation != attempts {
			return "", ErrPoison
		}
		attempts++
		outcome = "succeeded"
		orderStatus := "confirmed"
		switch result {
		case "declined":
			outcome = "declined"
			orderStatus = "payment_failed"
		case "retry":
			outcome = "retry"
			orderStatus = "reserved"
			if attempts == 5 {
				outcome = "failed"
				orderStatus = "payment_failed"
			}
		}
		nextStatus := outcome
		if outcome == "retry" {
			nextStatus = "pending"
		}
		if _, err = tx.Exec(ctx, "UPDATE commerce.payments SET status=$2,attempts=$3,updated_at=now() WHERE id=$1", e.PaymentID, nextStatus, attempts); err != nil {
			return "", err
		}
		if _, err = tx.Exec(ctx, "UPDATE commerce.orders SET status=$2 WHERE id=$1", e.OrderID, orderStatus); err != nil {
			return "", err
		}
		if orderStatus == "payment_failed" {
			rows, err := tx.Query(ctx, "SELECT product_id::text,quantity FROM commerce.order_items WHERE order_id=$1 ORDER BY product_id", e.OrderID)
			if err != nil {
				return "", err
			}
			items := []ItemInput{}
			for rows.Next() {
				var i ItemInput
				if err = rows.Scan(&i.ProductID, &i.Quantity); err != nil {
					rows.Close()
					return "", err
				}
				items = append(items, i)
			}
			rows.Close()
			if err = rows.Err(); err != nil {
				return "", err
			}
			for _, i := range items {
				if _, err = tx.Exec(ctx, "UPDATE commerce.inventory SET available=available+$2,updated_at=now() WHERE product_id=$1", i.ProductID, i.Quantity); err != nil {
					return "", err
				}
			}
		}
		if outcome == "retry" {
			nextID, err := NewID()
			if err != nil {
				return "", err
			}
			if _, err = tx.Exec(ctx, `INSERT INTO commerce.outbox_events(id,payment_id,generation,available_at,traceparent) VALUES($1,$2,$3,now()+make_interval(secs=>$4),$5)`, nextID, e.PaymentID, attempts, float64(int64(1)<<(attempts-1)), telemetry.TraceParent(ctx)); err != nil {
				return "", err
			}
		}
	}
	if _, err = tx.Exec(ctx, "INSERT INTO commerce.payment_inbox(event_id,outcome) VALUES($1,$2)", e.ID, outcome); err != nil {
		return "", err
	}
	if err = tx.Commit(ctx); err != nil {
		return "", err
	}
	if hooks.AfterCommit != nil {
		hooks.AfterCommit()
	}
	return outcome, nil
}
