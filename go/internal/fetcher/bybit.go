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

// fetchBybit pages backwards through /v5/market/kline (linear category) and
// returns candles sorted oldest-first.
func (c *Client) fetchBybit(ctx context.Context, symbol, timeframe string, limit int) ([]Candle, error) {
	interval, err := BybitInterval(timeframe)
	if err != nil {
		return nil, err
	}
	rows := make([][]json.RawMessage, 0, limit)
	var endMs int64
	maxPages := (limit+999)/1000 + 2
	for page := 0; page < maxPages && len(rows) < limit; page++ {
		batch := limit - len(rows)
		if batch > 1000 {
			batch = 1000
		}
		q := url.Values{}
		q.Set("category", "linear")
		q.Set("symbol", symbol)
		q.Set("interval", interval)
		q.Set("limit", strconv.Itoa(batch))
		if endMs > 0 {
			q.Set("end", strconv.FormatInt(endMs, 10))
		}
		endpoint := klineQuery("/v5/market/kline", c.BybitBaseURL, q)
		var payload struct {
			RetCode int    `json:"retCode"`
			RetMsg  string `json:"retMsg"`
			Result  struct {
				List [][]json.RawMessage `json:"list"`
			} `json:"result"`
		}
		if err := c.getJSON(ctx, endpoint, &payload); err != nil {
			return nil, err
		}
		if payload.RetCode != 0 {
			return nil, fmt.Errorf("bybit error %d: %s", payload.RetCode, payload.RetMsg)
		}
		chunk := payload.Result.List
		if len(chunk) == 0 {
			break
		}
		// Bybit returns newest-first; flip into ascending order per page.
		sort.SliceStable(chunk, func(i, j int) bool {
			a, _ := parseFlexibleInt(chunk[i][0])
			b, _ := parseFlexibleInt(chunk[j][0])
			return a < b
		})
		rows = append(chunk, rows...)
		if len(chunk) < batch {
			break
		}
		firstTs, parseErr := parseFlexibleInt(chunk[0][0])
		if parseErr != nil || firstTs <= 0 {
			break
		}
		if endMs > 0 && firstTs-1 >= endMs {
			break
		}
		endMs = firstTs - 1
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
		return nil, fmt.Errorf("bybit returned no candles for %s %s", symbol, timeframe)
	}
	return candles, nil
}

func (c *Client) bybitSymbols(ctx context.Context) ([]string, error) {
	endpoint := strings.TrimRight(c.BybitBaseURL, "/") + "/v5/market/instruments-info?category=linear"
	var payload struct {
		RetCode int    `json:"retCode"`
		RetMsg  string `json:"retMsg"`
		Result  struct {
			List []struct {
				Symbol   string `json:"symbol"`
				Status   string `json:"status"`
				QuoteCoin string `json:"quoteCoin"`
			} `json:"list"`
		} `json:"result"`
	}
	if err := c.getJSON(ctx, endpoint, &payload); err != nil {
		return nil, err
	}
	if payload.RetCode != 0 {
		return nil, fmt.Errorf("bybit error %d: %s", payload.RetCode, payload.RetMsg)
	}
	out := make([]string, 0, len(payload.Result.List))
	for _, s := range payload.Result.List {
		if s.Symbol == "" {
			continue
		}
		if s.Status != "" && !strings.EqualFold(s.Status, "Trading") {
			continue
		}
		out = append(out, s.Symbol)
	}
	sort.Strings(out)
	return out, nil
}
