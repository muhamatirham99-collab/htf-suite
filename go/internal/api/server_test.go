package api

import (
	"bufio"
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"github.com/muhamatirham99-collab/htf-suite/go/internal/fetcher"
)

type memCache struct {
	mu     sync.Mutex
	data   map[string]string
	gets   int
	sets   int
	getErr error
}

func newMemCache() *memCache {
	return &memCache{data: make(map[string]string)}
}

func (m *memCache) Get(_ context.Context, key string) (string, bool, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	m.gets++
	if m.getErr != nil {
		return "", false, m.getErr
	}
	v, ok := m.data[key]
	return v, ok, nil
}

func (m *memCache) Set(_ context.Context, key, value string, _ time.Duration) error {
	m.mu.Lock()
	defer m.mu.Unlock()
	m.sets++
	m.data[key] = value
	return nil
}

func binanceStub(t *testing.T) (*httptest.Server, *int32) {
	t.Helper()
	var calls int32
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/api/v3/klines":
			atomic.AddInt32(&calls, 1)
			rows := [][]interface{}{
				{1704067200000, "100.0", "101.0", "99.5", "100.5", "12.5"},
				{1704068100000, "100.5", "102.0", "100.0", "101.5", "13.5"},
				{1704069000000, "101.5", "103.0", "101.0", "102.5", "14.5"},
			}
			_ = json.NewEncoder(w).Encode(rows)
		case "/api/v3/exchangeInfo":
			_, _ = w.Write([]byte(`{"symbols":[{"symbol":"BTCUSDT","status":"TRADING"},{"symbol":"ETHUSDT","status":"TRADING"},{"symbol":"OLDUSDT","status":"BREAK"}]}`))
		default:
			http.NotFound(w, r)
		}
	}))
	return srv, &calls
}

func newTestServer(t *testing.T, cache *memCache) (*Server, *int32, func()) {
	t.Helper()
	upstream, calls := binanceStub(t)
	client := fetcher.NewClient()
	client.BinanceBaseURL = upstream.URL
	client.RetryBaseDelay = time.Millisecond
	var c interface {
		Get(context.Context, string) (string, bool, error)
		Set(context.Context, string, string, time.Duration) error
	}
	if cache != nil {
		c = cache
	}
	server := New(client, c)
	return server, calls, upstream.Close
}

func TestHealth(t *testing.T) {
	server, _, cleanup := newTestServer(t, nil)
	defer cleanup()
	req := httptest.NewRequest(http.MethodGet, "/health", nil)
	rec := httptest.NewRecorder()
	server.Handler().ServeHTTP(rec, req)
	if rec.Code != http.StatusOK {
		t.Fatalf("status = %d, want 200", rec.Code)
	}
	var payload map[string]interface{}
	if err := json.Unmarshal(rec.Body.Bytes(), &payload); err != nil {
		t.Fatalf("invalid JSON: %v", err)
	}
	if payload["status"] != "ok" || payload["service"] != "htf-fetcher" {
		t.Fatalf("unexpected payload: %v", payload)
	}
	if rec.Header().Get("Access-Control-Allow-Origin") != "*" {
		t.Fatal("missing CORS header")
	}
}

