package commerce

import (
	"bytes"
	"context"
	"errors"
	"forge.local/lab/internal/telemetry"
	"go.opentelemetry.io/otel/trace"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"
)

type Store struct{ pool *pgxpool.Pool }

func Open(ctx context.Context, url string) (*Store, error) {
	config, err := pgxpool.ParseConfig(url)
	if err != nil {
		return nil, errors.New("invalid database configuration")
	}
	config.MaxConns = 8
	config.MinConns = 1
	config.MaxConnIdleTime = 5 * time.Minute
	config.ConnConfig.ConnectTimeout = 5 * time.Second
	config.ConnConfig.RuntimeParams["application_name"] = "forge-commerce-api"
	pool, err := pgxpool.NewWithConfig(ctx, config)
	if err != nil {
		return nil, errors.New("could not initialize database pool")
	}
	if err = pool.Ping(ctx); err != nil {
		pool.Close()
		return nil, errors.New("database is unavailable; start the local commerce database")
	}
	return &Store{pool: pool}, nil
}
func (s *Store) Close() { s.pool.Close() }
func (s *Store) Ready(ctx context.Context) error {
	var applied bool
	if err := s.pool.QueryRow(ctx, "SELECT EXISTS(SELECT 1 FROM commerce.schema_migrations WHERE version='migrations/003_trace_context.sql')").Scan(&applied); err != nil {
		return err
	}
	if !applied {
		return errors.New("commerce schema is not ready")
	}
	return nil
}

