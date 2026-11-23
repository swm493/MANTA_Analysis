"""Run `python manta_plot.py --input Data --output manta_charts` with Python 3.10+."""

import argparse
import csv
import math
from dataclasses import dataclass
from html import escape
from pathlib import Path
from statistics import median, quantiles


WINDOW = 5
TRIM = 5
DARK_LUX = 1
NS_PER_SECOND = 1_000_000_000
COLORS = ("#b64720", "#166799", "#1a7964", "#7546a0", "#8b6915", "#375bb5")
SHORT_LABELS = {
    "Walking, loose trouser pocket": "Loose trouser pocket",
    "Walking, upper garment pocket": "Upper garment pocket",
    "Seated, coat pocket, screen inward": "Seated, coat pocket",
    "Seated, left coat pocket, screen inward, noise": "Seated, coat pocket, noise",
}
SENSORS = {
    "android.sensor.linear_acceleration": "accel",
    "android.sensor.gyroscope": "gyro",
    "android.sensor.light": "light",
    "android.sensor.step_detector": "steps",
    "manta.audio.rms_dbfs": "audio",
}
INK = "#17283b"
MUTED = "#516174"
GRID = "#e1e8ef"


@dataclass
class Session:
    label: str
    color: str
    times: list[float]
    values: dict[str, list[float | None]]


def by_window(points, count):
    windows = [[] for _ in range(count)]
    for time, value in points:
        index = math.floor((time - TRIM) / WINDOW)
        if 0 <= index < count:
            windows[index].append(value)
    return windows


def dark_percent(points, count):
    # Hold the latest observed light value between events. Omit windows with
    # any time before the first observation instead of assuming it was dark.
    light = sorted(points)
    percentages = []
    cursor = 0
    active = None
    for index in range(count):
        start = TRIM + index * WINDOW
        end = start + WINDOW
        while cursor < len(light) and light[cursor][0] <= start:
            active = light[cursor][1]
            cursor += 1
        known_from_start = active is not None
        last_time, dark = start, 0.0
        while cursor < len(light) and light[cursor][0] < end:
            time, new_value = light[cursor]
            if active is not None and active <= DARK_LUX:
                dark += time - last_time
            last_time, active = time, new_value
            cursor += 1
        if active is not None and active <= DARK_LUX:
            dark += end - last_time
        percentages.append(dark / WINDOW * 100 if known_from_start else None)
    return percentages


def read_session(path, color):
    points = {key: [] for key in SENSORS.values()}
    sensor_id = {}
    label = end = None
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            label = label or row["name"]
            event = row["event"]
            key = SENSORS.get(row["sensor_type_name"])
            if event == "session_end":
                end = int(row["elapsed_ns"]) / NS_PER_SECOND
            if key is None or event not in {"registered", "sample"}:
                continue
            primary_id = sensor_id.setdefault(key, row["sensor_id"])
            if event != "sample" or row["sensor_id"] != primary_id:
                continue
            values = list(map(float, row["values"].split()))
            value = math.hypot(*values[:3]) if key in {"accel", "gyro"} else values[0]
            if math.isfinite(value):
                points[key].append((int(row["elapsed_ns"]) / NS_PER_SECOND, value))

    if end is None:
        raise ValueError(f"Missing session_end in {path.name}")
    count = math.floor((end - 2 * TRIM) / WINDOW)
    if count < 1:
        raise ValueError(f"No complete {WINDOW}-second window in {path.name}")
    times = [TRIM + (index + 0.5) * WINDOW for index in range(count)]
    features = {}
    for key in ("accel", "gyro", "audio"):
        windows = by_window(points[key], count)
        features[key] = [median(window) if window else None for window in windows]
    features["light"] = dark_percent(points["light"], count)
    steps = by_window(points["steps"], count)
    features["steps"] = [len(window) if "steps" in sensor_id else None for window in steps]
    return Session(label or path.stem, color, times, features)


def text(x, y, value, size=18, fill=INK, weight=400, anchor="start"):
    return (
        f'<text x="{x}" y="{y}" fill="{fill}" font-size="{size}" '
        f'font-weight="{weight}" text-anchor="{anchor}">{escape(str(value))}</text>'
    )


