from crm_messaging.consumer import dlq_headers, previous_attempts
from crm_messaging.topology import QUEUES_BY_NAME

Q = "notification.task-overdue"


def test_no_death_header_means_first_attempt():
    assert previous_attempts(None, Q) == 0
    assert previous_attempts({}, Q) == 0


def test_counts_only_main_queue_rejections_and_delivery_limits():
    headers = {
        "x-death": [
            {"queue": Q, "reason": "rejected", "count": 2},
            {"queue": f"{Q}.retry", "reason": "expired", "count": 2},
            {"queue": Q, "reason": "delivery_limit", "count": 1},
            {"queue": "other", "reason": "rejected", "count": 5},
        ]
    }
    assert previous_attempts(headers, Q) == 3


def test_dlq_headers_drop_x_death_and_describe_failure():
    spec = QUEUES_BY_NAME[Q]
    headers = dlq_headers(
        {"x-death": [{}], "x-correlation-id": "c1"},
        spec=spec,
        routing_key="task.overdue",
        error_type="retries_exhausted",
        error=RuntimeError("x" * 2000),
        attempts=3,
    )
    assert "x-death" not in headers
    assert headers["x-correlation-id"] == "c1"
    assert headers["x-original-queue"] == Q
    assert headers["x-consumer"] == "notification-worker"
    assert headers["x-error-class"] == "RuntimeError"
    assert len(headers["x-error-message"]) == 1000
    assert headers["x-attempts"] == 3
