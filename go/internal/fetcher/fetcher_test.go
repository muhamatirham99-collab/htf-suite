package fetcher

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strconv"
	"sync/atomic"
	"testing"
	"time"
)

func TestIntervalMapping(t *testing.T) {
	binance := map[string]string{
		"15m": "15m", "15min": "15m", "1h": "1h", "4h": "4h", "1d": "1d", "1D": "1d", "1w": "1w",
	}
	for in, want := range binance {
		got, err := BinanceInterval(in)
		if err != nil || got != want {
			t.Fatalf("BinanceInterval(%q) = (%q, %v), want %q", in, got, err, want)
		}
	}
	if _, err := BinanceInterval("17min"); err == nil {
		t.Fatal("expected error for unsupported binance interval")
	}
	bybit := map[string]string{
		"15m": "15", "15min": "15", "1h": "60", "4h": "240", "1d": "D", "1D": "D", "1w": "W",
	}
	for in, want := range bybit {
		got, err := BybitInterval(in)
		if err != nil || got != want {
			t.Fatalf("BybitInterval(%q) = (%q, %v), want %q", in, got, err, want)
		}
	}
	if _, err := BybitInterval("17min"); err == nil {
		t.Fatal("expected error for unsupported bybit interval")
	}
}

func TestParseFlexibleNumbers(t *testing.T) {
	if v, err := parseFlexibleFloat(json.RawMessage(`"123.5"`)); err != nil || v != 123.5 {
		t.Fatalf("quoted float: %v %v", v, err)
	}
	if v, err := parseFlexibleFloat(json.RawMessage(`42`)); err != nil || v != 42 {
		t.Fatalf("bare float: %v %v", v, err)
	}
	if v, err := parseFlexibleInt(json.RawMessage(`"1704067200000"`)); err != nil || v != 1704067200000 {
		t.Fatalf("quoted int: %v %v", v, err)
	}
	if _, err := parseFlexibleFloat(json.RawMessage(`null`)); err == nil {
		t.Fatal("expected error for null")
	}
}

func testKlines(n int) [][]string {
	start := time.Date(2024, 1, 1, 0, 0, 0, 0, time.UTC)
	rows := make([][]string, 0, n)
	for i := 0; i < n; i++ {
		ms := start.Add(time.Duration(i) * time.Minute).UnixMilli()
		price := 100.0 + float64(i)*0.1
		rows = append(rows, []string{
			strconv.FormatInt(ms, 10),
			fmt.Sprintf("%.2f", price),
			fmt.Sprintf("%.2f", price+0.5),
			fmt.Sprintf("%.2f", price-0.5),
			fmt.Sprintf("%.2f", price+0.1),
			fmt.Sprintf("%.2f", 10+float64(i)),
		})
	}
	return rows
}

func TestFetchBinancePagination(t *testing.T) {
	all := testKlines(2500)
	var calls int32
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/api/v3/klines" {
			http.NotFound(w, r)
			return
		}
		atomic.AddInt32(&calls, 1)
		if r.URL.Query().Get("symbol") != "BTCUSDT" || r.URL.Query().Get("interval") != "15m" {
			t.Errorf("unexpected query: %s", r.URL.RawQuery)
		}
		limit, _ := strconv.Atoi(r.URL.Query().Get("limit"))
		endTime := int64(0)
		if raw := r.URL.Query().Get("endTime"); raw != "" {
			endTime, _ = strconv.ParseInt(raw, 10, 64)
		}
		filtered := make([][]string, 0)
		for _, row := range all {
			ts, _ := strconv.ParseInt(row[0], 10, 64)
			if endTime == 0 || ts <= endTime {
				filtered = append(filtered, row)
			}
		}
		if len(filtered) > limit {
			filtered = filtered[len(filtered)-limit:]
		}
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(filtered)
	}))
	defer srv.Close()

	client := NewClient()
	client.BinanceBaseURL = srv.URL
	candles, err := client.Fetch(context.Background(), "binance", "btcusdt", "15min", 1500)
	if err != nil {
		t.Fatalf("Fetch failed: %v", err)
	}
	if len(candles) != 1500 {
		t.Fatalf("expected 1500 candles, got %d", len(candles))
	}
	if atomic.LoadInt32(&calls) != 2 {
		t.Fatalf("expected 2 upstream pages, got %d", calls)
	}
	wantFirst := time.Date(2024, 1, 1, 0, 0, 0, 0, time.UTC).Add(1000 * time.Minute).Format(time.RFC3339)
	if candles[0].Timestamp != wantFirst {
		t.Fatalf("first timestamp = %s, want %s", candles[0].Timestamp, wantFirst)
	}
	wantLast := time.Date(2024, 1, 1, 0, 0, 0, 0, time.UTC).Add(2499 * time.Minute).Format(time.RFC3339)
	if candles[len(candles)-1].Timestamp != wantLast {
		t.Fatalf("last timestamp = %s, want %s", candles[len(candles)-1].Timestamp, wantLast)
	}
	for i := 1; i < len(candles); i++ {
		if candles[i-1].Timestamp >= candles[i].Timestamp {
			t.Fatalf("candles not strictly ascending at %d", i)
		}
	}
	if candles[0].Close <= 0 || candles[0].Open <= 0 || candles[0].Volume <= 0 {
		t.Fatalf("unexpected zero prices: %+v", candles[0])
	}
}

