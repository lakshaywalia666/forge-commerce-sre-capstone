package telemetry

import (
	"context"
	"log/slog"
	"net/http"
	"strings"
	"time"

	"go.opentelemetry.io/otel"
	"go.opentelemetry.io/otel/attribute"
	"go.opentelemetry.io/otel/codes"
	"go.opentelemetry.io/otel/metric"
	"go.opentelemetry.io/otel/propagation"
	"go.opentelemetry.io/otel/trace"
)

type response struct {
	http.ResponseWriter
	status int
}

func (w *response) WriteHeader(status int) {
	if w.status == 0 {
		w.status = status
		w.ResponseWriter.WriteHeader(status)
	}
}
func (w *response) Write(body []byte) (int, error) {
	if w.status == 0 {
		w.WriteHeader(200)
	}
	return w.ResponseWriter.Write(body)
}
func (w *response) Unwrap() http.ResponseWriter { return w.ResponseWriter }

func record(ctx context.Context, requests metric.Int64Counter, duration metric.Float64Histogram, method, route string, status int, elapsed float64) {
	attrs := metric.WithAttributes(attribute.String("method", method), attribute.String("route", route), attribute.Int("status", status))
	requests.Add(ctx, 1, attrs)
	duration.Record(ctx, elapsed, attrs)
}

// The mux pattern, never a raw path/query, bounds route cardinality. Health and
// readiness probes are excluded from the request SLI rather than inflating it.
func HTTP(mux *http.ServeMux, logger *slog.Logger) http.Handler {
	meter := otel.Meter("forge")
	requests, _ := meter.Int64Counter("forge_http_requests")
	duration, _ := meter.Float64Histogram("forge_http_duration_seconds", metric.WithExplicitBucketBoundaries(.005, .01, .025, .05, .1, .25, .5, 1, 2, 5, 10))
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/healthz" || r.URL.Path == "/readyz" {
			mux.ServeHTTP(w, r)
			return
		}
		_, pattern := mux.Handler(r)
		route := "unmatched"
		if pattern != "" {
			_, route, _ = strings.Cut(pattern, " ")
		}
		method := r.Method
		switch method {
		case "GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS":
		default:
			method = "OTHER"
		}
		ctx := propagation.TraceContext{}.Extract(r.Context(), propagation.HeaderCarrier(r.Header))
		ctx, span := otel.Tracer("forge").Start(ctx, method+" "+route, trace.WithSpanKind(trace.SpanKindServer), trace.WithAttributes(attribute.String("http.route", route), attribute.String("http.request.method", method)))
		started := time.Now()
		rw := &response{ResponseWriter: w}
		if sc := span.SpanContext(); sc.IsValid() {
			w.Header().Set("X-Trace-ID", sc.TraceID().String())
		}
		defer func() {
			if p := recover(); p != nil {
				rw.status = 500
				span.SetStatus(codes.Error, "handler panic")
				record(ctx, requests, duration, method, route, rw.status, time.Since(started).Seconds())
				span.End()
				panic(p)
			}
			if rw.status == 0 {
				rw.status = 200
			}
			elapsed := time.Since(started).Seconds()
			record(ctx, requests, duration, method, route, rw.status, elapsed)
			span.SetAttributes(attribute.Int("http.response.status_code", rw.status))
			if rw.status >= 500 {
				span.SetStatus(codes.Error, "server error")
			}
			Log(ctx, logger, "commerce request", "method", method, "route", route, "status", rw.status, "duration_seconds", elapsed)
			span.End()
		}()
		mux.ServeHTTP(rw, r.WithContext(ctx))
	})
}
