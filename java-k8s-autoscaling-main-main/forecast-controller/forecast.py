import os


def forecast_rate(history, horizon_seconds):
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