func (s *Store) Products(ctx context.Context) ([]Product, error) {
	rows, err := s.pool.Query(ctx, `SELECT p.id::text,p.sku,p.name,p.unit_price_minor,p.currency,i.available
FROM commerce.products p JOIN commerce.inventory i ON i.product_id=p.id ORDER BY p.sku`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	products := []Product{}
	for rows.Next() {
		var product Product
		if err = rows.Scan(&product.ID, &product.SKU, &product.Name, &product.UnitPriceMinor, &product.Currency, &product.Available); err != nil {
			return nil, err
		}
		products = append(products, product)
	}
	return products, rows.Err()
}

func (s *Store) CreateOrder(ctx context.Context, input OrderInput, key string) (order Order, replayed bool, err error) {
	ctx, finish := telemetry.Start(ctx, "postgresql reserve order", trace.SpanKindClient)
	defer func() { finish(err) }()
	if !keyPattern.MatchString(key) {
		return Order{}, false, ErrInvalid
	}
	normalized, fingerprint, err := Normalize(input)
	if err != nil {
		return Order{}, false, err
	}
	id, err := NewID()
	if err != nil {
		return Order{}, false, err
	}
	tx, err := s.pool.BeginTx(ctx, pgx.TxOptions{IsoLevel: pgx.ReadCommitted})
	if err != nil {
		return Order{}, false, err
	}
	defer tx.Rollback(context.Background())
	if _, err = tx.Exec(ctx, "SET LOCAL lock_timeout = '5s'; SET LOCAL statement_timeout = '8s'"); err != nil {
		return Order{}, false, err
	}
	result, err := tx.Exec(ctx, `INSERT INTO commerce.order_requests(idempotency_key,request_hash,order_id)
VALUES($1,$2,$3) ON CONFLICT (idempotency_key) DO NOTHING`, key, fingerprint[:], id)
	if err != nil {
		return Order{}, false, err
	}
	if result.RowsAffected() == 0 {
		var storedHash []byte
		var existingID string
		if err = tx.QueryRow(ctx, "SELECT request_hash,order_id::text FROM commerce.order_requests WHERE idempotency_key=$1", key).Scan(&storedHash, &existingID); err != nil {
			return Order{}, false, err
		}
		if !bytes.Equal(storedHash, fingerprint[:]) {
			return Order{}, false, ErrKeyConflict
		}
		order, err := readOrder(ctx, tx, existingID)
		if err != nil {
			return Order{}, false, err
		}
		if err = tx.Commit(ctx); err != nil {
			return Order{}, false, err
		}
		// POST replays the immutable reservation receipt. GET shows live state.
		order.Status = "reserved"
		return order, true, nil
	}
	order = Order{ID: id, Status: "reserved", Currency: "INR", Items: make([]OrderItem, 0, len(normalized.Items))}
	// Normalize sorts IDs, giving all requests the same row-lock order.
	for _, item := range normalized.Items {
		var product Product
		err = tx.QueryRow(ctx, `SELECT p.id::text,p.sku,p.name,p.unit_price_minor,p.currency,i.available
FROM commerce.products p JOIN commerce.inventory i ON i.product_id=p.id WHERE p.id=$1 FOR UPDATE OF i`, item.ProductID).
			Scan(&product.ID, &product.SKU, &product.Name, &product.UnitPriceMinor, &product.Currency, &product.Available)
		if errors.Is(err, pgx.ErrNoRows) {
			return Order{}, false, ErrNotFound
		}
		if err != nil {
			return Order{}, false, err
		}
		if product.Available < item.Quantity {
			return Order{}, false, ErrOutOfStock
		}
		updated, err := tx.Exec(ctx, `UPDATE commerce.inventory SET available=available-$2,updated_at=now()
WHERE product_id=$1 AND available >= $2`, item.ProductID, item.Quantity)
		if err != nil {
			return Order{}, false, err
		}
		if updated.RowsAffected() != 1 {
			return Order{}, false, ErrOutOfStock
		}
		line := OrderItem{product.ID, product.SKU, product.Name, item.Quantity, product.UnitPriceMinor, int64(item.Quantity) * product.UnitPriceMinor}
		order.TotalMinor += line.SubtotalMinor
		order.Items = append(order.Items, line)
	}
	if err = tx.QueryRow(ctx, `INSERT INTO commerce.orders(id,currency,total_minor) VALUES($1,$2,$3) RETURNING created_at`,
		order.ID, order.Currency, order.TotalMinor).Scan(&order.CreatedAt); err != nil {
		return Order{}, false, err
	}
	for _, item := range order.Items {
		if _, err = tx.Exec(ctx, `INSERT INTO commerce.order_items(order_id,product_id,sku,product_name,quantity,unit_price_minor)
VALUES($1,$2,$3,$4,$5,$6)`, order.ID, item.ProductID, item.SKU, item.Name, item.Quantity, item.UnitPriceMinor); err != nil {
			return Order{}, false, err
		}
	}
	paymentID, err := NewID()
	if err != nil {
		return Order{}, false, err
	}
	eventID, err := NewID()
	if err != nil {
		return Order{}, false, err
	}
	scenario := normalized.FakePayment
	if scenario == "" {
		scenario = "approve"
	}
	if _, err = tx.Exec(ctx, `INSERT INTO commerce.payments(id,order_id,scenario) VALUES($1,$2,$3)`, paymentID, id, scenario); err != nil {
		return Order{}, false, err
	}
	if _, err = tx.Exec(ctx, `INSERT INTO commerce.outbox_events(id,payment_id,generation,traceparent) VALUES($1,$2,0,$3)`, eventID, paymentID, telemetry.TraceParent(ctx)); err != nil {
		return Order{}, false, err
	}
	if err = tx.Commit(ctx); err != nil {
		return Order{}, false, err
	}
	return order, false, nil
}

type querier interface {
	QueryRow(context.Context, string, ...any) pgx.Row
	Query(context.Context, string, ...any) (pgx.Rows, error)
}

func (s *Store) Order(ctx context.Context, id string) (Order, error) {
	if !uuidPattern.MatchString(id) {
		return Order{}, ErrInvalid
	}
	return readOrder(ctx, s.pool, id)
}
func readOrder(ctx context.Context, db querier, id string) (Order, error) {
	var order Order
	err := db.QueryRow(ctx, "SELECT id::text,status,currency,total_minor,created_at FROM commerce.orders WHERE id=$1", id).
		Scan(&order.ID, &order.Status, &order.Currency, &order.TotalMinor, &order.CreatedAt)
	if errors.Is(err, pgx.ErrNoRows) {
		return Order{}, ErrNotFound
	}
	if err != nil {
		return Order{}, err
	}
	rows, err := db.Query(ctx, `SELECT product_id::text,sku,product_name,quantity,unit_price_minor,subtotal_minor
FROM commerce.order_items WHERE order_id=$1 ORDER BY product_id`, id)
	if err != nil {
		return Order{}, err
	}
	defer rows.Close()
	order.Items = []OrderItem{}
	for rows.Next() {
		var item OrderItem
		if err = rows.Scan(&item.ProductID, &item.SKU, &item.Name, &item.Quantity, &item.UnitPriceMinor, &item.SubtotalMinor); err != nil {
			return Order{}, err
		}
		order.Items = append(order.Items, item)
	}
	return order, rows.Err()
}
