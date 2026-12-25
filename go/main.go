// htf-fetcher — Go OHLCV gateway for the HTF Trading Suite.
//
// Two modes:
//
//	service : `htf-fetcher --addr :8080 [--redis localhost:6379]` (default)
//	          GET /health, /ohlcv, /symbols, /stream (SSE)
//	fetch   : `htf-fetcher --symbol BTCUSDT --exchange binance --timeframe 15min --limit 1000`
//	          prints the candle JSON once and exits.
package main

import (
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"log"
	"net/http"
	"os"
	"os/signal"
	"strings"
	"syscall"
	"time"

	"github.com/muhamatirham99-collab/htf-suite/go/internal/api"
	"github.com/muhamatirham99-collab/htf-suite/go/internal/fetcher"
	"github.com/muhamatirham99-collab/htf-suite/go/internal/store"
)

func envOr(key, fallback string) string {
	if v := strings.TrimSpace(os.Getenv(key)); v != "" {
		return v
	}
	return fallback
}

func main() {
	var (
		addr          = flag.String("addr", envOr("HTF_GO_ADDR", ":8080"), "HTTP listen address for service mode")
		redisAddr     = flag.String("redis", envOr("HTF_REDIS_ADDR", ""), "optional Redis address (host:port) for read-through caching")
		redisPassword = flag.String("redis-password", envOr("HTF_REDIS_PASSWORD", ""), "optional Redis password")
		cacheTTL      = flag.Duration("cache-ttl", 30*time.Second, "Redis cache TTL")
		symbol        = flag.String("symbol", "", "fetch mode: symbol (e.g. BTCUSDT); prints JSON to stdout and exits")
		exchange      = flag.String("exchange", "binance", "fetch mode: binance or bybit")
		timeframe     = flag.String("timeframe", "15min", "fetch mode: timeframe, e.g. 15min, 1h, 4h, 1d")
		limit         = flag.Int("limit", 1000, "fetch mode: number of candles")
		showVersion   = flag.Bool("version", false, "print version and exit")
	)
	flag.Parse()

	if *showVersion {
		fmt.Printf("htf-fetcher %s\n", fetcher.Version)
		return
	}

	client := fetcher.NewClient()

	if *symbol != "" {
		ctx, cancel := context.WithTimeout(context.Background(), 60*time.Second)
		defer cancel()
		candles, err := client.Fetch(ctx, *exchange, *symbol, *timeframe, *limit)
		if err != nil {
			log.Fatalf("fetch failed: %v", err)
		}
		payload := map[string]interface{}{
			"exchange":  *exchange,
			"symbol":    strings.ToUpper(*symbol),
			"timeframe": *timeframe,
			"count":     len(candles),
			"candles":   candles,
		}
		enc := json.NewEncoder(os.Stdout)
		enc.SetIndent("", "  ")
		if err := enc.Encode(payload); err != nil {
			log.Fatalf("encode failed: %v", err)
		}
		return
	}

	server := api.New(client, nil)
	if *redisAddr != "" {
		server.Cache = store.NewRedis(*redisAddr, *redisPassword)
		server.CacheTTL = *cacheTTL
	}
	server.Logger = log.Default()

	httpServer := &http.Server{
		Addr:              *addr,
		Handler:           server.Handler(),
		ReadHeaderTimeout: 10 * time.Second,
	}

	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	go func() {
		<-ctx.Done()
		shutdownCtx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
		defer cancel()
		_ = httpServer.Shutdown(shutdownCtx)
	}()

	log.Printf("htf-fetcher %s listening on %s (redis cache: %v)", fetcher.Version, *addr, *redisAddr != "")
	if err := httpServer.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
		log.Fatalf("server error: %v", err)
	}
	log.Printf("htf-fetcher stopped")
}
