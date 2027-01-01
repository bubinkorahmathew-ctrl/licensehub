#!/usr/bin/env bash
# Read-only isolation & health verification for Sparkwings License Hub 2.0 (port 8801)
set -euo pipefail

echo "=== Running Docker containers (read-only) ==="
docker ps --format "table {{.Names}}\t{{.Image}}\t{{.Ports}}\t{{.Status}}"

echo ""
echo "=== License Hub 2.0 Liveness (127.0.0.1:8801) ==="
curl -fsS http://127.0.0.1:8801/health/ && echo ""

echo ""
echo "=== License Hub 2.0 Readiness (DB + Redis) ==="
curl -fsS http://127.0.0.1:8801/health/ready/ && echo ""

echo ""
echo "=== Legacy Production Port 8800 Check (read-only HTTP status) ==="
curl -s -o /dev/null -w "port 8800 HTTP status: %{http_code}\n" http://127.0.0.1:8800/ || true
