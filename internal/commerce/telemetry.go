package commerce

import (
	"context"
	"time"

	"go.opentelemetry.io/otel"
	"go.opentelemetry.io/otel/metric"
)

// ObservePayments runs only in the relay, using its existing read permissions.
// A single bounded SQL statement observes authoritative DB work, not RabbitMQ
// ready/unacked messages. Collection failures never report a false zero backlog.
func (s *Store) ObservePayments() (func(), error) {
	meter := otel.Meter("forge")
	pending, _ := meter.Int64ObservableGauge("forge_payments_pending")
	age, _ := meter.Float64ObservableGauge("forge_payment_oldest_pending_seconds")
	events, _ := meter.Int64ObservableGauge("forge_outbox_unprocessed")
	unpublished, _ := meter.Int64ObservableGauge("forge_outbox_unpublished_due")
	success, _ := meter.Int64ObservableGauge("forge_backlog_observation_success")
	registration, err := meter.RegisterCallback(func(parent context.Context, o metric.Observer) error {
		ctx, cancel := context.WithTimeout(parent, time.Second)
		defer cancel()
		var p, e, u int64
		var a float64
		err := s.pool.QueryRow(ctx, `SELECT
   (SELECT count(*) FROM commerce.payments WHERE status='pending'),
   COALESCE((SELECT greatest(0,extract(epoch FROM now()-min(o.created_at))) FROM commerce.payments p JOIN commerce.orders o ON o.id=p.order_id WHERE p.status='pending'),0)::float8,
   count(*),count(*) FILTER(WHERE e.published_at IS NULL AND e.available_at<=now())
   FROM commerce.outbox_events e JOIN commerce.payments p ON p.id=e.payment_id
   WHERE p.status='pending' AND NOT EXISTS(SELECT 1 FROM commerce.payment_inbox i WHERE i.event_id=e.id)`).Scan(&p, &a, &e, &u)
		if err != nil {
			o.ObserveInt64(success, 0)
			return nil
		}
		o.ObserveInt64(success, 1)
		o.ObserveInt64(pending, p)
		o.ObserveFloat64(age, a)
		o.ObserveInt64(events, e)
		o.ObserveInt64(unpublished, u)
		return nil
	}, pending, age, events, unpublished, success)
	if err != nil {
		return nil, err
	}
	return func() { _ = registration.Unregister() }, nil
}
