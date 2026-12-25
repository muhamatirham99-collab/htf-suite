// Package store implements a tiny, dependency-free RESP client used as an
// optional read-through cache in front of exchange requests.
//
// Only the commands needed by the gateway are implemented (AUTH, GET, SET with
// optional millisecond TTL). A new TCP connection is opened per operation, which
// keeps the implementation free of external dependencies and pool state.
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
	"time"
)

// Cache is the minimal cache contract consumed by the API server.
type Cache interface {
	Get(ctx context.Context, key string) (string, bool, error)
	Set(ctx context.Context, key, value string, ttl time.Duration) error
}

// Redis is a small RESP2 client.
type Redis struct {
	Addr     string
	Password string
	Timeout  time.Duration
}

// NewRedis returns a client for the given address (host:port).
func NewRedis(addr, password string) *Redis {
	return &Redis{Addr: addr, Password: password, Timeout: 2 * time.Second}
}

// Get returns (value, true, nil) on a hit, ("", false, nil) on a miss.
func (r *Redis) Get(ctx context.Context, key string) (string, bool, error) {
	reply, isNil, err := r.do(ctx, "GET", key)
	if err != nil {
		return "", false, err
	}
	if isNil {
		return "", false, nil
	}
	return reply, true, nil
}

// Set stores value under key. A positive ttl is sent as PX milliseconds.
func (r *Redis) Set(ctx context.Context, key, value string, ttl time.Duration) error {
	args := []string{"SET", key, value}
	if ttl > 0 {
		args = append(args, "PX", strconv.FormatInt(ttl.Milliseconds(), 10))
	}
	_, _, err := r.do(ctx, args...)
	return err
}

func (r *Redis) timeout() time.Duration {
	if r.Timeout <= 0 {
		return 2 * time.Second
	}
	return r.Timeout
}

func (r *Redis) do(ctx context.Context, args ...string) (string, bool, error) {
	if r.Addr == "" {
		return "", false, errors.New("redis address is empty")
	}
	dialer := &net.Dialer{Timeout: r.timeout()}
	conn, err := dialer.DialContext(ctx, "tcp", r.Addr)
	if err != nil {
		return "", false, fmt.Errorf("redis dial: %w", err)
	}
	defer conn.Close()
	deadline := time.Now().Add(r.timeout())
	if dl, ok := ctx.Deadline(); ok && dl.Before(deadline) {
		deadline = dl
	}
	if err := conn.SetDeadline(deadline); err != nil {
		return "", false, err
	}
	bw := bufio.NewWriter(conn)
	br := bufio.NewReader(conn)
	if r.Password != "" {
		if err := writeCommand(bw, "AUTH", r.Password); err != nil {
			return "", false, err
		}
		if err := bw.Flush(); err != nil {
			return "", false, err
		}
		if _, _, err := readReply(br); err != nil {
			return "", false, fmt.Errorf("redis auth: %w", err)
		}
	}
	if err := writeCommand(bw, args...); err != nil {
		return "", false, err
	}
	if err := bw.Flush(); err != nil {
		return "", false, err
	}
	return readReply(br)
}

func writeCommand(w *bufio.Writer, args ...string) error {
	if _, err := fmt.Fprintf(w, "*%d\r\n", len(args)); err != nil {
		return err
	}
	for _, arg := range args {
		if _, err := fmt.Fprintf(w, "$%d\r\n%s\r\n", len(arg), arg); err != nil {
			return err
		}
	}
	return nil
}

func readReply(r *bufio.Reader) (string, bool, error) {
	line, err := r.ReadString('\n')
	if err != nil {
		return "", false, fmt.Errorf("redis read: %w", err)
	}
	line = strings.TrimRight(line, "\r\n")
	if line == "" {
		return "", false, errors.New("redis: empty reply")
	}
	prefix := line[0]
	payload := line[1:]
	switch prefix {
	case '+':
		return payload, false, nil
	case '-':
		return "", false, errors.New("redis error: " + payload)
	case ':':
		return payload, false, nil
	case '$':
		n, convErr := strconv.Atoi(payload)
		if convErr != nil {
			return "", false, fmt.Errorf("redis: invalid bulk length %q", payload)
		}
		if n < 0 {
			return "", true, nil
		}
		buf := make([]byte, n+2)
		if _, readErr := io.ReadFull(r, buf); readErr != nil {
			return "", false, fmt.Errorf("redis bulk read: %w", readErr)
		}
		return string(buf[:n]), false, nil
	case '*':
		n, convErr := strconv.Atoi(payload)
		if convErr != nil {
			return "", false, fmt.Errorf("redis: invalid array length %q", payload)
		}
		if n < 0 {
			return "", true, nil
		}
		return "", false, fmt.Errorf("redis: array replies are not supported")
	default:
		return "", false, fmt.Errorf("redis: unexpected reply prefix %q", prefix)
	}
}
