// Runs one separately scoped relay or worker. No fault-injection flags exist.
package main

import (
	"context"
	"forge.local/lab/internal/commerce"
	"forge.local/lab/internal/runtimeconfig"
	"forge.local/lab/internal/telemetry"
	"log/slog"
	"os"
	"os/signal"
	"syscall"
	"time"
)

func main() {
	logger := slog.New(slog.NewJSONHandler(os.Stdout, nil))
	slog.SetDefault(logger)
	if len(os.Args) != 2 || (os.Args[1] != "relay" && os.Args[1] != "worker" && os.Args[1] != "check") {
		logger.Error("supply relay, worker or check mode")
		os.Exit(1)
	}
	database, err := runtimeconfig.Secret("COMMERCE_DATABASE_URL")
	if err != nil {
		logger.Error(err.Error())
		os.Exit(1)
	}
	broker, err := runtimeconfig.Secret("COMMERCE_BROKER_URL")
	if err != nil {
		logger.Error(err.Error())
		os.Exit(1)
	}
	ctx, cancel := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer cancel()
	startup, stop := context.WithTimeout(ctx, 10*time.Second)
	store, err := commerce.Open(startup, database)
	if err == nil {
		err = store.Ready(startup)
	}
	stop()
	if err != nil {
		logger.Error("jobs database unavailable or migrations missing")
		os.Exit(1)
	}
	defer store.Close()
	if os.Args[1] == "check" {
		connection, err := commerce.OpenBroker(broker, false)
		if err != nil {
			logger.Error("jobs broker unavailable")
			os.Exit(1)
		}
		connection.Close()
		return
	}
	shutdownTelemetry, err := telemetry.Setup(ctx, "forge-"+os.Args[1], logger)
	if err != nil {
		logger.Error(err.Error())
		os.Exit(1)
	}
	defer shutdownTelemetry()
	if os.Args[1] == "relay" {
		stop, err := store.ObservePayments()
		if err != nil {
			logger.Error("could not register payment metrics")
			return
		}
		defer stop()
	}
	report := func(code string) { logger.Info(code, "mode", os.Args[1]) }
	if os.Args[1] == "relay" {
		store.RunRelay(ctx, broker, report)
	} else {
		store.RunWorker(ctx, broker, report)
	}
}
