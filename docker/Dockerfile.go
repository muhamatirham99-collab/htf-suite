# Go ingestion gateway — build from the repository root:
#   docker build -f docker/Dockerfile.go -t htf-suite-fetcher .
FROM golang:1.22-alpine AS builder
WORKDIR /src
ENV CGO_ENABLED=0 GOOS=linux GOFLAGS=-trimpath

COPY go/go.mod ./
COPY go/ ./
RUN go mod download 2>/dev/null || true \
    && go vet ./... \
    && go build -ldflags="-s -w" -o /out/htf-fetcher .

FROM alpine:3.20 AS runtime
RUN apk add --no-cache ca-certificates tzdata wget \
    && adduser -D -H -u 10001 htf
USER htf
WORKDIR /app
COPY --from=builder /out/htf-fetcher /app/htf-fetcher

ENV HTF_GO_ADDR=:8080
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD wget -q -O /dev/null http://127.0.0.1:8080/health || exit 1

ENTRYPOINT ["/app/htf-fetcher"]
