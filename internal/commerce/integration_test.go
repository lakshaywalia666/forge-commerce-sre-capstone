package commerce

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"slices"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgconn"
	"github.com/jackc/pgx/v5/pgxpool"
)

type orderResponse struct {
	Order       Order `json:"order"`
	Idempotency struct {
		Replayed bool `json:"replayed"`
	} `json:"idempotency"`
	Error struct {
		Code string `json:"code"`
	} `json:"error"`
}

func TestIntegration(t *testing.T) {
	adminURL := os.Getenv("COMMERCE_TEST_ADMIN_DATABASE_URL")
	if adminURL == "" {
		t.Skip("real PostgreSQL tests: run scripts/commerce.cmd verify")
	}
	password := os.Getenv("COMMERCE_APP_PASSWORD")
	if password == "" {
		t.Fatal("test runtime password is required")
	}
	ctx := context.Background()
	admin, err := pgxpool.New(ctx, adminURL)
	if err != nil {
		t.Fatal("invalid test owner configuration")
	}
	defer admin.Close()
	id, err := NewID()
	if err != nil {
		t.Fatal(err)
	}
	database := "forge_commerce_test_" + strings.ReplaceAll(id, "-", "")
	identifier := pgx.Identifier{database}.Sanitize()
	if _, err = admin.Exec(ctx, "CREATE DATABASE "+identifier); err != nil {
		t.Fatalf("create isolated test database: %v", err)
	}
	defer func() {
		// Only this invocation's generated temporary database is eligible.
		if !strings.HasPrefix(database, "forge_commerce_test_") || len(database) != 52 {
			t.Error("refusing unexpected test database cleanup")
			return
		}
		cleanup, cancel := context.WithTimeout(context.Background(), 10*time.Second)
		defer cancel()
		if _, err := admin.Exec(cleanup, "DROP DATABASE "+identifier+" WITH (FORCE)"); err != nil {
			t.Errorf("temporary database cleanup: %v", err)
		}
	}()
	ownerConfig, err := pgxpool.ParseConfig(adminURL)
	if err != nil {
		t.Fatal("parse test connection")
	}
	ownerConfig.ConnConfig.Database = database
	ownerConfig.MaxConns = 4
	owner, err := pgxpool.NewWithConfig(ctx, ownerConfig)
	if err != nil {
		t.Fatal("open isolated owner connection")
	}
	defer owner.Close()
	if err = ApplyMigrations(ctx, owner); err != nil {
		t.Fatalf("apply migrations: %v", err)
	}
	if err = ConfigureRuntimeRole(ctx, owner, password); err != nil {
		t.Fatalf("configure restricted role: %v", err)
	}
	if err = Seed(ctx, owner); err != nil {
		t.Fatalf("seed: %v", err)
	}
	// ConnConfig.ConnString returns its original input, even after fields change.
	// Build an explicit URL and verify identity before any runtime operations.
	appConnection, err := url.Parse(adminURL)
	if err != nil || (appConnection.Scheme != "postgresql" && appConnection.Scheme != "postgres") {
		t.Fatal("integration owner connection must be a PostgreSQL URL")
	}
	appConnection.User = url.UserPassword("forge_app", password)
	appConnection.Path = "/" + database
	appURL := appConnection.String()
	store, err := Open(ctx, appURL)
	if err != nil {
		t.Fatal(err)
	}
	defer store.Close()
	var connectedDatabase, connectedUser string
	if err = store.pool.QueryRow(ctx, "SELECT current_database(),current_user").Scan(&connectedDatabase, &connectedUser); err != nil || connectedDatabase != database || connectedUser != "forge_app" {
		t.Fatal("refusing tests: runtime connection is not the isolated database and restricted role")
	}
	server := httptest.NewServer(Handler(store, slog.New(slog.NewTextHandler(io.Discard, nil)), "integration"))
	defer server.Close()
	client := server.Client()
	client.Timeout = 20 * time.Second

	product := func(t *testing.T, stock int) string {
		t.Helper()
		id, err := NewID()
		if err != nil {
			t.Fatal(err)
		}
		_, err = owner.Exec(ctx, `INSERT INTO commerce.products(id,sku,name,unit_price_minor,currency) VALUES($1,$2,'Synthetic test product',12345,'INR')`, id, "TEST-"+id)
		if err != nil {
			t.Fatal(err)
		}
		if _, err = owner.Exec(ctx, "INSERT INTO commerce.inventory(product_id,available) VALUES($1,$2)", id, stock); err != nil {
			t.Fatal(err)
		}
		return id
	}
	stock := func(t *testing.T, id string) int {
		t.Helper()
		var count int
		if err := owner.QueryRow(ctx, "SELECT available FROM commerce.inventory WHERE product_id=$1", id).Scan(&count); err != nil {
			t.Fatal(err)
		}
		return count
	}
	post := func(input OrderInput, key string) (int, orderResponse, error) {
		body, _ := json.Marshal(input)
		request, _ := http.NewRequest(http.MethodPost, server.URL+"/api/v1/orders", bytes.NewReader(body))
		request.Header.Set("Content-Type", "application/json")
		request.Header.Set("Idempotency-Key", key)
		response, err := client.Do(request)
		if err != nil {
			return 0, orderResponse{}, err
		}
		defer response.Body.Close()
		var decoded orderResponse
		err = json.NewDecoder(response.Body).Decode(&decoded)
		if response.StatusCode == 201 || response.StatusCode == 200 {
			if response.Header.Get("Location") != "/api/v1/orders/"+decoded.Order.ID {
				return response.StatusCode, decoded, errors.New("incorrect Location header")
			}
			if response.Header.Get("Idempotency-Replayed") != fmt.Sprint(decoded.Idempotency.Replayed) {
				return response.StatusCode, decoded, errors.New("incorrect replay header")
			}
		}
		return response.StatusCode, decoded, err
	}
	t.Run("https_origin_preserves_checkout_and_retry_boundary", func(t *testing.T) {
		origin := "https://forge.example.test"
		h, err := HandlerWithPublicOrigin(store, slog.New(slog.NewTextHandler(io.Discard, nil)), "https-integration", origin)
		if err != nil {
			t.Fatal(err)
		}
		https := httptest.NewTLSServer(h)
		defer https.Close()
		client := https.Client()
		client.Timeout = 20 * time.Second
		id := product(t, 2)
		body, _ := json.Marshal(OrderInput{Items: []ItemInput{{id, 1}}})
		var orderID string
		for _, tc := range []struct {
			origin string
			status int
		}{
			{"https://untrusted.example", 403}, {origin, 201}, {origin, 200},
			{origin + ".evil.example", 403},
		} {
			r, _ := http.NewRequest(http.MethodPost, https.URL+"/api/v1/orders", bytes.NewReader(body))
			r.Header.Set("Origin", tc.origin)
			r.Header.Set("Content-Type", "application/json")
			r.Header.Set("Idempotency-Key", "https-browser-retry")
			r.Header.Set("X-Forwarded-Host", "untrusted.example")
			response, err := client.Do(r)
			if err != nil {
				t.Fatal(err)
			}
			var decoded orderResponse
			err = json.NewDecoder(response.Body).Decode(&decoded)
			response.Body.Close()
			if err != nil || response.StatusCode != tc.status {
				t.Fatalf("HTTPS checkout status=%d want=%d err=%v", response.StatusCode, tc.status, err)
			}
			if tc.status == 201 {
				orderID = decoded.Order.ID
			}
			if tc.status == 200 && (orderID == "" || decoded.Order.ID != orderID || !decoded.Idempotency.Replayed) {
				t.Fatal("HTTPS retry did not return the original receipt")
			}
		}
		if stock(t, id) != 1 {
			t.Fatal("Rejected origins or HTTPS retry consumed extra inventory")
		}
	})
	t.Run("concurrent_last_item_has_exactly_one_winner", func(t *testing.T) {
		id := product(t, 1)
		input := OrderInput{Items: []ItemInput{{id, 1}}}
		type result struct {
			status int
			body   orderResponse
			err    error
		}
		results := make(chan result, 32)
		var workers sync.WaitGroup
		start := make(chan struct{})
		for i := 0; i < 32; i++ {
			workers.Add(1)
			go func(i int) {
				defer workers.Done()
				<-start
				status, body, err := post(input, fmt.Sprintf("last-item-%02d", i))
				results <- result{status, body, err}
			}(i)
		}
		close(start)
		workers.Wait()
		close(results)
		created, rejected := 0, 0
		for result := range results {
			if result.err != nil {
				t.Fatal(result.err)
			}
			switch {
			case result.status == 201:
				created++
			case result.status == 409 && result.body.Error.Code == "out_of_stock":
				rejected++
			default:
				t.Fatalf("unexpected response: %d %+v", result.status, result.body)
			}
		}
		if created != 1 || rejected != 31 || stock(t, id) != 0 {
			t.Fatalf("created=%d rejected=%d stock=%d", created, rejected, stock(t, id))
		}
		var count int
		if err := owner.QueryRow(ctx, "SELECT count(*) FROM commerce.order_items WHERE product_id=$1", id).Scan(&count); err != nil || count != 1 {
			t.Fatalf("order count=%d err=%v", count, err)
		}
		t.Log("32 concurrent HTTP buyers: 1 order, 31 stock conflicts, stock zero")
	})
	t.Run("concurrent_retries_create_one_order", func(t *testing.T) {
		id := product(t, 50)
		input := OrderInput{Items: []ItemInput{{id, 2}}}
		type result struct {
			status int
			body   orderResponse
			err    error
		}
		results := make(chan result, 32)
		var workers sync.WaitGroup
		start := make(chan struct{})
		for i := 0; i < 32; i++ {
			workers.Add(1)
			go func() {
				defer workers.Done()
				<-start
				status, body, err := post(input, "same-cart-retry")
				results <- result{status, body, err}
			}()
		}
		close(start)
		workers.Wait()
		close(results)
		created, replayed, orderID := 0, 0, ""
		for result := range results {
			if result.err != nil {
				t.Fatal(result.err)
			}
			if orderID == "" {
				orderID = result.body.Order.ID
			}
			if result.body.Order.ID != orderID {
				t.Fatal("retries returned different orders")
			}
			switch {
			case result.status == 201 && !result.body.Idempotency.Replayed:
				created++
			case result.status == 200 && result.body.Idempotency.Replayed:
				replayed++
			default:
				t.Fatalf("unexpected retry: %d %+v", result.status, result.body)
			}
		}
		if created != 1 || replayed != 31 || stock(t, id) != 48 {
			t.Fatalf("created=%d replayed=%d stock=%d", created, replayed, stock(t, id))
		}
		status, body, err := post(OrderInput{Items: []ItemInput{{id, 3}}}, "same-cart-retry")
		if err != nil || status != 409 || body.Error.Code != "idempotency_conflict" {
			t.Fatalf("key reuse: %d %+v %v", status, body, err)
		}
		t.Log("32 simultaneous retries: 1 order, 31 replays; changed cart rejected")
	})
	t.Run("multi_item_failure_rolls_back_stock_and_key", func(t *testing.T) {
		ids := []string{product(t, 3), product(t, 3)}
		slices.Sort(ids)
		if _, err := owner.Exec(ctx, "UPDATE commerce.inventory SET available=0 WHERE product_id=$1", ids[1]); err != nil {
			t.Fatal(err)
		}
		input := OrderInput{Items: []ItemInput{{ids[1], 1}, {ids[0], 1}}}
		status, body, err := post(input, "rollback-cart")
		if err != nil || status != 409 || body.Error.Code != "out_of_stock" || stock(t, ids[0]) != 3 {
			t.Fatalf("partial reservation: %d %+v %v", status, body, err)
		}
		var keys int
		if err := owner.QueryRow(ctx, "SELECT count(*) FROM commerce.order_requests WHERE idempotency_key='rollback-cart'").Scan(&keys); err != nil || keys != 0 {
			t.Fatalf("failed key retained: %d %v", keys, err)
		}
		if _, err := owner.Exec(ctx, "UPDATE commerce.inventory SET available=2 WHERE product_id=$1", ids[1]); err != nil {
			t.Fatal(err)
		}
		status, _, err = post(input, "rollback-cart")
		if err != nil || status != 201 || stock(t, ids[0]) != 2 || stock(t, ids[1]) != 1 {
			t.Fatalf("retry after restock: %d %v", status, err)
		}
	})
	t.Run("canonical_retry_immutable_prices_and_pool_reopen", func(t *testing.T) {
		a, b := product(t, 10), product(t, 10)
		status, first, err := post(OrderInput{Items: []ItemInput{{a, 1}, {b, 1}, {a, 2}}}, "canonical-cart")
		if err != nil || status != 201 || first.Order.TotalMinor != 49380 {
			t.Fatalf("creation: %d %+v %v", status, first, err)
		}
		if _, err := owner.Exec(ctx, "UPDATE commerce.products SET unit_price_minor=99999 WHERE id=$1", a); err != nil {
			t.Fatal(err)
		}
		status, replay, err := post(OrderInput{Items: []ItemInput{{strings.ToUpper(b), 1}, {a, 3}}}, "canonical-cart")
		if err != nil || status != 200 || replay.Order.ID != first.Order.ID || replay.Order.TotalMinor != 49380 {
			t.Fatalf("canonical replay: %d %+v %v", status, replay, err)
		}
		other, err := Open(ctx, appURL)
		if err != nil {
			t.Fatal(err)
		}
		defer other.Close()
		saved, err := other.Order(ctx, first.Order.ID)
		if err != nil || saved.TotalMinor != first.Order.TotalMinor || len(saved.Items) != 2 || stock(t, a) != 7 {
			t.Fatalf("persistent snapshot: %+v %v", saved, err)
		}
	})
	t.Run("restricted_runtime_cannot_migrate_or_reprice", func(t *testing.T) {
		for _, sql := range []string{
			"CREATE TABLE commerce.forbidden(id int)",
			"CREATE TABLE public.forbidden(id int)",
			"UPDATE commerce.products SET unit_price_minor=0",
			"DELETE FROM commerce.order_requests",
			"UPDATE commerce.schema_migrations SET checksum='tampered'",
		} {
			_, err := store.pool.Exec(ctx, sql)
			var postgresError *pgconn.PgError
			if !errors.As(err, &postgresError) || postgresError.Code != "42501" {
				t.Fatalf("expected permission denied for %s: %v", sql, err)
			}
		}
	})
	t.Run("migrations_are_serialized_and_detect_drift", func(t *testing.T) {
		results := make(chan error, 4)
		for i := 0; i < 4; i++ {
			go func() { results <- ApplyMigrations(ctx, owner) }()
		}
		for i := 0; i < 4; i++ {
			if err := <-results; err != nil {
				t.Fatal(err)
			}
		}
		var version, checksum string
		if err := owner.QueryRow(ctx, "SELECT version,checksum FROM commerce.schema_migrations ORDER BY version LIMIT 1").Scan(&version, &checksum); err != nil {
			t.Fatal(err)
		}
		if _, err := owner.Exec(ctx, "UPDATE commerce.schema_migrations SET checksum='tampered' WHERE version=$1", version); err != nil {
			t.Fatal(err)
		}
		if err := ApplyMigrations(ctx, owner); err == nil {
			t.Error("changed applied migration was accepted")
		}
		if _, err := owner.Exec(ctx, "UPDATE commerce.schema_migrations SET checksum=$1 WHERE version=$2", checksum, version); err != nil {
			t.Fatal(err)
		}
	})
	t.Run("seed_rerun_never_restocks", func(t *testing.T) {
		id := "11111111-1111-4111-8111-111111111111"
		status, _, err := post(OrderInput{Items: []ItemInput{{id, 1}}}, "seed-survival")
		if err != nil || status != 201 {
			t.Fatalf("seed purchase: %d %v", status, err)
		}
		if err := Seed(ctx, owner); err != nil {
			t.Fatal(err)
		}
		if stock(t, id) != 19 {
			t.Fatal("seed reset purchased stock")
		}
	})
	t.Run("http_validation_rejects_untrusted_input", func(t *testing.T) {
		id := product(t, 10)
		valid := fmt.Sprintf(`{"items":[{"product_id":%q,"quantity":1}]}`, id)
		for _, tc := range []struct {
			name, body, key, contentType, origin string
			status                               int
		}{
			{"no_key", valid, "", "application/json", "", 400},
			{"content_type", valid, "http-validation", "text/plain", "", 415},
			{"external_origin", valid, "http-validation", "application/json", "https://example.org", 403},
			{"client_price", strings.Replace(valid, `"quantity":1`, `"quantity":1,"unit_price_minor":1`, 1), "http-validation", "application/json", "", 400},
			{"two_objects", valid + valid, "http-validation", "application/json", "", 400},
			{"empty_cart", `{"items":[]}`, "http-validation", "application/json", "", 400},
			{"zero_quantity", strings.Replace(valid, `"quantity":1`, `"quantity":0`, 1), "http-validation", "application/json", "", 400},
			{"huge_body", `{"items":[],"extra":"` + strings.Repeat("x", 17000) + `"}`, "http-validation", "application/json", "", 400},
		} {
			t.Run(tc.name, func(t *testing.T) {
				request, _ := http.NewRequest("POST", server.URL+"/api/v1/orders", strings.NewReader(tc.body))
				request.Header.Set("Idempotency-Key", tc.key)
				request.Header.Set("Content-Type", tc.contentType)
				request.Header.Set("Origin", tc.origin)
				response, err := client.Do(request)
				if err != nil {
					t.Fatal(err)
				}
				defer response.Body.Close()
				if response.StatusCode != tc.status {
					t.Fatalf("status=%d expected=%d", response.StatusCode, tc.status)
				}
			})
		}
		if stock(t, id) != 10 {
			t.Fatal("invalid input changed stock")
		}
		for route, want := range map[string]int{"/healthz": 200, "/readyz": 200, "/api/v1/products": 200, "/api/v1/orders/bad": 400, "/api/v1/orders/bad/payment": 400, "/api/v1/orders/00000000-0000-4000-8000-000000000000": 404} {
			response, err := client.Get(server.URL + route)
			if err != nil {
				t.Fatal(err)
			}
			response.Body.Close()
			if response.StatusCode != want {
				t.Fatalf("%s status=%d expected=%d", route, response.StatusCode, want)
			}
		}
	})
	t.Run("durable_payment_workflow", func(t *testing.T) { testPayments(t, owner, store, appURL, password, product) })
}
