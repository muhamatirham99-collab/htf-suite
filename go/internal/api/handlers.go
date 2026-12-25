package api

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"strconv"
	"strings"
	"time"

	"github.com/muhamatirham99-collab/htf-suite/go/internal/fetcher"
)

const (
	minLimit     = 1
	maxLimit     = 10000
	defaultLimit = 1000
)

type ohlcvResponse struct {
	Exchange  string           `json:"exchange"`
	Symbol    string           `json:"symbol"`
	Timeframe string           `json:"timeframe"`
	Count     int              `json:"count"`
	Candles   []fetcher.Candle `json:"candles"`
}

func (s *Server) handleRoot(w http.ResponseWriter, r *http.Request) {
	if r.URL.Path != "/" {
		writeError(w, http.StatusNotFound, "not found")
		return
	}
	if r.Method != http.MethodGet && r.Method != http.MethodHead {
		writeError(w, http.StatusMethodNotAllowed, "method not allowed")
		return
	}
	writeJSON(w, http.StatusOK, map[string]interface{}{
		"service": "htf-fetcher",
		"version": s.version(),
		"endpoints": []string{
			"GET /health",
			"GET /ohlcv?symbol=BTCUSDT&exchange=binance|bybit&timeframe=15min&limit=1000",
			"GET /symbols?exchange=binance|bybit",
			"GET /stream?symbol=BTCUSDT&exchange=binance&timeframe=15min&interval=5s (SSE)",
		},
	})
}

func (s *Server) handleHealth(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodGet {
		writeError(w, http.StatusMethodNotAllowed, "method not allowed")
		return
	}
	writeJSON(w, http.StatusOK, map[string]interface{}{
		"status":  "ok",
		"service": "htf-fetcher",
		"version": s.version(),
		"time":    time.Now().UTC().Format(time.RFC3339),
		"cache":   s.Cache != nil,
	})
}

func normaliseExchange(raw string) (string, bool) {
	switch strings.ToLower(strings.TrimSpace(raw)) {
	case "", "binance":
		return "binance", true
	case "bybit":
		return "bybit", true
	default:
		return "", false
	}
}

func (s *Server) handleOHLCV(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodGet {
		writeError(w, http.StatusMethodNotAllowed, "method not allowed")
		return
	}
	q := r.URL.Query()
	symbol := strings.ToUpper(strings.TrimSpace(q.Get("symbol")))
	if symbol == "" {
		writeError(w, http.StatusBadRequest, "symbol is required")
		return
	}
	exchange, ok := normaliseExchange(q.Get("exchange"))
	if !ok {
		writeError(w, http.StatusBadRequest, "exchange must be 'binance' or 'bybit'")
		return
	}
	timeframe := strings.TrimSpace(q.Get("timeframe"))
	if timeframe == "" {
		timeframe = "15min"
	}
	limit := defaultLimit
	if raw := strings.TrimSpace(q.Get("limit")); raw != "" {
		parsed, err := strconv.Atoi(raw)
		if err != nil || parsed < minLimit {
			writeError(w, http.StatusBadRequest, "limit must be a positive integer")
			return
		}
		limit = parsed
	}
	if limit > maxLimit {
		limit = maxLimit
	}
	if _, err := fetcherInterval(exchange, timeframe); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}

	cacheKey := fmt.Sprintf("htf:ohlcv:%s:%s:%s:%d", exchange, symbol, timeframe, limit)
	if s.Cache != nil {
		if cached, hit, err := s.Cache.Get(r.Context(), cacheKey); err == nil && hit && cached != "" {
			w.Header().Set("X-Cache", "HIT")
			writeRawJSON(w, http.StatusOK, cached)
			return
		} else if err != nil {
			s.logf("cache get failed: %v", err)
		}
	}

	ctx, cancel := context.WithTimeout(r.Context(), 30*time.Second)
	defer cancel()
	candles, err := s.Fetcher.Fetch(ctx, exchange, symbol, timeframe, limit)
	if err != nil {
		s.logf("fetch %s %s %s failed: %v", exchange, symbol, timeframe, err)
		writeError(w, http.StatusBadGateway, err.Error())
		return
	}
	payload := ohlcvResponse{
		Exchange:  exchange,
		Symbol:    symbol,
		Timeframe: timeframe,
		Count:     len(candles),
		Candles:   candles,
	}
	body, err := json.Marshal(payload)
	if err != nil {
		writeError(w, http.StatusInternalServerError, "failed to encode candles")
		return
	}
	if s.Cache != nil {
		if err := s.Cache.Set(r.Context(), cacheKey, string(body), s.ttl()); err != nil {
			s.logf("cache set failed: %v", err)
		}
	}
	w.Header().Set("X-Cache", "MISS")
	writeRawJSON(w, http.StatusOK, string(body))
}

