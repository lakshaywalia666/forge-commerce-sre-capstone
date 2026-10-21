package commerce

import (
	"context"
	"errors"
	"forge.local/lab/internal/telemetry"
	"go.opentelemetry.io/otel"
	"go.opentelemetry.io/otel/attribute"
	"go.opentelemetry.io/otel/metric"
	"go.opentelemetry.io/otel/trace"
	"log/slog"
	"net"
	"time"

	amqp "github.com/rabbitmq/amqp091-go"
)

const PaymentQueue = "forge.payments"

type Broker struct {
	conn    *amqp.Connection
	channel *amqp.Channel
	returns <-chan amqp.Return
}
type boundedWrite struct{ net.Conn }

func (c boundedWrite) Write(p []byte) (int, error) {
	_ = c.Conn.SetWriteDeadline(time.Now().Add(5 * time.Second))
	return c.Conn.Write(p)
}
func OpenBroker(url string, publisher bool) (*Broker, error) {
	connection, err := amqp.DialConfig(url, amqp.Config{Heartbeat: 5 * time.Second, Locale: "en_US", Dial: func(network, address string) (net.Conn, error) {
		// Bound TCP and protocol handshakes. DialTimeout alone would leave a
		// connected but silent broker able to stall this process indefinitely.
		c, err := amqp.DefaultDial(5*time.Second)(network, address)
		if err != nil {
			return nil, err
		}
		return boundedWrite{c}, nil
	}})
	if err != nil {
		return nil, errors.New("broker connection unavailable")
	}
	channel, err := connection.Channel()
	if err != nil {
		connection.Close()
		return nil, errors.New("broker channel unavailable")
	}
	b := &Broker{conn: connection, channel: channel}
	if publisher {
		if err = channel.Confirm(false); err != nil {
			b.Close()
			return nil, errors.New("publisher confirms unavailable")
		}
		b.returns = channel.NotifyReturn(make(chan amqp.Return, 8))
	}
	return b, nil
}
func (b *Broker) Close() { _ = b.channel.Close(); _ = b.conn.Close() }
func (b *Broker) Publish(ctx context.Context, id string, body []byte) error {
	return b.publish(ctx, id, body, "requested")
}
func (b *Broker) publish(ctx context.Context, id string, body []byte, routingKey string) error {
	confirmation, err := b.channel.PublishWithDeferredConfirmWithContext(ctx, PaymentQueue, routingKey, true, false, amqp.Publishing{ContentType: "application/json", DeliveryMode: amqp.Persistent, MessageId: id, Type: "payment.requested.v1", Timestamp: time.Now().UTC(), Body: body, Headers: amqp.Table{"traceparent": telemetry.TraceParent(ctx)}})
	if err != nil || confirmation == nil {
		return errors.New("publish failed")
	}
	ok, err := confirmation.WaitContext(ctx)
	if err != nil || !ok {
		return errors.New("publish not confirmed")
	}
	// RabbitMQ sends mandatory returns before confirms on the same channel.
	// One in-flight publish per relay channel keeps the return unambiguous.
	select {
	case <-b.returns:
		return errors.New("payment event was not routed")
	default:
	}
	return nil
}
func (b *Broker) Deliveries(ctx context.Context) (<-chan amqp.Delivery, error) {
	if err := b.channel.Qos(1, 0, false); err != nil {
		return nil, err
	}
	return b.channel.ConsumeWithContext(ctx, PaymentQueue, "", false, false, false, false, nil)
}

func (s *Store) RunRelay(ctx context.Context, url string, report func(string)) {
	results, _ := otel.Meter("forge").Int64Counter("forge_relay_operations")
	for ctx.Err() == nil {
		b, err := OpenBroker(url, true)
		if err != nil {
			report("relay_broker_unavailable")
			if !pause(ctx, time.Second) {
				return
			}
			continue
		}
		for ctx.Err() == nil {
			op, cancel := context.WithTimeout(ctx, 10*time.Second)
			sent, err := s.PublishOne(op, b, JobHooks{})
			if err != nil {
				results.Add(op, 1, metric.WithAttributes(attribute.String("outcome", "error")))
			} else if sent {
				results.Add(op, 1, metric.WithAttributes(attribute.String("outcome", "published")))
			}
			cancel()
			if err != nil {
				report("relay_publish_retry")
				break
			}
			if !sent && !pause(ctx, 250*time.Millisecond) {
				break
			}
		}
		b.Close()
		if !pause(ctx, time.Second) {
			return
		}
	}
}
func (s *Store) RunWorker(ctx context.Context, url string, report func(string)) {
	results, _ := otel.Meter("forge").Int64Counter("forge_worker_deliveries")
	for ctx.Err() == nil {
		b, err := OpenBroker(url, false)
		if err != nil {
			report("worker_broker_unavailable")
			if !pause(ctx, time.Second) {
				return
			}
			continue
		}
		deliveries, err := b.Deliveries(ctx)
		if err == nil {
			for delivery := range deliveries {
				op, cancel := context.WithTimeout(ctx, 12*time.Second)
				parent, _ := delivery.Headers["traceparent"].(string)
				op, finish := telemetry.Start(telemetry.Parent(op, parent), "payment consume", trace.SpanKindConsumer)
				outcome, processErr := s.ProcessPayment(op, delivery.Body, JobHooks{})
				result := outcome
				if errors.Is(processErr, ErrPoison) {
					result = "poison"
				} else if processErr != nil {
					result = "dependency_error"
				}
				results.Add(op, 1, metric.WithAttributes(attribute.String("outcome", result)))
				telemetry.Log(op, slog.Default(), "payment delivery processed", "outcome", result)
				finish(processErr)
				cancel()
				if errors.Is(processErr, ErrPoison) {
					err = delivery.Reject(false)
					report("payment_poison_quarantined")
				} else if processErr != nil {
					report("worker_dependency_retry")
					if !pause(ctx, time.Second) {
						break
					}
					err = delivery.Nack(false, true)
				} else {
					err = delivery.Ack(false)
					report("payment_" + outcome)
				}
				if err != nil || ctx.Err() != nil {
					break
				}
			}
		}
		b.Close()
		if !pause(ctx, time.Second) {
			return
		}
	}
}
func pause(ctx context.Context, d time.Duration) bool {
	timer := time.NewTimer(d)
	defer timer.Stop()
	select {
	case <-ctx.Done():
		return false
	case <-timer.C:
		return true
	}
}
