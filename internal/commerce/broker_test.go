package commerce

import (
	"net"
	"strings"
	"testing"
	"time"
)

func TestBrokerSilentHandshakeIsBoundedAndRedacted(t *testing.T) {
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer listener.Close()
	accepted := make(chan net.Conn, 1)
	go func() {
		c, err := listener.Accept()
		if err == nil {
			accepted <- c
		}
	}()
	started := time.Now()
	b, err := OpenBroker("amqp://forge_test:private-fixture@"+listener.Addr().String()+"/forge", false)
	if b != nil {
		b.Close()
		t.Fatal("silent broker unexpectedly connected")
	}
	select {
	case c := <-accepted:
		c.Close()
	default:
	}
	if err == nil || strings.Contains(err.Error(), "private-fixture") {
		t.Fatal("handshake error missing or credential leaked")
	}
	if elapsed := time.Since(started); elapsed > 7*time.Second {
		t.Fatal("broker handshake exceeded deadline", elapsed)
	}
}