func TestOHLCVSuccessAndCache(t *testing.T) {
	cache := newMemCache()
	server, calls, cleanup := newTestServer(t, cache)
	defer cleanup()
	handler := server.Handler()

	req := httptest.NewRequest(http.MethodGet, "/ohlcv?symbol=btcusdt&exchange=binance&timeframe=15min&limit=3", nil)
	rec := httptest.NewRecorder()
	handler.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK {
		t.Fatalf("status = %d body=%s", rec.Code, rec.Body.String())
	}
	if rec.Header().Get("X-Cache") != "MISS" {
		t.Fatalf("expected X-Cache MISS, got %q", rec.Header().Get("X-Cache"))
	}
	var payload ohlcvResponse
	if err := json.Unmarshal(rec.Body.Bytes(), &payload); err != nil {
		t.Fatalf("decode response: %v", err)
	}
	if payload.Symbol != "BTCUSDT" || payload.Exchange != "binance" || payload.Timeframe != "15min" {
		t.Fatalf("unexpected metadata: %+v", payload)
	}
	if payload.Count != 3 || len(payload.Candles) != 3 {
		t.Fatalf("expected 3 candles, got %d", len(payload.Candles))
	}
	if payload.Candles[0].Timestamp != "2024-01-01T00:00:00Z" {
		t.Fatalf("unexpected first timestamp: %s", payload.Candles[0].Timestamp)
	}
	if payload.Candles[2].Close != 102.5 || payload.Candles[2].Volume != 14.5 {
		t.Fatalf("unexpected last candle: %+v", payload.Candles[2])
	}
	if atomic.LoadInt32(calls) != 1 {
		t.Fatalf("expected 1 upstream call, got %d", calls)
	}
	if cache.sets != 1 {
		t.Fatalf("expected 1 cache set, got %d", cache.sets)
	}

	// Second identical request must be served from the cache.
	req2 := httptest.NewRequest(http.MethodGet, "/ohlcv?symbol=btcusdt&exchange=binance&timeframe=15min&limit=3", nil)
	rec2 := httptest.NewRecorder()
	handler.ServeHTTP(rec2, req2)
	if rec2.Code != http.StatusOK || rec2.Header().Get("X-Cache") != "HIT" {
		t.Fatalf("expected cache hit, got status=%d X-Cache=%q", rec2.Code, rec2.Header().Get("X-Cache"))
	}
	if atomic.LoadInt32(calls) != 1 {
		t.Fatalf("cache hit should not call upstream, got %d calls", calls)
	}
	if rec2.Body.String() != rec.Body.String() {
		t.Fatal("cached body differs from original response")
	}
}

func TestOHLCVValidation(t *testing.T) {
	server, _, cleanup := newTestServer(t, nil)
	defer cleanup()
	handler := server.Handler()
	cases := []struct {
		url  string
		want int
	}{
		{"/ohlcv", http.StatusBadRequest},
		{"/ohlcv?symbol=BTCUSDT&exchange=kraken", http.StatusBadRequest},
		{"/ohlcv?symbol=BTCUSDT&limit=0", http.StatusBadRequest},
		{"/ohlcv?symbol=BTCUSDT&limit=abc", http.StatusBadRequest},
		{"/ohlcv?symbol=BTCUSDT&timeframe=17min", http.StatusBadRequest},
	}
	for _, tc := range cases {
		rec := httptest.NewRecorder()
		handler.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, tc.url, nil))
		if rec.Code != tc.want {
			t.Errorf("GET %s -> %d, want %d (body=%s)", tc.url, rec.Code, tc.want, rec.Body.String())
		}
	}
	// Unsupported method.
	rec := httptest.NewRecorder()
	handler.ServeHTTP(rec, httptest.NewRequest(http.MethodPost, "/ohlcv?symbol=BTCUSDT", nil))
	if rec.Code != http.StatusMethodNotAllowed {
		t.Errorf("POST /ohlcv -> %d, want 405", rec.Code)
	}
}

func TestOHLCVUpstreamFailure(t *testing.T) {
	failing := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusInternalServerError)
	}))
	defer failing.Close()
	client := fetcher.NewClient()
	client.BinanceBaseURL = failing.URL
	client.MaxRetries = 1
	client.RetryBaseDelay = time.Millisecond
	server := New(client, nil)
	rec := httptest.NewRecorder()
	server.Handler().ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/ohlcv?symbol=BTCUSDT&limit=3", nil))
	if rec.Code != http.StatusBadGateway {
		t.Fatalf("status = %d, want 502 (body=%s)", rec.Code, rec.Body.String())
	}
	if !strings.Contains(rec.Body.String(), "error") {
		t.Fatalf("expected error payload, got %s", rec.Body.String())
	}
}