def line(x1, y1, x2, y2, color=GRID, width=1):
    return (
        f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" '
        f'stroke="{color}" stroke-width="{width}" stroke-linecap="round"/>'
    )


def rect(x, y, w, h, fill, radius=0, stroke="none"):
    return (
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" '
        f'rx="{radius}" fill="{fill}" stroke="{stroke}"/>'
    )


def dot(x, y, radius, fill, opacity=1, outline="none"):
    return (
        f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{radius}" '
        f'fill="{fill}" fill-opacity="{opacity}" stroke="{outline}" stroke-width="2"/>'
    )


def svg(width, height, title, body):
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img">',
        f'<title>{escape(title)}</title>',
        '<g font-family="Malgun Gothic, Noto Sans CJK KR, Apple SD Gothic Neo, sans-serif">',
        rect(0, 0, width, height, "#f4f7fa"), *body, "</g>", "</svg>", "",
    ])


def ticks(sessions, key, step):
    if key == "light":
        return list(range(0, 101, 25))
    present = [v for session in sessions for v in session.values[key] if v is not None]
    if not present:
        return [0, step]
    low = math.floor(min(present) / step)
    high = max(low + 1, math.ceil(max(present) / step))
    stride = max(1, math.ceil((high - low) / 7))
    high = low + math.ceil((high - low) / stride) * stride
    return [index * step for index in range(low, high + 1, stride)]


def scale(value, ticks, start, end):
    return start + (value - ticks[0]) / (ticks[-1] - ticks[0]) * (end - start)


