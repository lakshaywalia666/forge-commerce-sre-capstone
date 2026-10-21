package main

import (
	"context"
	"errors"
	"log/slog"
	"net"
	"net/http"
	"os"
	"os/signal"
	"syscall"
	"time"

	"forge.local/lab/internal/commerce"
	"forge.local/lab/internal/runtimeconfig"
	"forge.local/lab/internal/telemetry"
)

func main() {
	logger := slog.New(slog.NewJSONHandler(os.Stdout, nil))
	url, err := runtimeconfig.Secret("COMMERCE_DATABASE_URL")
	if err != nil {
		logger.Error(err.Error())
		os.Exit(1)
	}
	instanceID := os.Getenv("COMMERCE_INSTANCE_ID")
	if instanceID == "" {
		var err error
		instanceID, err = commerce.NewID()
		if err != nil {
			logger.Error("could not create instance ID")
			os.Exit(1)
		}
	}
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	store, err := commerce.Open(ctx, url)
	if err == nil {
		err = store.Ready(ctx)
	}
	cancel()
	if err != nil {
		logger.Error("commerce database unavailable or migrations missing; run the commerce launcher")
		if store != nil {
			store.Close()
		}
		os.Exit(1)
	}
	defer store.Close()
	shutdownTelemetry, err := telemetry.Setup(context.Background(), "forge-api", logger)
	if err != nil {
		logger.Error(err.Error())
		os.Exit(1)
	}
	defer shutdownTelemetry()
	handler, err := commerce.HandlerWithPublicOrigin(store, logger, instanceID, os.Getenv("COMMERCE_PUBLIC_ORIGIN"))
	if err != nil {
		logger.Error(err.Error())
		os.Exit(1)
	}
	if dir := os.Getenv("COMMERCE_STOREFRONT_DIR"); dir != "" {
		var closeFiles func() error
		handler, closeFiles, err = commerce.WithStorefront(handler, dir)
		if err != nil {
			logger.Error("storefront release directory is invalid")
			os.Exit(1)
		}
		defer closeFiles()
	}
	address := os.Getenv("COMMERCE_LISTEN_ADDRESS")
	if address == "" {
		address = "127.0.0.1:8081"
	}
	listener, err := net.Listen("tcp", address)
	if err != nil {
		logger.Error("could not bind commerce listener; check configuration and existing listeners")
		os.Exit(1)
	}
	server := &http.Server{Handler: handler, ReadHeaderTimeout: 5 * time.Second, ReadTimeout: 10 * time.Second, WriteTimeout: 15 * time.Second, IdleTimeout: 60 * time.Second, MaxHeaderBytes: 16 * 1024}
	stop, cancelStop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer cancelStop()
	go func() {
		<-stop.Done()
		shutdown, cancel := context.WithTimeout(context.Background(), 5*time.Second)
		defer cancel()
		_ = server.Shutdown(shutdown)
	}()
	logger.Info("commerce API listening", "address", address, "instance_id", instanceID)
	if err = server.Serve(listener); err != nil && !errors.Is(err, http.ErrServerClosed) {
		logger.Error("commerce HTTP server stopped unexpectedly")
		os.Exit(1)
	}
}
