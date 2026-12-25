package store

import (
	"bufio"
	"context"
	"errors"
	"fmt"
	"io"
	"net"
	"strconv"
	"strings"
	"sync"
	"testing"
	"time"
)

// fakeRedis is a minimal in-process RESP server for tests.
type fakeRedis struct {
	ln       net.Listener
	mu       sync.Mutex
	data     map[string]string
	password string
	commands []string
}

func startFakeRedis(t *testing.T, password string) *fakeRedis {
	t.Helper()
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatalf("listen: %v", err)
	}
	f := &fakeRedis{ln: ln, data: make(map[string]string), password: password}
	go f.serve()
	t.Cleanup(func() { _ = ln.Close() })
	return f
}

func (f *fakeRedis) serve() {
	for {
		conn, err := f.ln.Accept()
		if err != nil {
			return
		}
		go f.handle(conn)
	}
}

func (f *fakeRedis) handle(conn net.Conn) {
	defer conn.Close()
	br := bufio.NewReader(conn)
	bw := bufio.NewWriter(conn)
	authed := f.password == ""
	for {
		args, err := readCommand(br)
		if err != nil {
			return
		}
		if len(args) == 0 {
			continue
		}
		cmd := strings.ToUpper(args[0])
		f.mu.Lock()
		f.commands = append(f.commands, strings.Join(args, " "))
		f.mu.Unlock()
		switch cmd {
		case "AUTH":
			if len(args) == 2 && args[1] == f.password {
				authed = true
				_, _ = bw.WriteString("+OK\r\n")
			} else {
				_, _ = bw.WriteString("-ERR invalid password\r\n")
			}
		case "GET":
			if !authed {
				_, _ = bw.WriteString("-NOAUTH Authentication required.\r\n")
			} else if v, ok := f.data[args[1]]; ok {
				_, _ = fmt.Fprintf(bw, "$%d\r\n%s\r\n", len(v), v)
			} else {
				_, _ = bw.WriteString("$-1\r\n")
			}
		case "SET":
			if !authed {
				_, _ = bw.WriteString("-NOAUTH Authentication required.\r\n")
			} else {
				f.mu.Lock()
				f.data[args[1]] = args[2]
				f.mu.Unlock()
				_, _ = bw.WriteString("+OK\r\n")
			}
		default:
			_, _ = bw.WriteString("-ERR unknown command\r\n")
		}
		_ = bw.Flush()
	}
}

func readCommand(br *bufio.Reader) ([]string, error) {
	line, err := br.ReadString('\n')
	if err != nil {
		return nil, err
	}
	line = strings.TrimRight(line, "\r\n")
	if !strings.HasPrefix(line, "*") {
		return nil, errors.New("expected array")
	}
	n, err := strconv.Atoi(line[1:])
	if err != nil {
		return nil, err
	}
	args := make([]string, 0, n)
	for i := 0; i < n; i++ {
		lenLine, err := br.ReadString('\n')
		if err != nil {
			return nil, err
		}
		lenLine = strings.TrimRight(lenLine, "\r\n")
		if !strings.HasPrefix(lenLine, "$") {
			return nil, errors.New("expected bulk string")
		}
		size, err := strconv.Atoi(lenLine[1:])
		if err != nil {
			return nil, err
		}
		buf := make([]byte, size+2)
		if _, err := io.ReadFull(br, buf); err != nil {
			return nil, err
		}
		args = append(args, string(buf[:size]))
	}
	return args, nil
}

func TestRedisGetSet(t *testing.T) {
	f := startFakeRedis(t, "")
	client := NewRedis(f.ln.Addr().String(), "")
	ctx := context.Background()

	if v, hit, err := client.Get(ctx, "missing"); err != nil || hit || v != "" {
		t.Fatalf("missing key: v=%q hit=%v err=%v", v, hit, err)
	}
	if err := client.Set(ctx, "k", "hello world", 30*time.Second); err != nil {
		t.Fatalf("set: %v", err)
	}
	v, hit, err := client.Get(ctx, "k")
	if err != nil || !hit || v != "hello world" {
		t.Fatalf("get: v=%q hit=%v err=%v", v, hit, err)
	}
	f.mu.Lock()
	joined := strings.Join(f.commands, "|")
	f.mu.Unlock()
	if !strings.Contains(joined, "SET k hello world PX 30000") {
		t.Fatalf("expected SET with PX, got %s", joined)
	}
}

func TestRedisAuth(t *testing.T) {
	f := startFakeRedis(t, "secret")
	bad := NewRedis(f.ln.Addr().String(), "wrong")
	if err := bad.Set(context.Background(), "k", "v", 0); err == nil {
		t.Fatal("expected auth error")
	}
	good := NewRedis(f.ln.Addr().String(), "secret")
	if err := good.Set(context.Background(), "k", "v", 0); err != nil {
		t.Fatalf("set with auth failed: %v", err)
	}
	v, hit, err := good.Get(context.Background(), "k")
	if err != nil || !hit || v != "v" {
		t.Fatalf("get with auth: v=%q hit=%v err=%v", v, hit, err)
	}
}

func TestRedisDialFailure(t *testing.T) {
	client := NewRedis("127.0.0.1:1", "")
	client.Timeout = 200 * time.Millisecond
	if _, _, err := client.Get(context.Background(), "k"); err == nil {
		t.Fatal("expected dial error")
	}
}
