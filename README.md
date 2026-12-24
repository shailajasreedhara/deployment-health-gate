# Deployment health gate

A small CI/CD decision tool for validating a candidate deployment before promoting it. The gate evaluates consecutive observation windows: request volume, error rate, p95 latency and readiness. It supports JSON fixtures and exports of ALB metrics from CloudWatch.

## Run

Python 3.11+, no additional packages.

```bash
python gate.py healthy.json
python gate.py regression.json
python gate.py cloudwatch-export.json --cloudwatch-export \
  --as-of 2026-06-01T15:03:30Z --policy policy.json
python -m unittest discover -v
```

The first and third examples promote; the second recommends rollback. Status/exit code: PROMOTE 0, HOLD 2, ROLLBACK 3, ERROR 4. Each valid decision includes the evaluated windows and threshold failures in JSON. The sample export is synthetic; `--as-of` lets its historical timestamps be tested.

```mermaid
flowchart LR
  A[Candidate] --> B[Metric windows]
  B --> C{Health policy}
  C --> D[Promote]
  C --> E[Hold]
  C --> F[Rollback recommendation]
```

## Using a CloudWatch export

In a test environment, configure `cloudwatch-queries.json` with the candidate's ALB and target-group dimensions. Supply the most recent complete metric window range, not a partially filled minute.

```bash
aws cloudwatch get-metric-data \
  --metric-data-queries file://cloudwatch-queries.json \
  --start-time "$START_UTC" --end-time "$END_UTC" \
  --region "$AWS_REGION" --output json > metrics.json
python gate.py metrics.json --cloudwatch-export --policy policy.json
```

The adapter expects four query IDs: `requests`, `errors`, `latency` (seconds, converted to milliseconds) and `healthy_hosts`. It rejects sparse, non-aligned, incomplete, paginated or stale observations. CloudWatch may omit zero-error samples: this implementation fails closed rather than treating missing data as zero. Define an explicit metric math or ingestion policy if your application needs zero-fill. The gate uses target 5xx errors, not all ALB-generated failures. Review metric dimensions and thresholds for your application.

## Decisions and limitations

The default sample policy requires three consecutive healthy windows with at least 100 requests each, p95 no more than 350 ms and error rate no more than 1%. Low traffic resets the streak. A threshold or readiness failure immediately recommends rollback. For production, tune thresholds against SLOs and baseline performance; retain the previous version while waiting for sufficient traffic.

This utility does not change traffic, invoke Spinnaker, or perform rollback. The pipeline must treat every nonzero result safely, make actions idempotent and enforce a wall-clock timeout. No live AWS verification was performed; the export parser and decision logic are tested locally.
