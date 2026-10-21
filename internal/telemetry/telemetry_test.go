package telemetry

import (
	"context"
	"encoding/json"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"

	"go.opentelemetry.io/otel"
	sdkmetric "go.opentelemetry.io/otel/sdk/metric"
	"go.opentelemetry.io/otel/sdk/metric/metricdata"
	sdktrace "go.opentelemetry.io/otel/sdk/trace"
	"go.opentelemetry.io/otel/sdk/trace/tracetest"
	"go.opentelemetry.io/otel/trace"
	metricspb "go.opentelemetry.io/proto/otlp/collector/metrics/v1"
	tracepb "go.opentelemetry.io/proto/otlp/collector/trace/v1"
	"google.golang.org/protobuf/proto"
)

func TestHTTPBoundedLabelsAndPrivateData(t *testing.T) {
	reader := sdkmetric.NewManualReader()
	mp := sdkmetric.NewMeterProvider(sdkmetric.WithReader(reader))
	oldMeter, oldTrace := otel.GetMeterProvider(), otel.GetTracerProvider()
	exp := tracetest.NewInMemoryExporter()
	tp := sdktrace.NewTracerProvider(sdktrace.WithSyncer(exp))
	otel.SetMeterProvider(mp)
	otel.SetTracerProvider(tp)
	defer func() {
		otel.SetMeterProvider(oldMeter)
		otel.SetTracerProvider(oldTrace)
		_ = mp.Shutdown(context.Background())
		_ = tp.Shutdown(context.Background())
	}()
	mux := http.NewServeMux()
	mux.HandleFunc("GET /api/orders/{id}", func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(503) })
	mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(200) })
	handler := HTTP(mux, slog.New(slog.NewTextHandler(io.Discard, nil)))
	for _, path := range []string{"/api/orders/private-order-1?token=secret-1", "/api/orders/private-order-2?token=secret-2", "/healthz"} {
		req := httptest.NewRequest("GET", path, nil)
		req.Header.Set("Authorization", "Bearer private-auth")
		req.Header.Set("Idempotency-Key", "private-key")
		rw := httptest.NewRecorder()
		handler.ServeHTTP(rw, req)
	}
	var metrics metricdata.ResourceMetrics
	if err := reader.Collect(context.Background(), &metrics); err != nil {
		t.Fatal(err)
	}
	total := int64(0)
	for _, scope := range metrics.ScopeMetrics {
		for _, m := range scope.Metrics {
			if sum, ok := m.Data.(metricdata.Sum[int64]); ok {
				for _, p := range sum.DataPoints {
					total += p.Value
				}
			}
		}
	}
	if total != 2 {
		t.Fatal("SLI must contain two requests and exclude the health probe", total)
	}
	spans := exp.GetSpans()
	if len(spans) != 2 || spans[0].Name != "GET /api/orders/{id}" {
		t.Fatal("trace route is not templated", spans)
	}
	body, _ := json.Marshal(struct {
		Metrics any
		Spans   any
	}{metrics, spans})
	for _, private := range []string{"private-order", "secret-", "private-auth", "private-key"} {
		if strings.Contains(string(body), private) {
			t.Fatal("private request data entered telemetry")
		}
	}
}

func TestDurableW3CParentAndInvalidInput(t *testing.T) {
	parent := "00-0123456789abcdef0123456789abcdef-0123456789abcdef-01"
	ctx := Parent(context.Background(), parent)
	if TraceParent(ctx) != parent {
		t.Fatal("trace context was not preserved")
	}
	if trace.SpanContextFromContext(Parent(context.Background(), strings.Repeat("x", 2000))).IsValid() {
		t.Fatal("accepted invalid parent")
	}
}

func TestMissingCollectorDoesNotBlockApplication(t *testing.T) {
	unavailable := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(503) }))
	defer unavailable.Close()
	t.Setenv("FORGE_TELEMETRY_ENDPOINT", unavailable.URL)
	oldMeter, oldTrace, oldError := otel.GetMeterProvider(), otel.GetTracerProvider(), otel.GetErrorHandler()
	defer func() {
		otel.SetMeterProvider(oldMeter)
		otel.SetTracerProvider(oldTrace)
		otel.SetErrorHandler(oldError)
	}()
	shutdown, err := Setup(context.Background(), "forge-test", slog.New(slog.NewTextHandler(io.Discard, nil)))
	if err != nil {
		t.Fatal(err)
	}
	mux := http.NewServeMux()
	mux.HandleFunc("GET /test", func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(201) })
	rw := httptest.NewRecorder()
	HTTP(mux, slog.New(slog.NewTextHandler(io.Discard, nil))).ServeHTTP(rw, httptest.NewRequest("GET", "/test", nil))
	if rw.Code != 201 || rw.Header().Get("X-Trace-ID") == "" {
		t.Fatal("exporter failure affected the request")
	}
	shutdown()
}

func TestOTLPSignalPathsAndPayloadDelivery(t *testing.T) {
	var mu sync.Mutex
	gotTrace, gotMetric := false, false
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		body, err := io.ReadAll(r.Body)
		if err != nil {
			t.Error(err)
			w.WriteHeader(500)
			return
		}
		mu.Lock()
		defer mu.Unlock()
		switch r.URL.Path {
		case "/v1/traces":
			var data tracepb.ExportTraceServiceRequest
			if err := proto.Unmarshal(body, &data); err != nil {
				t.Error(err)
			}
			for _, rs := range data.ResourceSpans {
				for _, ss := range rs.ScopeSpans {
					for _, s := range ss.Spans {
						if s.Name == "export path regression" {
							gotTrace = true
						}
					}
				}
			}
		case "/v1/metrics":
			var data metricspb.ExportMetricsServiceRequest
			if err := proto.Unmarshal(body, &data); err != nil {
				t.Error(err)
			}
			for _, rm := range data.ResourceMetrics {
				for _, sm := range rm.ScopeMetrics {
					for _, m := range sm.Metrics {
						if m.Name == "forge_process_heartbeat_seconds" {
							gotMetric = true
						}
					}
				}
			}
		default:
			t.Error("unexpected OTLP path", r.URL.Path)
			w.WriteHeader(404)
			return
		}
		w.Header().Set("Content-Type", "application/x-protobuf")
		w.WriteHeader(200)
	}))
	defer server.Close()
	t.Setenv("FORGE_TELEMETRY_ENDPOINT", server.URL)
	oldMeter, oldTrace, oldError := otel.GetMeterProvider(), otel.GetTracerProvider(), otel.GetErrorHandler()
	defer func() {
		otel.SetMeterProvider(oldMeter)
		otel.SetTracerProvider(oldTrace)
		otel.SetErrorHandler(oldError)
	}()
	shutdown, err := Setup(context.Background(), "forge-export-test", slog.New(slog.NewTextHandler(io.Discard, nil)))
	if err != nil {
		t.Fatal(err)
	}
	_, finish := Start(context.Background(), "export path regression", trace.SpanKindInternal)
	finish(nil)
	shutdown()
	mu.Lock()
	defer mu.Unlock()
	if !gotTrace || !gotMetric {
		t.Fatal("trace/metric payload did not reach its signal endpoint", gotTrace, gotMetric)
	}
}