func (s *Server) handleSymbols(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodGet {
		writeError(w, http.StatusMethodNotAllowed, "method not allowed")
		return
	}
	exchange, ok := normaliseExchange(r.URL.Query().Get("exchange"))
	if !ok {
		writeError(w, http.StatusBadRequest, "exchange must be 'binance' or 'bybit'")
		return
	}
	ctx, cancel := context.WithTimeout(r.Context(), 20*time.Second)
	defer cancel()
	symbols, err := s.Fetcher.Symbols(ctx, exchange)
	if err != nil {
		s.logf("symbols %s failed: %v", exchange, err)
		writeError(w, http.StatusBadGateway, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, map[string]interface{}{
		"exchange": exchange,
		"count":    len(symbols),
		"symbols":  symbols,
	})
}

func fetcherInterval(exchange, timeframe string) (string, error) {
	if exchange == "bybit" {
		return fetcher.BybitInterval(timeframe)
	}
	return fetcher.BinanceInterval(timeframe)
}

func parseInterval(raw string) time.Duration {
	raw = strings.TrimSpace(raw)
	if raw == "" {
		return 5 * time.Second
	}
	if seconds, err := strconv.Atoi(raw); err == nil {
		raw = strconv.Itoa(seconds) + "s"
	}
	d, err := time.ParseDuration(raw)
	if err != nil {
		return 5 * time.Second
	}
	if d < time.Second {
		d = time.Second
	}
	if d > 60*time.Second {
		d = 60 * time.Second
	}
	return d
}

// handleStream is a Server-Sent Events endpoint that pushes the latest candle
// for the requested market on each poll tick.
func (s *Server) handleStream(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodGet {
		writeError(w, http.StatusMethodNotAllowed, "method not allowed")
		return
	}
	q := r.URL.Query()
	symbol := strings.ToUpper(strings.TrimSpace(q.Get("symbol")))
	if symbol == "" {
		writeError(w, http.StatusBadRequest, "symbol is required")
		return
	}
	exchange, ok := normaliseExchange(q.Get("exchange"))
	if !ok {
		writeError(w, http.StatusBadRequest, "exchange must be 'binance' or 'bybit'")
		return
	}
	timeframe := strings.TrimSpace(q.Get("timeframe"))
	if timeframe == "" {
		timeframe = "15min"
	}
	if _, err := fetcherInterval(exchange, timeframe); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	flusher, ok := w.(http.Flusher)
	if !ok {
		writeError(w, http.StatusInternalServerError, "streaming unsupported")
		return
	}
	interval := parseInterval(q.Get("interval"))

	w.Header().Set("Content-Type", "text/event-stream; charset=utf-8")
	w.Header().Set("Cache-Control", "no-cache")
	w.Header().Set("Connection", "keep-alive")
	w.Header().Set("X-Accel-Buffering", "no")
	w.WriteHeader(http.StatusOK)
	_, _ = fmt.Fprint(w, "retry: 3000\n\n")
	flusher.Flush()

	ctx := r.Context()
	ticker := time.NewTicker(interval)
	defer ticker.Stop()

	sendLatest := func() bool {
		fetchCtx, cancel := context.WithTimeout(ctx, 15*time.Second)
		defer cancel()
		candles, err := s.Fetcher.Fetch(fetchCtx, exchange, symbol, timeframe, 2)
		if err != nil {
			s.logf("stream fetch %s %s failed: %v", exchange, symbol, err)
			payload, _ := json.Marshal(map[string]string{"error": err.Error()})
			if _, writeErr := fmt.Fprintf(w, "event: error\ndata: %s\n\n", payload); writeErr != nil {
				return false
			}
			flusher.Flush()
			return true
		}
		latest := candles[len(candles)-1]
		payload, _ := json.Marshal(map[string]interface{}{
			"exchange":  exchange,
			"symbol":    symbol,
			"timeframe": timeframe,
			"candle":    latest,
		})
		if _, writeErr := fmt.Fprintf(w, "event: candle\ndata: %s\n\n", payload); writeErr != nil {
			return false
		}
		flusher.Flush()
		return true
	}

	if !sendLatest() {
		return
	}
	for {
		select {
		case <-ctx.Done():
			return
		case <-ticker.C:
			if !sendLatest() {
				return
			}
		}
	}
}
