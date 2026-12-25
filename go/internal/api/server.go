// Package api implements the HTTP/SSE gateway around the exchange fetchers.
package api

import (
	"encoding/json"
	"log"
	"net/http"
	"time"

	"github.com/muhamatirham99-collab/htf-suite/go/internal/fetcher"
	"github.com/muhamatirham99-collab/htf-suite/go/internal/store"
)

// Version of the HTTP gateway.
const Version = "1.0.0"

// Server wires fetchers, an optional cache and HTTP handlers together.
type Server struct {
	Fetcher    *fetcher.Client
	Cache      store.Cache
	CacheTTL   time.Duration
	Version    string
	Logger     *log.Logger
	CORSOrigin string
}

// New returns a Server with sensible defaults.
func New(client *fetcher.Client, cache store.Cache) *Server {
	return &Server{
		Fetcher:    client,
		Cache:      cache,
		CacheTTL:   30 * time.Second,
		Version:    Version,
		CORSOrigin: "*",
	}
}

func (s *Server) version() string {
	if s.Version == "" {
		return Version
	}
	return s.Version
}

func (s *Server) origin() string {
	if s.CORSOrigin == "" {
		return "*"
	}
	return s.CORSOrigin
}

func (s *Server) ttl() time.Duration {
	if s.CacheTTL <= 0 {
		return 30 * time.Second
	}
	return s.CacheTTL
}

func (s *Server) logf(format string, args ...interface{}) {
	if s.Logger != nil {
		s.Logger.Printf(format, args...)
	}
}

// Handler returns the root HTTP handler with routes and middleware attached.
func (s *Server) Handler() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("/", s.handleRoot)
	mux.HandleFunc("/health", s.handleHealth)
	mux.HandleFunc("/ohlcv", s.handleOHLCV)
	mux.HandleFunc("/symbols", s.handleSymbols)
	mux.HandleFunc("/stream", s.handleStream)
	return s.withMiddleware(mux)
}

func (s *Server) withMiddleware(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Access-Control-Allow-Origin", s.origin())
		w.Header().Set("Access-Control-Allow-Headers", "Content-Type, Accept")
		w.Header().Set("Access-Control-Allow-Methods", "GET, OPTIONS")
		w.Header().Set("X-Content-Type-Options", "nosniff")
		if r.Method == http.MethodOptions {
			w.WriteHeader(http.StatusNoContent)
			return
		}
		defer func() {
			if rec := recover(); rec != nil {
				s.logf("panic serving %s %s: %v", r.Method, r.URL.Path, rec)
				writeError(w, http.StatusInternalServerError, "internal server error")
			}
		}()
		next.ServeHTTP(w, r)
	})
}

func writeJSON(w http.ResponseWriter, status int, payload interface{}) {
	body, err := json.Marshal(payload)
	if err != nil {
		http.Error(w, `{"error":"failed to encode response"}`, http.StatusInternalServerError)
		return
	}
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	_, _ = w.Write(body)
	_, _ = w.Write([]byte("\n"))
}

func writeRawJSON(w http.ResponseWriter, status int, body string) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	_, _ = w.Write([]byte(body))
	_, _ = w.Write([]byte("\n"))
}

func writeError(w http.ResponseWriter, status int, message string) {
	writeJSON(w, status, map[string]string{"error": message})
}