def plot_distributions(sessions):
    count = len(sessions)
    min_windows, max_windows = min(len(s.times) for s in sessions), max(len(s.times) for s in sessions)
    count_text = str(min_windows) if min_windows == max_windows else f"{min_windows}–{max_windows}"
    title = "Sensor readings by phone placement"
    body = [text(38, 60, title, 38, weight=700), text(40, 96,
        f"{count} sessions · {count_text} windows per session · Each dot is one 5-second window", 20, MUTED)]
    row_height = 45
    card_height = 132 + count * row_height
    size = 698
    panels = (
        ("accel", "Linear acceleration magnitude", "m/s²", 2),
        ("gyro", "Angular speed", "rad/s", 0.5),
        ("audio", "Microphone level", "dBFS", 10),
        ("light", "Time at 1 lx or below", "%", 25),
    )
    for index, (key, heading, unit, tick_step) in enumerate(panels):
        x = 38 + (index % 2) * (size + 22)
        y = 124 + (index // 2) * (card_height + 20)
        body += [rect(x, y, size, card_height, "#ffffff", 14, GRID),
                 text(x + 23, y + 37, heading, 24, weight=700),
                 text(x + size - 23, y + 37, unit, 18, MUTED, anchor="end")]
        left, right = x + 226, x + size - 35
        top, bottom = y + 57, y + card_height - 53
        marks = ticks(sessions, key, tick_step)
        for mark in marks:
            xpos = scale(mark, marks, left, right)
            body += [line(xpos, top, xpos, bottom), text(xpos, bottom + 28, f"{mark:g}", 17, MUTED, anchor="middle")]
        for group, session in enumerate(sessions):
            ypos = top + 21 + group * row_height
            label = SHORT_LABELS.get(session.label, session.label)
            body.append(text(x + 23, ypos + 6, label, 17, session.color, 700))
            values = [v for v in session.values[key] if v is not None]
            if not values:
                body.append(text(left + 12, ypos + 6, "No data", 16, MUTED))
                continue
            for point, value in enumerate(values):
                jitter = ((point * 17) % 23 - 11) * 1.15
                body.append(dot(scale(value, marks, left, right), ypos + jitter, 3.5, session.color, .32))
            lo, mid, hi = quantiles(values, n=4, method="inclusive") if len(values) > 1 else values * 3
            body += [line(scale(lo, marks, left, right), ypos, scale(hi, marks, left, right), ypos, session.color, 6),
                     dot(scale(mid, marks, left, right), ypos, 5, "#ffffff", outline=session.color)]
    footer = 124 + 2 * card_height + 20
    body += [text(40, footer + 32, "The thick line marks the middle 50%. The white dot marks the median. Acceleration, gyroscope, and audio use window medians.", 18, MUTED),
             text(40, footer + 59, "The last light reading is held until the next one. dBFS measures the recorded signal relative to digital full scale.", 18, MUTED)]
    return svg(1494, footer + 80, title, body)


def plot_timelines(sessions):
    title = "Sensor readings over time"
    body = [text(38, 60, title, 38, weight=700),
            text(40, 96, "Each point shows the median reading or step event count for a 5-second window.", 20, MUTED)]
    for index, session in enumerate(sessions):
        x = 43 + (index % 4) * 353
        y = 134 + (index // 4) * 30
        body += [line(x, y - 5, x + 25, y - 5, session.color, 4),
                 text(x + 35, y, SHORT_LABELS.get(session.label, session.label), 18, session.color, 700)]
    panel_top = 157 + (len(sessions) - 1) // 4 * 30
    size, height = 698, 272
    end = max(s.times[-1] + WINDOW / 2 for s in sessions)
    interval = max(10, math.ceil(end / 60) * 10)
    time_axis = [0, math.ceil(end / interval) * interval]
    panels = (
        ("accel", "Linear acceleration magnitude", "m/s²", 2),
        ("gyro", "Angular speed", "rad/s", 0.5),
        ("audio", "Microphone level", "dBFS", 10),
        ("steps", "Step event count", "events / 5 s", 3),
    )
    for index, (key, heading, unit, tick_step) in enumerate(panels):
        x = 38 + (index % 2) * (size + 22)
        y = panel_top + (index // 2) * (height + 20)
        body += [rect(x, y, size, height, "#ffffff", 14, GRID),
                 text(x + 23, y + 37, heading, 24, weight=700),
                 text(x + size - 23, y + 37, unit, 18, MUTED, anchor="end")]
        left, right = x + 61, x + size - 29
        top, bottom = y + 64, y + height - 48
        marks = ticks(sessions, key, tick_step)
        for mark in marks:
            ypos = scale(mark, marks, bottom, top)
            body += [line(left, ypos, right, ypos), text(left - 11, ypos + 6, f"{mark:g}", 16, MUTED, anchor="end")]
        for sec in range(0, time_axis[-1] + 1, interval):
            xpos = scale(sec, time_axis, left, right)
            body += [line(xpos, top, xpos, bottom), text(xpos, bottom + 26, str(sec), 16, MUTED, anchor="middle")]
        for session in sessions:
            previous = None
            for time, value in zip(session.times, session.values[key]):
                if value is None:
                    previous = None
                    continue
                xpos = scale(time, time_axis, left, right)
                ypos = scale(value, marks, bottom, top)
                if previous is not None:
                    body.append(line(*previous, xpos, ypos, session.color, 2.1))
                body.append(dot(xpos, ypos, 2.3, session.color))
                previous = (xpos, ypos)
    footer = panel_top + 2 * height + 20
    body.append(text(40, footer + 32, "The horizontal axis shows seconds elapsed since the start of each session.", 18, MUTED))
    return svg(1494, footer + 55, title, body)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("Data"), help="MANTA CSV directory")
    parser.add_argument("--output", type=Path, default=Path("manta_charts"), help="Output directory")
    args = parser.parse_args()
    files = sorted(args.input.glob("manta_*.csv"))
    if not files:
        parser.error(f"No MANTA CSV files found in {args.input}")
    sessions = [read_session(file, COLORS[index % len(COLORS)]) for index, file in enumerate(files)]
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "manta_distributions.svg").write_text(plot_distributions(sessions), encoding="utf-8")
    (args.output / "manta_timelines.svg").write_text(plot_timelines(sessions), encoding="utf-8")
    for session in sessions:
        print(f"{session.label}: {len(session.times)} windows")


if __name__ == "__main__":
    main()
