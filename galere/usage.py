"""Token evidence for one model report, adapter attempt or supervised run."""


def valid(value):
    return type(value) is int and value >= 0


def report(*, total=None, input=None, output=None, cached=None, ambiguous_zero=False):
    """For additive providers only. Never pair components from different reports."""
    result = {k: v for k, v in dict(input=input, output=output, cached=cached).items() if valid(v)}
    if total is None and valid(input) and valid(output):
        total = input + output
    if valid(total):
        result.update(tokens=total, token_status="unknown" if ambiguous_zero and total == 0 else "complete")
    else:
        result["token_status"] = "partial" if result else "missing"
    return result


def merge(metrics, report):
    """Combine disjoint observations. A later complete report cannot fill an earlier gap."""
    status = report.get("token_status", "missing")
    previous = metrics.get("token_status", "unknown" if "tokens" in metrics else status)
    if previous != status:
        status = "partial"
    for key, value in report.items():
        if key == "token_status":
            continue
        if type(value) is int:
            metrics[key] = metrics.get(key, 0) + value
        else:
            metrics[key] = value
    metrics["token_status"] = status
