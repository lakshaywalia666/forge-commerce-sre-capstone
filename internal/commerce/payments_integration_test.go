package commerce

import (
	"context"
	"encoding/json"
	"errors"
	"forge.local/lab/internal/telemetry"
	"github.com/jackc/pgx/v5/pgxpool"
	"net/url"
	"os"
	"os/exec"
	"reflect"
	"sync"
	"testing"
	"time"
)

// The helper process is compiled only in the test image, never the app image.
func TestPaymentCrashChild(t *testing.T) {
	point := os.Getenv("FORGE_CRASH_CHILD")
	if point == "" {
		t.Skip("isolated crash driver")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancel()
	s, err := Open(ctx, os.Getenv("FORGE_CRASH_DATABASE"))
	if err != nil {
		os.Exit(87)
	}
	defer s.Close()
	crash := func() { os.Exit(86) }
	if point == "confirm" {
		b, err := OpenBroker(os.Getenv("FORGE_CRASH_BROKER"), true)
		if err != nil {
			os.Exit(88)
		}
		defer b.Close()
		if _, err = s.PublishOne(ctx, b, JobHooks{AfterConfirm: crash}); err != nil {
			os.Exit(89)
		}
	} else {
		b, err := OpenBroker(os.Getenv("FORGE_CRASH_BROKER"), false)
		if err != nil {
			os.Exit(88)
		}
		defer b.Close()
		deliveries, err := b.Deliveries(ctx)
		if err != nil {
			os.Exit(89)
		}
		select {
		case d := <-deliveries:
			hooks := JobHooks{AfterProvider: crash}
			if point == "commit" {
				hooks = JobHooks{AfterCommit: crash}
			}
			if _, err = s.ProcessPayment(ctx, d.Body, hooks); err != nil {
				os.Exit(90)
			}
		case <-ctx.Done():
			os.Exit(91)
		}
	}
	os.Exit(92)
}

func testPayments(t *testing.T, owner *pgxpool.Pool, app *Store, appURL, password string, product func(*testing.T, int) string) {
	ctx := context.Background()
	jobsPassword := os.Getenv("COMMERCE_JOBS_PASSWORD")
	if jobsPassword == "" {
		jobsPassword = password
	}
	if err := ConfigureJobsRole(ctx, owner, jobsPassword); err != nil {
		t.Fatal(err)
	}
	u, _ := url.Parse(appURL)
	u.User = url.UserPassword("forge_jobs", jobsPassword)
	jobsURL := u.String()
	jobs, err := Open(ctx, jobsURL)
	if err != nil {
		t.Fatal(err)
	}
	defer jobs.Close()
	count := func(query string, args ...any) int {
		t.Helper()
		var n int
		if err := owner.QueryRow(ctx, query, args...).Scan(&n); err != nil {
			t.Fatal(err)
		}
		return n
	}
	newOrder := func(scenario string) (Order, OrderInput, []byte, string) {
		t.Helper()
		pid := product(t, 10)
		input := OrderInput{Items: []ItemInput{{pid, 1}}, FakePayment: scenario}
		key, _ := NewID()
		o, _, err := app.CreateOrder(ctx, input, key)
		if err != nil {
			t.Fatal(err)
		}
		var event PaymentEvent
		if err = owner.QueryRow(ctx, `SELECT e.id::text,p.id::text,p.order_id::text FROM commerce.outbox_events e JOIN commerce.payments p ON p.id=e.payment_id WHERE p.order_id=$1`, o.ID).Scan(&event.ID, &event.PaymentID, &event.OrderID); err != nil {
			t.Fatal(err)
		}
		event.Type = "payment.requested.v1"
		body, _ := json.Marshal(event)
		return o, input, body, key
	}
	assertState := func(o Order, status string, attempts, stock int) {
		t.Helper()
		p, err := app.Payment(ctx, o.ID)
		if err != nil || p == nil || p.Status != status || p.Attempts != attempts {
			t.Fatalf("payment status=%v err=%v", p, err)
		}
		if got := count("SELECT available FROM commerce.inventory WHERE product_id=$1", o.Items[0].ProductID); got != stock {
			t.Fatalf("stock=%d want=%d", got, stock)
		}
	}
	t.Run("trace_context_commits_with_order_and_survives_retry", func(t *testing.T) {
		original := ctx
		parent := "00-0123456789abcdef0123456789abcdef-0123456789abcdef-01"
		ctx = telemetry.Parent(ctx, parent)
		defer func() { ctx = original }()
		o, _, body, _ := newOrder("retry_once")
		var stored string
		if err := owner.QueryRow(ctx, `SELECT e.traceparent FROM commerce.outbox_events e JOIN commerce.payments p ON p.id=e.payment_id WHERE p.order_id=$1`, o.ID).Scan(&stored); err != nil || stored != parent {
			t.Fatal("durable trace context missing", err)
		}
		if _, err := jobs.ProcessPayment(ctx, body, JobHooks{}); err != nil {
			t.Fatal(err)
		}
		if n := count(`SELECT count(*) FROM commerce.outbox_events e JOIN commerce.payments p ON p.id=e.payment_id WHERE p.order_id=$1 AND e.traceparent=$2`, o.ID, parent); n != 2 {
			t.Fatal("retry did not carry the trace context", n)
		}
		var next PaymentEvent
		if err := json.Unmarshal(body, &next); err != nil {
			t.Fatal(err)
		}
		if err := owner.QueryRow(ctx, `SELECT e.id::text FROM commerce.outbox_events e JOIN commerce.payments p ON p.id=e.payment_id WHERE p.order_id=$1 AND e.generation=1`, o.ID).Scan(&next.ID); err != nil {
			t.Fatal(err)
		}
		time.Sleep(1100 * time.Millisecond)
		nextBody, _ := json.Marshal(next)
		if result, err := jobs.ProcessPayment(ctx, nextBody, JobHooks{}); err != nil || result != "succeeded" {
			t.Fatal("trace test retry did not settle", err)
		}
	})
	t.Run("reservation_outbox_is_atomic_and_runtime_cannot_settle", func(t *testing.T) {
		o, _, _, _ := newOrder("approve")
		if count("SELECT count(*) FROM commerce.outbox_events e JOIN commerce.payments p ON p.id=e.payment_id WHERE p.order_id=$1", o.ID) != 1 {
			t.Fatal("missing or duplicate outbox")
		}
		for _, q := range []string{"UPDATE commerce.payments SET status='succeeded'", "UPDATE commerce.orders SET status='confirmed'", "UPDATE commerce.outbox_events SET published_at=now()", "DELETE FROM commerce.payment_inbox", "UPDATE commerce.fake_charges SET outcome='approved'"} {
			if _, err := app.pool.Exec(ctx, q); err == nil {
				t.Fatal("API role accepted settlement mutation")
			}
		}
		for _, q := range []string{"CREATE TABLE public.forbidden_jobs(id int)", "UPDATE commerce.products SET unit_price_minor=0", "DELETE FROM commerce.orders", "UPDATE commerce.schema_migrations SET checksum='bad'"} {
			if _, err := jobs.pool.Exec(ctx, q); err == nil {
				t.Fatal("jobs role accepted owner mutation")
			}
		}
		before := count("SELECT count(*) FROM commerce.outbox_events")
		id := product(t, 0)
		if _, _, err := app.CreateOrder(ctx, OrderInput{Items: []ItemInput{{id, 1}}}, "rollback-payments"); !errors.Is(err, ErrOutOfStock) {
			t.Fatal("expected reservation rollback")
		}
		if count("SELECT count(*) FROM commerce.outbox_events") != before {
			t.Fatal("rolled back cart leaked event")
		}
	})
	t.Run("32_duplicate_deliveries_one_effect_and_immutable_post_receipt", func(t *testing.T) {
		o, input, body, key := newOrder("approve")
		var wg sync.WaitGroup
		failures := make(chan error, 32)
		for range 32 {
			wg.Add(1)
			go func() { defer wg.Done(); _, err := jobs.ProcessPayment(ctx, body, JobHooks{}); failures <- err }()
		}
		wg.Wait()
		close(failures)
		for err := range failures {
			if err != nil {
				t.Fatal(err)
			}
		}
		assertState(o, "succeeded", 1, 9)
		if count("SELECT requests FROM commerce.fake_charges WHERE payment_id=(SELECT id FROM commerce.payments WHERE order_id=$1)", o.ID) != 1 {
			t.Fatal("provider charged more than once")
		}
		current, err := app.Order(ctx, o.ID)
		if err != nil || current.Status != "confirmed" {
			t.Fatal("order did not settle")
		}
		replay, replayed, err := app.CreateOrder(ctx, input, key)
		if err != nil || !replayed || !reflect.DeepEqual(o, replay) {
			t.Fatal("POST did not replay original reservation receipt")
		}
		input.FakePayment = "decline"
		if _, _, err = app.CreateOrder(ctx, input, key); !errors.Is(err, ErrKeyConflict) {
			t.Fatal("changed scenario accepted under old key")
		}
	})
	t.Run("decline_restocks_once", func(t *testing.T) {
		o, _, body, _ := newOrder("decline")
		for range 3 {
			if _, err := jobs.ProcessPayment(ctx, body, JobHooks{}); err != nil {
				t.Fatal(err)
			}
		}
		assertState(o, "declined", 1, 10)
		current, _ := app.Order(ctx, o.ID)
		if current.Status != "payment_failed" {
			t.Fatal("declined order state")
		}
	})
	for _, scenario := range []string{"retry_once", "always_fail"} {
		t.Run(scenario, func(t *testing.T) {
			o, _, body, _ := newOrder(scenario)
			all := [][]byte{body}
			attempts := 2
			want := "succeeded"
			stock := 9
			if scenario == "always_fail" {
				attempts = 5
				want = "failed"
				stock = 10
			}
			for i := 0; i < attempts; i++ {
				outcome, err := jobs.ProcessPayment(ctx, body, JobHooks{})
				if err != nil {
					t.Fatal(err)
				}
				if outcome == "retry" {
					// Test scheduling without sleeping; production uses 1/2/4/8 second delays.
					if _, err = owner.Exec(ctx, "UPDATE commerce.outbox_events SET available_at=now() WHERE payment_id=(SELECT id FROM commerce.payments WHERE order_id=$1)", o.ID); err != nil {
						t.Fatal(err)
					}
					var e PaymentEvent
					e.Type = "payment.requested.v1"
					if err = owner.QueryRow(ctx, `SELECT e.id::text,p.id::text,p.order_id::text FROM commerce.outbox_events e JOIN commerce.payments p ON p.id=e.payment_id WHERE p.order_id=$1 ORDER BY generation DESC LIMIT 1`, o.ID).Scan(&e.ID, &e.PaymentID, &e.OrderID); err != nil {
						t.Fatal(err)
					}
					body, _ = json.Marshal(e)
					all = append(all, body)
				}
			}
			for _, b := range all {
				if _, err := jobs.ProcessPayment(ctx, b, JobHooks{}); err != nil {
					t.Fatal(err)
				}
			}
			assertState(o, want, attempts, stock)
			if count("SELECT count(*) FROM commerce.outbox_events WHERE payment_id=(SELECT id FROM commerce.payments WHERE order_id=$1)", o.ID) != attempts {
				t.Fatal("retry generations differ")
			}
		})
	}
	t.Run("untrusted_or_forged_events_rejected", func(t *testing.T) {
		_, _, valid, _ := newOrder("approve")
		var e PaymentEvent
		_ = json.Unmarshal(valid, &e)
		e.PaymentID, _ = NewID()
		forged, _ := json.Marshal(e)
		for _, b := range [][]byte{[]byte(`{}`), []byte(`{"password":"ignored"}`), append(valid, valid...), forged} {
			if _, err := jobs.ProcessPayment(ctx, b, JobHooks{}); !errors.Is(err, ErrPoison) {
				t.Fatal("invalid event accepted")
			}
		}
	})
	relayURL, workerURL := os.Getenv("COMMERCE_TEST_RELAY_URL"), os.Getenv("COMMERCE_TEST_WORKER_URL")
	if relayURL == "" || workerURL == "" {
		t.Log("broker/crash checks skipped: dedicated test broker URLs required")
		return
	}
	// Isolated suite only: keep other test orders from being selected by relay.
	if _, err = owner.Exec(ctx, "UPDATE commerce.outbox_events SET published_at=now()+interval '1 day'"); err != nil {
		t.Fatal(err)
	}
	t.Run("mandatory_unroutable_publish_fails", func(t *testing.T) {
		b, err := OpenBroker(relayURL, true)
		if err != nil {
			t.Fatal(err)
		}
		defer b.Close()
		op, cancel := context.WithTimeout(ctx, 5*time.Second)
		defer cancel()
		if err = b.publish(op, "unroutable", []byte(`{}`), "missing-route"); err == nil {
			t.Fatal("unroutable publish accepted")
		}
	})
	for _, point := range []string{"confirm", "provider", "commit"} {
		t.Run("process_crash_after_"+point, func(t *testing.T) {
			o, _, _, _ := newOrder("approve")
			if _, err := owner.Exec(ctx, "UPDATE commerce.outbox_events SET available_at=now()-interval '1 hour' WHERE payment_id=(SELECT id FROM commerce.payments WHERE order_id=$1)", o.ID); err != nil {
				t.Fatal(err)
			}
			b, err := OpenBroker(relayURL, true)
			if err != nil {
				t.Fatal(err)
			}
			defer b.Close()
			if point != "confirm" {
				op, cancel := context.WithTimeout(ctx, 8*time.Second)
				sent, e := jobs.PublishOne(op, b, JobHooks{})
				cancel()
				if e != nil || !sent {
					t.Fatal("initial publish failed", e)
				}
			}
			exe, err := os.Executable()
			if err != nil {
				t.Fatal(err)
			}
			command := exec.Command(exe, "-test.run=^TestPaymentCrashChild$")
			childBroker := workerURL
			if point == "confirm" {
				childBroker = relayURL
			}
			command.Env = append(os.Environ(), "FORGE_CRASH_CHILD="+point, "FORGE_CRASH_DATABASE="+jobsURL, "FORGE_CRASH_BROKER="+childBroker)
			err = command.Run()
			var exited *exec.ExitError
			if !errors.As(err, &exited) || exited.ExitCode() != 86 {
				t.Fatalf("child did not hit expected crash: %v", err)
			}
			if point == "confirm" {
				op, cancel := context.WithTimeout(ctx, 8*time.Second)
				sent, e := jobs.PublishOne(op, b, JobHooks{})
				cancel()
				if e != nil || !sent {
					t.Fatal("republish after confirm gap failed", e)
				}
			}
			consumer, err := OpenBroker(workerURL, false)
			if err != nil {
				t.Fatal(err)
			}
			defer consumer.Close()
			op, cancel := context.WithTimeout(ctx, 10*time.Second)
			defer cancel()
			deliveries, err := consumer.Deliveries(op)
			if err != nil {
				t.Fatal(err)
			}
			copies := 1
			if point == "confirm" {
				copies = 2
			}
			for range copies {
				select {
				case d, ok := <-deliveries:
					if !ok {
						t.Fatal("delivery channel closed")
					}
					if point != "confirm" && !d.Redelivered {
						t.Fatal("crashed unacked event was not redelivered")
					}
					if _, err = jobs.ProcessPayment(op, d.Body, JobHooks{}); err != nil {
						t.Fatal(err)
					}
					if err = d.Ack(false); err != nil {
						t.Fatal(err)
					}
				case <-op.Done():
					t.Fatal("redelivery timed out")
				}
			}
			assertState(o, "succeeded", 1, 9)
			if count("SELECT requests FROM commerce.fake_charges WHERE payment_id=(SELECT id FROM commerce.payments WHERE order_id=$1)", o.ID) != 1 {
				t.Fatal("crash caused duplicate fake provider effect")
			}
		})
	}
	t.Run("poison_message_dead_lettered", func(t *testing.T) {
		pub, err := OpenBroker(relayURL, true)
		if err != nil {
			t.Fatal(err)
		}
		defer pub.Close()
		op, cancel := context.WithTimeout(ctx, 8*time.Second)
		defer cancel()
		if err = pub.Publish(op, "poison", []byte(`{"invalid":true}`)); err != nil {
			t.Fatal(err)
		}
		con, err := OpenBroker(workerURL, false)
		if err != nil {
			t.Fatal(err)
		}
		defer con.Close()
		d, err := con.Deliveries(op)
		if err != nil {
			t.Fatal(err)
		}
		select {
		case message := <-d:
			if _, err = jobs.ProcessPayment(op, message.Body, JobHooks{}); !errors.Is(err, ErrPoison) {
				t.Fatal("poison accepted")
			}
			if err = message.Reject(false); err != nil {
				t.Fatal(err)
			}
		case <-op.Done():
			t.Fatal("poison delivery timed out")
		}
	})
}
