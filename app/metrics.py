"""INF 345 Week 12 - Prometheus metrics and JSON logs for a Flask app.

Counters track real requests; histograms record durations in seconds.
Route templates keep label cardinality bounded. GET /metrics serves the registry.
"""
import json
import sys
import threading
import time

from flask import Response, g, request
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

REQUESTS = Counter(
    "http_requests_total",
    "Requests served, by method, route and status code.",
    ["method", "route", "code"],
)

# Buckets can be aggregated across Pods before calculating a percentile.
DURATION = Histogram(
    "http_request_duration_seconds",
    "Time to answer a request, in seconds.",
    ["method", "route"],
)

# Flask answers several requests at once (threads). print() writes the text and the newline
# separately, so two threads can mix their lines. One write per line, one thread at a time.
_LOG_LOCK = threading.Lock()


def add_metrics(app):
    @app.before_request
    def _start():
        g.m6_start = time.perf_counter()

    @app.after_request
    def _record(response):
        seconds = time.perf_counter() - g.get("m6_start", time.perf_counter())
        # Match /notes/<id>, not /notes/42. All unknown paths share one label.
        route = request.url_rule.rule if request.url_rule else "unmatched"
        REQUESTS.labels(request.method, route, str(response.status_code)).inc()
        DURATION.labels(request.method, route).observe(seconds)
        # One JSON object per line, on stdout: `kubectl logs ... | jq` and Loki can read it.
        line = json.dumps({"level": "info", "msg": "request", "method": request.method,
                           "route": route, "status": response.status_code,
                           "duration_s": round(seconds, 4)})
        with _LOG_LOCK:
            sys.stdout.write(line + "\n")
            sys.stdout.flush()
        return response

    @app.get("/metrics")
    def metrics():
        return Response(generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})
