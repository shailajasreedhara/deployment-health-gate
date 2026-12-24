"""Evaluate candidate deployment health from synthetic metric windows."""
import argparse
from dataclasses import dataclass
import json
import math
from pathlib import Path
import sys
from datetime import datetime, timezone
from cloudwatch import metric_windows

@dataclass(frozen=True)
class Policy:
    max_error_rate: float = 0.01
    max_p95_ms: float = 350
    min_requests: int = 100
    consecutive_healthy: int = 3
    max_windows: int = 6

    def validate(self):
        if not (type(self.min_requests) is int and type(self.consecutive_healthy) is int and type(self.max_windows) is int
                and type(self.max_error_rate) in (int, float) and type(self.max_p95_ms) in (int, float)
                and 0 <= self.max_error_rate <= 1 and math.isfinite(self.max_p95_ms) and self.max_p95_ms > 0
                and self.min_requests > 0 and 1 <= self.consecutive_healthy <= self.max_windows):
            raise ValueError("invalid health policy")

def parse_window(window):
    if type(window) is not dict or set(window) != {"requests", "errors", "p95_ms", "ready"}:
        raise ValueError("unexpected metric fields")
    req, err, p95, ready = (window[k] for k in ("requests", "errors", "p95_ms", "ready"))
    if (type(req) is not int or type(err) is not int or not 0 <= err <= req
            or type(p95) not in (int, float) or not math.isfinite(p95) or p95 < 0
            or type(ready) is not bool):
        raise ValueError("invalid metric values")
    return req, err, p95, ready

def evaluate(windows, policy=Policy()):
    policy.validate()
    if type(windows) is not list:
        raise ValueError("windows must be a list")
    streak, audit = 0, []
    for index, raw in enumerate(windows[:policy.max_windows], 1):
        try:
            req, err, p95, ready = parse_window(raw)
        except ValueError:
            audit.append({"window": index, "status": "invalid_telemetry"})
            return {"decision": "ROLLBACK", "reason": "invalid telemetry", "audit": audit}
        rate = err / req if req else None
        status = "healthy"
        if not ready:
            status = "not_ready"
        elif rate is not None and rate > policy.max_error_rate:
            status = "error_rate"
        elif p95 > policy.max_p95_ms:
            status = "latency"
        elif req < policy.min_requests:
            status = "insufficient_traffic"
        audit.append({"window": index, "status": status, "error_rate": rate, "p95_ms": p95, "requests": req})
        if status in ("not_ready", "error_rate", "latency"):
            return {"decision": "ROLLBACK", "reason": status, "audit": audit}
        streak = streak + 1 if status == "healthy" else 0
        if streak >= policy.consecutive_healthy:
            return {"decision": "PROMOTE", "reason": "consecutive healthy windows", "audit": audit}
    if len(audit) >= policy.max_windows:
        return {"decision": "ROLLBACK", "reason": "health confirmation timeout", "audit": audit}
    return {"decision": "HOLD", "reason": "awaiting sufficient healthy telemetry", "audit": audit}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("metrics", type=Path)
    parser.add_argument("--cloudwatch-export", action="store_true", help="read GetMetricData response")
    parser.add_argument("--as-of", help="ISO timestamp (defaults to current UTC)")
    parser.add_argument("--period", type=int, default=60, help="CloudWatch metric period in seconds")
    parser.add_argument("--max-age", type=int, default=180, help="maximum data age in seconds")
    parser.add_argument("--min-healthy-hosts", type=int, default=1)
    parser.add_argument("--policy", type=Path, help="JSON policy file for CloudWatch mode")
    args = parser.parse_args()
    try:
        config = json.loads(args.metrics.read_text())
        if args.cloudwatch_export:
            settings = json.loads(args.policy.read_text()) if args.policy else {}
            windows = metric_windows(config,
                                     as_of=args.as_of or datetime.now(timezone.utc).isoformat(),
                                     period_seconds=args.period, max_age_seconds=args.max_age,
                                     min_healthy_hosts=args.min_healthy_hosts)
            result = evaluate(windows, Policy(**settings))
        else:
            if args.policy or args.as_of:
                raise ValueError("--policy and --as-of require --cloudwatch-export")
            if type(config) is not dict or set(config) - {"windows", "policy"} or "windows" not in config:
                raise ValueError("expected windows and optional policy")
            result = evaluate(config["windows"], Policy(**config.get("policy", {})))
        print(json.dumps(result, indent=2))
        return {"PROMOTE": 0, "HOLD": 2, "ROLLBACK": 3}[result["decision"]]
    except (OSError, ValueError, TypeError) as exc:
        print(json.dumps({"decision": "ERROR", "reason": str(exc)}), file=sys.stderr)
        return 4

if __name__ == "__main__":
    sys.exit(main())
