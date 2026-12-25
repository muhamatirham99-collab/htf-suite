// Package fetcher provides dependency-free OHLCV clients for Binance and
// Bybit with bounded retries and exponential backoff.
package fetcher

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"sort"
	"strconv"
	"strings"
	"time"
)

// Version of the Go fetcher module.
const Version = "1.0.0"

// Candle is the wire format consumed by the Python CLI (`htf fetch`).
type Candle struct {
	Timestamp string  `json:"timestamp"`
	Open      float64 `json:"open"`
	High      float64 `json:"high"`
	Low       float64 `json:"low"`
	Close     float64 `json:"close"`
	Volume    float64 `json:"volume"`
}

// Client talks to exchange REST APIs. Zero-value fields are not supported;
// construct it with NewClient.
type Client struct {
	HTTP           *http.Client
	BinanceBaseURL string
	BybitBaseURL   string
	MaxRetries     int
	RetryBaseDelay time.Duration
}

// NewClient returns a Client with production defaults.
func NewClient() *Client {
	return &Client{
		HTTP:           &http.Client{Timeout: 15 * time.Second},
		BinanceBaseURL: "https://api.binance.com",
		BybitBaseURL:   "https://api.bybit.com",
		MaxRetries:     3,
		RetryBaseDelay: 300 * time.Millisecond,
	}
}

var binanceIntervals = map[string]string{
	"1m": "1m", "1min": "1m",
	"3m": "3m", "3min": "3m",
	"5m": "5m", "5min": "5m",
	"15m": "15m", "15min": "15m",
	"30m": "30m", "30min": "30m",
	"1h": "1h", "60m": "1h",
	"2h": "2h", "4h": "4h", "6h": "6h", "8h": "8h", "12h": "12h",
	"1d": "1d", "1D": "1d", "1day": "1d",
	"1w": "1w", "1W": "1w", "1week": "1w",
}

// BinanceInterval normalises a suite timeframe (e.g. "15min", "4h") into a
// Binance kline interval.
func BinanceInterval(timeframe string) (string, error) {
	tf := strings.TrimSpace(timeframe)
	if tf == "" {
		tf = "15min"
	}
	if mapped, ok := binanceIntervals[tf]; ok {
		return mapped, nil
	}
	low := strings.ToLower(tf)
	if mapped, ok := binanceIntervals[low]; ok {
		return mapped, nil
	}
	return "", fmt.Errorf("unsupported binance timeframe %q", timeframe)
}

var bybitIntervals = map[string]string{
	"1m": "1", "1min": "1",
	"3m": "3", "3min": "3",
	"5m": "5", "5min": "5",
	"15m": "15", "15min": "15",
	"30m": "30", "30min": "30",
	"1h": "60", "60m": "60",
	"2h": "120", "4h": "240", "6h": "360", "12h": "720",
	"1d": "D", "1D": "D", "1day": "D",
	"1w": "W", "1W": "W", "1week": "W",
}

// BybitInterval normalises a suite timeframe into a Bybit kline interval.
func BybitInterval(timeframe string) (string, error) {
	tf := strings.TrimSpace(timeframe)
	if tf == "" {
		tf = "15min"
	}
	if mapped, ok := bybitIntervals[tf]; ok {
		return mapped, nil
	}
	low := strings.ToLower(tf)
	if mapped, ok := bybitIntervals[low]; ok {
		return mapped, nil
	}
	return "", fmt.Errorf("unsupported bybit timeframe %q", timeframe)
}

// Fetch downloads the most recent `limit` candles in ascending time order.
func (c *Client) Fetch(ctx context.Context, exchange, symbol, timeframe string, limit int) ([]Candle, error) {
	if limit <= 0 {
		return nil, errors.New("limit must be positive")
	}
	if limit > 100000 {
		return nil, errors.New("limit must be <= 100000")
	}
	symbol = strings.ToUpper(strings.TrimSpace(symbol))
	if symbol == "" {
		return nil, errors.New("symbol is required")
	}
	switch strings.ToLower(strings.TrimSpace(exchange)) {
	case "", "binance":
		return c.fetchBinance(ctx, symbol, timeframe, limit)
	case "bybit":
		return c.fetchBybit(ctx, symbol, timeframe, limit)
	default:
		return nil, fmt.Errorf("unsupported exchange %q (expected binance or bybit)", exchange)
	}
}

// Symbols lists tradable symbols for an exchange.
func (c *Client) Symbols(ctx context.Context, exchange string) ([]string, error) {
	switch strings.ToLower(strings.TrimSpace(exchange)) {
	case "", "binance":
		return c.binanceSymbols(ctx)
	case "bybit":
		return c.bybitSymbols(ctx)
	default:
		return nil, fmt.Errorf("unsupported exchange %q (expected binance or bybit)", exchange)
	}
}

