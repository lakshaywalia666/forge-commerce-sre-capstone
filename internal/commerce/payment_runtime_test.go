package commerce

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"forge.local/lab/internal/runtimeconfig"
	"github.com/jackc/pgx/v5/pgxpool"
	"net/http"
	"os"
	"testing"
	"time"
)

// Invoked only by test-container-native.sh inside its fresh private stack.
// Reads/normal synthetic checkout writes only; no schema/data reset operations.
func TestRuntimePaymentRecovery(t *testing.T) {
	stage := os.Getenv("COMMERCE_LIVE_ACCEPTANCE")
	if stage == "" {
		t.Skip("dedicated disposable runtime required")
	}
	base := "http://api:8081"
	client := &http.Client{Timeout: 10 * time.Second}
	ownerURL, err := runtimeconfig.Secret("COMMERCE_ADMIN_DATABASE_URL")
	if err != nil {
		t.Fatal(err)
	}
	ctx := context.Background()
	pool, err := pgxpool.New(ctx, ownerURL)
	if err != nil {
		t.Fatal("runtime test DB unavailable")
	}
	defer pool.Close()
	var db string
	if err = pool.QueryRow(ctx, "SELECT current_database()").Scan(&db); err != nil || db != "forge_commerce" {
		t.Fatal("unexpected disposable runtime database")
	}
	get := func(path string, target any) {
		t.Helper()
		response, err := client.Get(base + path)
		if err != nil {
			t.Fatal(err)
		}
		defer response.Body.Close()
		if response.StatusCode != 200 {
			t.Fatal(path, response.StatusCode)
		}
		if err = json.NewDecoder(response.Body).Decode(target); err != nil {
			t.Fatal(err)
		}
	}
	checkout := func(key, scenario string) Order {
		t.Helper()
		body := []byte(fmt.Sprintf(`{"items":[{"product_id":"11111111-1111-4111-8111-111111111111","quantity":1}],"fake_payment":%q}`, scenario))
		req, _ := http.NewRequest("POST", base+"/api/v1/orders", bytes.NewReader(body))
		req.Header.Set("Content-Type", "application/json")
		req.Header.Set("Idempotency-Key", key)
		response, err := client.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		defer response.Body.Close()
		if response.StatusCode != 201 && response.StatusCode != 200 {
			t.Fatal("runtime checkout failed", response.StatusCode)
		}
		var result orderResponse
		if err = json.NewDecoder(response.Body).Decode(&result); err != nil {
			t.Fatal(err)
		}
		return result.Order
	}
	payment := func(o Order) Payment {
		t.Helper()
		var result struct {
			Payment Payment `json:"payment"`
		}
		get("/api/v1/orders/"+o.ID+"/payment", &result)
		return result.Payment
	}
	await := func(o Order, want string, attempts int) {
		t.Helper()
		deadline := time.Now().Add(35 * time.Second)
		for time.Now().Before(deadline) {
			p := payment(o)
			if p.Status == want {
				if p.Attempts != attempts {
					t.Fatal("wrong runtime attempts", p.Attempts)
				}
				var current orderResponse
				get("/api/v1/orders/"+o.ID, &current)
				expected := "confirmed"
				if want == "declined" || want == "failed" {
					expected = "payment_failed"
				}
				if current.Order.Status != expected {
					t.Fatal("order/payment state mismatch")
				}
				return
			}
			time.Sleep(150 * time.Millisecond)
		}
		t.Fatal("payment did not converge", want)
	}
	var health map[string]any
	get("/readyz", &health)
	switch stage {
	case "broker_offline", "worker_offline":
		scenario := "approve"
		if stage == "worker_offline" {
			scenario = "decline"
		}
		o := checkout("runtime-"+stage, scenario)
		time.Sleep(1200 * time.Millisecond)
		p := payment(o)
		if p.Status != "pending" || p.Attempts != 0 {
			t.Fatal("offline dependency did not retain pending order", p)
		}
		var events int
		if err = pool.QueryRow(ctx, "SELECT count(*) FROM commerce.outbox_events e JOIN commerce.payments p ON p.id=e.payment_id WHERE p.order_id=$1", o.ID).Scan(&events); err != nil || events != 1 {
			t.Fatal("pending task not durable")
		}
		if stage == "worker_offline" {
			var published bool
			deadline := time.Now().Add(5 * time.Second)
			for time.Now().Before(deadline) {
				_ = pool.QueryRow(ctx, "SELECT published_at IS NOT NULL FROM commerce.outbox_events e JOIN commerce.payments p ON p.id=e.payment_id WHERE p.order_id=$1", o.ID).Scan(&published)
				if published {
					break
				}
				time.Sleep(100 * time.Millisecond)
			}
			if !published {
				t.Fatal("relay did not publish while worker was stopped")
			}
		}
		t.Log("API stayed ready; pending work retained during", stage)
	case "broker_returned":
		await(checkout("runtime-broker_offline", "approve"), "succeeded", 1)
	case "worker_returned":
		await(checkout("runtime-worker_offline", "decline"), "declined", 1)
	case "retry_outcomes":
		await(checkout("runtime-retry-once", "retry_once"), "succeeded", 2)
		await(checkout("runtime-exhausted", "always_fail"), "failed", 5)
		var stock int
		if err = pool.QueryRow(ctx, "SELECT available FROM commerce.inventory WHERE product_id='11111111-1111-4111-8111-111111111111'").Scan(&stock); err != nil || stock != 18 {
			t.Fatal("final stock differs: two successful reservations expected", stock, err)
		}
	default:
		t.Fatal("unknown runtime acceptance stage")
	}
}