func TestFetchBybitOrdering(t *testing.T) {
	all := testKlines(120)
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/v5/market/kline" {
			http.NotFound(w, r)
			return
		}
		if r.URL.Query().Get("category") != "linear" || r.URL.Query().Get("interval") != "240" {
			t.Errorf("unexpected query: %s", r.URL.RawQuery)
		}
		limit, _ := strconv.Atoi(r.URL.Query().Get("limit"))
		endMs := int64(0)
		if raw := r.URL.Query().Get("end"); raw != "" {
			endMs, _ = strconv.ParseInt(raw, 10, 64)
		}
		filtered := make([][]string, 0)
		for _, row := range all {
			ts, _ := strconv.ParseInt(row[0], 10, 64)
			if endMs == 0 || ts <= endMs {
				filtered = append(filtered, row)
			}
		}
		if len(filtered) > limit {
			filtered = filtered[len(filtered)-limit:]
		}
		reversed := make([][]string, 0, len(filtered))
		for i := len(filtered) - 1; i >= 0; i-- {
			reversed = append(reversed, filtered[i])
		}
		payload := map[string]interface{}{
			"retCode": 0,
			"retMsg":  "OK",
			"result":  map[string]interface{}{"list": reversed},
		}
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(payload)
	}))
	defer srv.Close()

	client := NewClient()
	client.BybitBaseURL = srv.URL
	candles, err := client.Fetch(context.Background(), "bybit", "ETHUSDT", "4h", 100)
	if err != nil {
		t.Fatalf("Fetch failed: %v", err)
	}
	if len(candles) != 100 {
		t.Fatalf("expected 100 candles, got %d", len(candles))
	}
	for i := 1; i < len(candles); i++ {
		if candles[i-1].Timestamp >= candles[i].Timestamp {
			t.Fatalf("candles not strictly ascending at %d", i)
		}
	}
	wantLast := time.Date(2024, 1, 1, 0, 0, 0, 0, time.UTC).Add(119 * time.Minute).Format(time.RFC3339)
	if candles[len(candles)-1].Timestamp != wantLast {
		t.Fatalf("last timestamp = %s, want %s", candles[len(candles)-1].Timestamp, wantLast)
	}
}

func TestRetryOnServerError(t *testing.T) {
	rows := testKlines(5)
	var attempts int32
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if atomic.AddInt32(&attempts, 1) < 3 {
			w.WriteHeader(http.StatusServiceUnavailable)
			_, _ = w.Write([]byte("busy"))
			return
		}
		_ = json.NewEncoder(w).Encode(rows)
	}))
	defer srv.Close()

	client := NewClient()
	client.BinanceBaseURL = srv.URL
	client.MaxRetries = 4
	client.RetryBaseDelay = time.Millisecond
	candles, err := client.Fetch(context.Background(), "binance", "BTCUSDT", "1h", 5)
	if err != nil {
		t.Fatalf("expected retry success, got %v", err)
	}
	if len(candles) != 5 {
		t.Fatalf("expected 5 candles, got %d", len(candles))
	}
	if atomic.LoadInt32(&attempts) != 3 {
		t.Fatalf("expected 3 attempts, got %d", attempts)
	}
}

func TestClientErrorIsNotRetried(t *testing.T) {
	var attempts int32
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		atomic.AddInt32(&attempts, 1)
		w.WriteHeader(http.StatusBadRequest)
		_, _ = w.Write([]byte(`{"code":-1121,"msg":"Invalid symbol."}`))
	}))
	defer srv.Close()

	client := NewClient()
	client.BinanceBaseURL = srv.URL
	client.MaxRetries = 3
	client.RetryBaseDelay = time.Millisecond
	if _, err := client.Fetch(context.Background(), "binance", "NOPE", "1h", 5); err == nil {
		t.Fatal("expected error for HTTP 400")
	}
	if atomic.LoadInt32(&attempts) != 1 {
		t.Fatalf("expected 1 attempt, got %d", attempts)
	}
}

func TestFetchValidation(t *testing.T) {
	client := NewClient()
	if _, err := client.Fetch(context.Background(), "binance", "BTCUSDT", "1h", 0); err == nil {
		t.Fatal("expected error for limit=0")
	}
	if _, err := client.Fetch(context.Background(), "binance", "", "1h", 10); err == nil {
		t.Fatal("expected error for empty symbol")
	}
	if _, err := client.Fetch(context.Background(), "kraken", "BTCUSDT", "1h", 10); err == nil {
		t.Fatal("expected error for unsupported exchange")
	}
}

func TestNormaliseDedupes(t *testing.T) {
	in := []Candle{
		{Timestamp: "2024-01-01T00:15:00Z", Close: 2},
		{Timestamp: "2024-01-01T00:00:00Z", Close: 1},
		{Timestamp: "2024-01-01T00:15:00Z", Close: 3},
	}
	out := normalise(in)
	if len(out) != 2 {
		t.Fatalf("expected 2 candles, got %d", len(out))
	}
	if out[0].Timestamp != "2024-01-01T00:00:00Z" || out[1].Close != 3 {
		t.Fatalf("unexpected normalise result: %+v", out)
	}
}
