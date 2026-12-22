"""Run `.venv/Scripts/python manta_reaction.py Test/*반응*.csv` to see how often movement shows a reaction to a vibration.

Reads the collector's reaction recordings and applies the rules of MotionChange.java in the app to each vibration:
the second before it against each second from 1.4 s to 5 s after its start. Keep the numbers below equal to the app's.
"""

import csv
import glob
import sys

import numpy as np

BLIND_S, WAIT_S, WINDOW_S, MIN_SAMPLES = 1.4, 5, 1, 25
TURNED, MOVED_RATIO, MOVED, LYING_STILL, TOUCHED, WALKING, STOPPED_RATIO = 30, 4, 1, 0.02, 0.2, 1.5, 0.25


def read(path):
    """Returns the vibration times, the acceleration samples as (time, x, y, z), and when the screen turned on."""
    vibrations, samples, lit, was_lit = [], [], [], True
    with open(path, encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            at = int(row["elapsed_ns"]) / 1e9
            if row["event"] == "vibrate":
                vibrations.append(at)
            elif row["event"] == "sample":
                if row["sensor_type_name"] == "android.sensor.accelerometer":
                    samples.append((at, *map(float, row["values"].split()[:3])))
                now_lit = row["interactive"] == "true"
                if now_lit and not was_lit:
                    lit.append(at)
                was_lit = now_lit
    return vibrations, np.array(sorted(samples)), lit


def motion(samples, stop):
    window = samples[(samples[:, 0] > stop - WINDOW_S) & (samples[:, 0] <= stop), 1:]
    if len(window) < MIN_SAMPLES:
        return None
    return window.mean(0), np.sqrt(window.var(0).sum())


def judge(samples, vibration):
    """Returns (what changed or None, seconds after the vibration), or None if the recording does not cover it."""
    before = motion(samples, vibration)
    if before is None or samples[-1, 0] < vibration + WAIT_S:
        return None
    down, moving = before
    for stop in samples[:, 0]:
        if not vibration + BLIND_S + WINDOW_S <= stop <= vibration + WAIT_S:
            continue
        now = motion(samples, stop)
        if now is None:
            continue
        cosine = down @ now[0] / np.linalg.norm(down) / np.linalg.norm(now[0])
        if np.degrees(np.arccos(np.clip(cosine, -1, 1))) > TURNED:
            return "turned", stop - vibration
        if now[1] > (TOUCHED if moving < LYING_STILL else max(MOVED_RATIO * moving, MOVED)):
            return "moved", stop - vibration
        if moving > WALKING and now[1] < STOPPED_RATIO * moving:
            return "stopped", stop - vibration
    return None, None


def check():
    rng = np.random.default_rng(0)
    times = np.arange(0, 10, 0.02)
    still = np.column_stack([times, rng.normal(0, 0.005, (len(times), 2)), rng.normal(9.8, 0.005, len(times))])
    assert judge(still, 4) == (None, None)
    turned = still.copy()
    turned[times > 6, 1:] = turned[times > 6, 1:][:, [2, 0, 1]]
    assert judge(turned, 4)[0] is not None
    assert judge(still, 7) is None  # The recording ends too soon.


def main():
    check()
    paths = sorted(path for pattern in sys.argv[1:] for path in glob.glob(pattern))
    if not paths:
        sys.exit(__doc__)
    for path in paths:
        vibrations, samples, lit = read(path)
        found = [(at, judge(samples, at)) for at in vibrations] if len(samples) else []
        found = [(at, result) for at, result in found if result]
        changed = [result for _, result in found if result[0]]
        screens = sum(any(at < on <= at + WAIT_S for on in lit) for at, _ in found)
        kinds = {kind: sum(result[0] == kind for result in changed) for kind in ("turned", "moved", "stopped")}
        delay = f"{np.median([seconds for _, seconds in changed]):.1f} s" if changed else "-"
        print(f"{path}\n  changed {len(changed)}/{len(found)} {kinds}, median {delay}, screen on {screens}/{len(found)}")


if __name__ == "__main__":
    main()
