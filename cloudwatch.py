"""Convert an ALB CloudWatch GetMetricData export to ordered gate windows."""
from datetime import datetime, timezone, timedelta
import math

METRICS = {"requests", "errors", "latency", "healthy_hosts"}

def utc(value):
    if type(value) is not str:
        raise ValueError("timestamp must be an ISO 8601 string")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamp requires timezone")
    return parsed.astimezone(timezone.utc)

def metric_windows(response, *, as_of, period_seconds=60, max_age_seconds=180,
                   min_healthy_hosts=1):
    """Fail closed on incomplete, stale, sparse or mismatched metric windows.

    Query IDs: requests and errors use Sum; latency uses p95 in seconds;
    healthy_hosts uses Minimum. Caller controls the ALB dimensions.
    """
    if not (type(period_seconds) is int and period_seconds > 0
            and type(max_age_seconds) is int and max_age_seconds > 0
            and type(min_healthy_hosts) is int and min_healthy_hosts > 0):
        raise ValueError("invalid CloudWatch adapter settings")
    if type(response) is not dict or response.get("NextToken"):
        raise ValueError("missing or paginated CloudWatch data; collect all pages first")
    results = response.get("MetricDataResults")
    if type(results) is not list or len(results) != len(METRICS):
        raise ValueError("expected exactly four metric query results")
    by_metric = {}
    for result in results:
        if type(result) is not dict:
            raise ValueError("malformed metric result")
        metric = result.get("Id")
        if metric not in METRICS or metric in by_metric:
            raise ValueError("unexpected or duplicate metric ID")
        if result.get("StatusCode") != "Complete":
            raise ValueError(f"{metric}: metric result not complete")
        times, values = result.get("Timestamps"), result.get("Values")
        if type(times) is not list or type(values) is not list or len(times) != len(values) or not times:
            raise ValueError(f"{metric}: missing or unaligned samples")
        stamps = [utc(t) for t in times]
        if len(set(stamps)) != len(stamps):
            raise ValueError(f"{metric}: duplicate timestamps")
        if any(type(v) not in (int, float) or not math.isfinite(v) or v < 0 for v in values):
            raise ValueError(f"{metric}: invalid sample values")
        by_metric[metric] = dict(zip(stamps, values))
    stamps = sorted(by_metric["requests"])
    if any(set(series) != set(stamps) for series in by_metric.values()):
        raise ValueError("metric timestamps differ; refusing to combine unrelated windows")
    if any(b-a != timedelta(seconds=period_seconds) for a,b in zip(stamps, stamps[1:])):
        raise ValueError("missing observation windows")
    now = utc(as_of)
    if stamps[-1] + timedelta(seconds=period_seconds) > now:
        raise ValueError("latest observation window has not finished")
    if now - stamps[-1] > timedelta(seconds=max_age_seconds):
        raise ValueError("stale telemetry")
    windows = []
    for stamp in stamps:
        req, err = by_metric["requests"][stamp], by_metric["errors"][stamp]
        if req != int(req) or err != int(err):
            raise ValueError("request/error counts must be integers")
        windows.append({"requests": int(req), "errors": int(err),
                        "p95_ms": by_metric["latency"][stamp]*1000,
                        "ready": by_metric["healthy_hosts"][stamp] >= min_healthy_hosts})
    return windows
