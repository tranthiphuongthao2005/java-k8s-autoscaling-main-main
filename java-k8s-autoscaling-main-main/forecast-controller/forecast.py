import json
import math
import os
import time


def forecast_rate(history, horizon_seconds):
    current, prediction = project(history, horizon_seconds)
    if os.getenv("LAB_FORECAST_TRACE") == "1" and all(
            math.isfinite(v) and v >= 0 for _, v in history[-int(os.getenv("FORECAST_SAMPLES", "6")):]):
        # The horizon starts at the last Prometheus evaluation, not log delivery.
        print("LAB_FORECAST " + json.dumps(dict(origin_ms=round(history[-1][0]*1000),
              issued_ms=time.time_ns()//1_000_000, horizon_s=horizon_seconds,
              predicted=prediction)), flush=True)
    return current, prediction


def project(history, horizon_seconds):
    points = history[-int(os.getenv("FORECAST_SAMPLES", "6")):]
    if not points:
        raise ValueError("Cannot forecast request rate from an empty series")
    current_rate = max(0.0, points[-1][1])
    if len(points) < 2:
        return current_rate, current_rate

    origin = points[0][0]
    xs = [timestamp - origin for timestamp, _ in points]
    ys = [max(0.0, rate) for _, rate in points]
    mean_x = sum(xs) / len(xs)
    mean_y = sum(ys) / len(ys)
    variance = sum((x - mean_x) ** 2 for x in xs)
    slope = (
        sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys)) / variance
        if variance
        else 0.0
    )
    prediction = max(0.0, current_rate + slope * horizon_seconds)
    return current_rate, prediction
