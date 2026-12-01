from flask import Flask
from prometheus_client.parser import text_string_to_metric_families

from app.app import app
from app.metrics import add_metrics


def samples(client):
    response = client.get("/metrics")
    assert response.status_code == 200
    assert response.content_type.startswith("text/plain")
    return [
        sample
        for family in text_string_to_metric_families(response.get_data(as_text=True))
        for sample in family.samples
    ]


def value(snapshot, name, labels):
    return sum(
        sample.value
        for sample in snapshot
        if sample.name == name
        and all(sample.labels.get(key) == val for key, val in labels.items())
    )


def test_real_requests_increase_counter_and_histogram():
    client = app.test_client()
    labels = {"method": "GET", "route": "/healthz"}
    before = samples(client)
    for _ in range(20):
        assert client.get("/healthz").status_code == 200
    after = samples(client)

    for name in ("http_requests_total", "http_request_duration_seconds_count"):
        assert value(after, name, labels) - value(before, name, labels) == 20
    assert value(after, "http_request_duration_seconds_sum", labels) > value(
        before, "http_request_duration_seconds_sum", labels
    )


def test_unknown_paths_share_one_unmatched_label():
    client = app.test_client()
    before = samples(client)
    for index in range(20):
        assert client.get(f"/missing-metrics-test/{index}").status_code == 404
    after = samples(client)
    labels = {"method": "GET", "route": "unmatched", "code": "404"}
    assert value(after, "http_requests_total", labels) - value(
        before, "http_requests_total", labels
    ) == 20
    assert not any(
        sample.labels.get("route", "").startswith("/missing-metrics-test/")
        for sample in after
    )


def test_dynamic_routes_use_the_template():
    demo = Flask("metrics-route-template-test")
    add_metrics(demo)
    demo.add_url_rule("/metrics-test-items/<item_id>", view_func=lambda item_id: item_id)
    client = demo.test_client()
    for index in range(10):
        assert client.get(f"/metrics-test-items/{index}").status_code == 200
    snapshot = samples(client)
    assert value(
        snapshot,
        "http_requests_total",
        {"method": "GET", "route": "/metrics-test-items/<item_id>", "code": "200"},
    ) == 10
    assert not any(
        sample.labels.get("route", "").startswith("/metrics-test-items/")
        and sample.labels["route"] != "/metrics-test-items/<item_id>"
        for sample in snapshot
    )