// getJSON performs a GET request with retries + exponential backoff on network
// errors, HTTP 429 and HTTP 5xx. It decodes the JSON body into out.
func (c *Client) getJSON(ctx context.Context, rawURL string, out interface{}) error {
	attempts := c.MaxRetries
	if attempts < 1 {
		attempts = 1
	}
	delay := c.RetryBaseDelay
	if delay <= 0 {
		delay = 200 * time.Millisecond
	}
	var lastErr error
	for attempt := 1; attempt <= attempts; attempt++ {
		req, err := http.NewRequestWithContext(ctx, http.MethodGet, rawURL, nil)
		if err != nil {
			return err
		}
		req.Header.Set("User-Agent", "htf-suite/1.0")
		req.Header.Set("Accept", "application/json")

		resp, err := c.HTTP.Do(req)
		if err != nil {
			lastErr = err
		} else {
			body, readErr := io.ReadAll(io.LimitReader(resp.Body, 32<<20))
			resp.Body.Close()
			switch {
			case readErr != nil:
				lastErr = readErr
			case resp.StatusCode == http.StatusTooManyRequests || resp.StatusCode >= 500:
				lastErr = fmt.Errorf("upstream returned HTTP %d", resp.StatusCode)
			case resp.StatusCode >= 400:
				return fmt.Errorf("upstream returned HTTP %d: %s", resp.StatusCode, truncate(strings.TrimSpace(string(body)), 200))
			default:
				if err := json.Unmarshal(body, out); err != nil {
					return fmt.Errorf("decode upstream response: %w", err)
				}
				return nil
			}
		}
		if attempt == attempts {
			break
		}
		timer := time.NewTimer(delay)
		select {
		case <-ctx.Done():
			timer.Stop()
			return ctx.Err()
		case <-timer.C:
		}
		delay *= 2
	}
	if lastErr == nil {
		lastErr = errors.New("unknown upstream error")
	}
	return fmt.Errorf("request failed after %d attempt(s): %w", attempts, lastErr)
}

func truncate(s string, n int) string {
	if len(s) <= n {
		return s
	}
	return s[:n] + "..."
}

func parseFlexibleFloat(raw json.RawMessage) (float64, error) {
	s := strings.TrimSpace(string(raw))
	s = strings.Trim(s, `"`)
	if s == "" || s == "null" {
		return 0, errors.New("empty number")
	}
	return strconv.ParseFloat(s, 64)
}

func parseFlexibleInt(raw json.RawMessage) (int64, error) {
	s := strings.Trim(strings.TrimSpace(string(raw)), `"`)
	if s == "" || s == "null" {
		return 0, errors.New("empty integer")
	}
	return strconv.ParseInt(s, 10, 64)
}

func formatMillis(ms int64) string {
	return time.UnixMilli(ms).UTC().Format(time.RFC3339)
}

// normalise sorts candles ascending by timestamp and removes duplicates
// (keeping the last observation for a timestamp).
func normalise(candles []Candle) []Candle {
	if len(candles) == 0 {
		return candles
	}
	sort.SliceStable(candles, func(i, j int) bool { return candles[i].Timestamp < candles[j].Timestamp })
	out := make([]Candle, 0, len(candles))
	for _, c := range candles {
		if n := len(out); n > 0 && out[n-1].Timestamp == c.Timestamp {
			out[n-1] = c
			continue
		}
		out = append(out, c)
	}
	return out
}

func klineRowToCandle(row []json.RawMessage) (Candle, error) {
	if len(row) < 6 {
		return Candle{}, errors.New("kline row has fewer than 6 fields")
	}
	ts, err := parseFlexibleInt(row[0])
	if err != nil {
		return Candle{}, err
	}
	open, err := parseFlexibleFloat(row[1])
	if err != nil {
		return Candle{}, err
	}
	high, err := parseFlexibleFloat(row[2])
	if err != nil {
		return Candle{}, err
	}
	low, err := parseFlexibleFloat(row[3])
	if err != nil {
		return Candle{}, err
	}
	closes, err := parseFlexibleFloat(row[4])
	if err != nil {
		return Candle{}, err
	}
	vol, err := parseFlexibleFloat(row[5])
	if err != nil {
		vol = 0
	}
	return Candle{
		Timestamp: formatMillis(ts),
		Open:      open,
		High:      high,
		Low:       low,
		Close:     closes,
		Volume:    vol,
	}, nil
}

func klineQuery(basePath string, baseURL string, params url.Values) string {
	return strings.TrimRight(baseURL, "/") + basePath + "?" + params.Encode()
}