func TestSymbols(t *testing.T) {
	server, _, cleanup := newTestServer(t, nil)
	defer cleanup()
	rec := httptest.NewRecorder()
	server.Handler().ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/symbols?exchange=binance", nil))
	if rec.Code != http.StatusOK {
		t.Fatalf("status = %d body=%s", rec.Code, rec.Body.String())
	}
	var payload struct {
		Exchange string   `json:"exchange"`
		Count    int      `json:"count"`
		Symbols  []string `json:"symbols"`
	}
	if err := json.Unmarshal(rec.Body.Bytes(), &payload); err != nil {
		t.Fatalf("decode: %v", err)
	}
	if payload.Exchange != "binance" || payload.Count != 2 {
		t.Fatalf("unexpected payload: %+v", payload)
	}
	if len(payload.Symbols) != 2 || payload.Symbols[0] != "BTCUSDT" || payload.Symbols[1] != "ETHUSDT" {
		t.Fatalf("unexpected symbols: %v", payload.Symbols)
	}
}

func TestRootAndNotFound(t *testing.T) {
	server, _, cleanup := newTestServer(t, nil)
	defer cleanup()
	rec := httptest.NewRecorder()
	server.Handler().ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/", nil))
	if rec.Code != http.StatusOK || !strings.Contains(rec.Body.String(), "htf-fetcher") {
		t.Fatalf("unexpected root response: %d %s", rec.Code, rec.Body.String())
	}
	rec = httptest.NewRecorder()
	server.Handler().ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/nope", nil))
	if rec.Code != http.StatusNotFound {
		t.Fatalf("expected 404, got %d", rec.Code)
	}
}

func TestStreamSendsCandleEvent(t *testing.T) {
	server, _, cleanup := newTestServer(t, nil)
	defer cleanup()
	front := httptest.NewServer(server.Handler())
	defer front.Close()

	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, front.URL+"/stream?symbol=BTCUSDT&exchange=binance&timeframe=15min&interval=1s", nil)
	if err != nil {
		t.Fatalf("new request: %v", err)
	}
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatalf("stream request failed: %v", err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		t.Fatalf("stream status = %d", resp.StatusCode)
	}
	if ct := resp.Header.Get("Content-Type"); !strings.Contains(ct, "text/event-stream") {
		t.Fatalf("unexpected content-type %q", ct)
	}
	scanner := bufio.NewScanner(resp.Body)
	var event, data string
	for scanner.Scan() {
		line := scanner.Text()
		if strings.HasPrefix(line, "event:") {
			event = strings.TrimSpace(strings.TrimPrefix(line, "event:"))
		}
		if strings.HasPrefix(line, "data:") {
			data = strings.TrimSpace(strings.TrimPrefix(line, "data:"))
			break
		}
	}
	if event != "candle" {
		t.Fatalf("expected candle event, got %q (data=%q)", event, data)
	}
	var payload struct {
		Exchange string         `json:"exchange"`
		Symbol   string         `json:"symbol"`
		Timeframe string        `json:"timeframe"`
		Candle   fetcher.Candle `json:"candle"`
	}
	if err := json.Unmarshal([]byte(data), &payload); err != nil {
		t.Fatalf("invalid SSE payload %q: %v", data, err)
	}
	if payload.Symbol != "BTCUSDT" || payload.Exchange != "binance" || payload.Candle.Close <= 0 {
		t.Fatalf("unexpected SSE payload: %+v", payload)
	}
	// Cancel explicitly to end the stream handler.
	cancel()
}

func TestParseInterval(t *testing.T) {
	cases := map[string]time.Duration{
		"":     5 * time.Second,
		"2s":   2 * time.Second,
		"3":    3 * time.Second,
		"500ms": time.Second,
		"5m":   60 * time.Second,
		"junk":  5 * time.Second,
	}
	for in, want := range cases {
		if got := parseInterval(in); got != want {
			t.Errorf("parseInterval(%q) = %v, want %v", in, got, want)
		}
	}
}
