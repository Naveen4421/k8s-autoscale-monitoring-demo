"""
Sample Python Flask application with Prometheus metrics instrumentation.
Exposes /metrics endpoint for Prometheus scraping.
"""

import time
import random
import os
from flask import Flask, jsonify, request
from prometheus_client import Counter, Histogram, Gauge, generate_latest, CONTENT_TYPE_LATEST
import prometheus_client

app = Flask(__name__)

# ── Prometheus metrics ──────────────────────────────────────────────────────
REQUEST_COUNT = Counter(
    "app_requests_total",
    "Total number of HTTP requests",
    ["method", "endpoint", "status_code"],
)

REQUEST_LATENCY = Histogram(
    "app_request_duration_seconds",
    "HTTP request latency in seconds",
    ["method", "endpoint"],
    buckets=[0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0],
)

ACTIVE_REQUESTS = Gauge(
    "app_active_requests",
    "Number of currently active requests",
)

ERROR_COUNT = Counter(
    "app_errors_total",
    "Total number of application errors",
    ["error_type"],
)

APP_INFO = Gauge(
    "app_info",
    "Application metadata",
    ["version", "environment"],
)

# Set static app info
APP_INFO.labels(
    version=os.getenv("APP_VERSION", "1.0.0"),
    environment=os.getenv("APP_ENV", "production"),
).set(1)


# ── Middleware ──────────────────────────────────────────────────────────────
@app.before_request
def before_request():
    request.start_time = time.time()
    ACTIVE_REQUESTS.inc()


@app.after_request
def after_request(response):
    latency = time.time() - request.start_time
    ACTIVE_REQUESTS.dec()
    REQUEST_COUNT.labels(
        method=request.method,
        endpoint=request.path,
        status_code=response.status_code,
    ).inc()
    REQUEST_LATENCY.labels(
        method=request.method,
        endpoint=request.path,
    ).observe(latency)
    return response


# ── Routes ──────────────────────────────────────────────────────────────────
@app.route("/")
def index():
    return jsonify({
        "message": "Hello from the Python K8s App!",
        "version": os.getenv("APP_VERSION", "1.0.0"),
        "pod": os.getenv("POD_NAME", "unknown"),
        "namespace": os.getenv("POD_NAMESPACE", "unknown"),
    })


@app.route("/health")
def health():
    """Liveness probe endpoint."""
    return jsonify({"status": "healthy"}), 200


@app.route("/ready")
def ready():
    """Readiness probe endpoint."""
    return jsonify({"status": "ready"}), 200


@app.route("/api/items")
def list_items():
    """Simulates a lightweight DB query."""
    time.sleep(random.uniform(0.01, 0.1))
    items = [{"id": i, "name": f"item-{i}"} for i in range(1, 11)]
    return jsonify({"items": items, "count": len(items)})


@app.route("/api/compute")
def compute():
    """CPU-intensive endpoint — used to trigger HPA scaling."""
    iterations = int(request.args.get("n", 100_000))
    result = sum(i * i for i in range(iterations))
    return jsonify({"result": result, "iterations": iterations})


@app.route("/api/error")
def trigger_error():
    """Endpoint that intentionally errors — for dashboard demos."""
    ERROR_COUNT.labels(error_type="demo_error").inc()
    return jsonify({"error": "Intentional demo error"}), 500


@app.route("/metrics")
def metrics():
    """Prometheus scrape endpoint."""
    return generate_latest(), 200, {"Content-Type": CONTENT_TYPE_LATEST}


if __name__ == "__main__":
    port = int(os.getenv("PORT", 8080))
    debug = os.getenv("DEBUG", "false").lower() == "true"
    app.run(host="0.0.0.0", port=port, debug=debug)