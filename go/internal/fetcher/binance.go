package fetcher

import (
	"context"
	"encoding/json"
	"fmt"
	"net/url"
	"sort"
	"strconv"
	"strings"
)

// fetchBinance pages backwards through /api/v3/klines until `limit` candles
// are collected (or history is exhausted) and returns them oldest-first.
func (c *Client) fetchBinance(ctx context.Context, symbol, timeframe string, limit int) ([]Candle, error) {
	interval, err := BinanceInterval(timeframe)
	if err != nil {
		return nil, err
	}
	rows := make([][]json.RawMessage, 0, limit)
	var endTime int64
	maxPages := (limit+999)/1000 + 2
	for page := 0; page < maxPages && len(rows) < limit; page++ {
		batch := limit - len(rows)
		if batch > 1000 {
			batch = 1000
		}
		q := url.Values{}
		q.Set("symbol", symbol)
		q.Set("interval", interval)
		q.Set("limit", strconv.Itoa(batch))
		if endTime > 0 {
			q.Set("endTime", strconv.FormatInt(endTime, 10))
		}
		endpoint := klineQuery("/api/v3/klines", c.BinanceBaseURL, q)
		var chunk [][]json.RawMessage
		if err := c.getJSON(ctx, endpoint, &chunk); err != nil {
			return nil, err
		}
		if len(chunk) == 0 {
			break
		}
		rows = append(chunk, rows...)
		if len(chunk) < batch {
			break
		}
		firstTs, parseErr := parseFlexibleInt(chunk[0][0])
		if parseErr != nil || firstTs <= 0 {
			break
		}
		if endTime > 0 && firstTs-1 >= endTime {
			break // upstream ignored endTime; avoid an infinite loop
		}
		endTime = firstTs - 1
	}
	if len(rows) > limit {
		rows = rows[len(rows)-limit:]
	}
	candles := make([]Candle, 0, len(rows))
	for _, row := range rows {
		candle, rowErr := klineRowToCandle(row)
		if rowErr != nil {
			continue
		}
		candles = append(candles, candle)
	}
	candles = normalise(candles)
	if len(candles) == 0 {
		return nil, fmt.Errorf("binance returned no candles for %s %s", symbol, timeframe)
	}
	return candles, nil
}

func (c *Client) binanceSymbols(ctx context.Context) ([]string, error) {
	endpoint := strings.TrimRight(c.BinanceBaseURL, "/") + "/api/v3/exchangeInfo"
	var payload struct {
		Symbols []struct {
			Symbol string `json:"symbol"`
			Status string `json:"status"`
		} `json:"symbols"`
	}
	if err := c.getJSON(ctx, endpoint, &payload); err != nil {
		return nil, err
	}
	out := make([]string, 0, len(payload.Symbols))
	for _, s := range payload.Symbols {
		if s.Symbol == "" {
			continue
		}
		if s.Status != "" && !strings.EqualFold(s.Status, "TRADING") {
			continue
		}
		out = append(out, s.Symbol)
	}
	sort.Strings(out)
	return out, nil
}
