"""Run `python manta_process.py` to write Processed/ from the recordings in Data/. Data/ is only read."""

import csv
import io
import math
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).parent
SOURCE, OUTPUT = ROOT / "Data", ROOT / "Processed"
ECHO = "manta.ultrasound.echo"
KEEP = {"", ECHO, "manta.audio.rms_dbfs", "manta.audio.band_energy", *("android.sensor." + name for name in
                    ("linear_acceleration", "gyroscope", "gravity", "light", "proximity"))}
BANDS = 10
MIN_RISE_DB = 3
# Echo level change (dB) from each notification volume to the collector's volume-matched level (-16.5 dBFS).
# Medians from Test/volume_compare and Test/volume_corrected2: -19.4, -12.4 and -9.6 dBFS before matching.
# shortcut: one placement of phone A, measure other placements before trusting differences of a few dB.
GAIN_DB = {"P1": {0.33: 2.9, 0.73: -4.1, 1.0: -6.9}}


def power(db):
    return 10 ** (db / 10)


def decibels(value):
    return 10 * math.log10(value)


def correct_echo(values, gain_db):
    """Scale only the part of each band above the background, which the speaker volume does not change."""
    after, before = values[1:1 + BANDS], values[1 + BANDS:1 + 2 * BANDS]
    scaled = [decibels(power(b) + (power(a) - power(b)) * power(gain_db)) if a > b else a
              for a, b in zip(after, before)]
    rise = decibels(sum(map(power, scaled)) / sum(map(power, before)))
    return [rise, *scaled, *before, *values[1 + 2 * BANDS:]]


def process(path):
    gains = GAIN_DB.get(path.parent.name.split("_")[0])
    with path.open(encoding="utf-8-sig", newline="") as source:
        header = source.readline()
        fields = next(csv.reader([header]))
        kind, event, values = (fields.index(name) for name in ("sensor_type_name", "event", "values"))
        rows = []
        for line in source:
            row = next(csv.reader([line]))
            if row[kind] in KEEP:
                rows.append((line, row))
    echoes = [float(row[values].split()[0]) for _, row in rows if row[kind] == ECHO and row[event] == "sample"]
    # A recording in which most sweeps were not heard has no usable echo, even where noise rises by chance.
    silent = sum(rise < MIN_RISE_DB for rise in echoes) > len(echoes) / 2
    kept = 0
    target = OUTPUT / path.relative_to(SOURCE)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="") as output:
        output.write(header)
        for line, row in rows:
            if row[kind] == ECHO and row[event] == "sample":
                echo = list(map(float, row[values].split()))
                if silent or echo[0] < MIN_RISE_DB:
                    continue
                kept += 1
                # A value after the volume means the collector already matched the level.
                if gains and len(echo) == 2 + 2 * BANDS:
                    row[values] = " ".join(f"{value:.6g}" for value in correct_echo(echo, gains[round(echo[-1], 2)]))
                    buffer = io.StringIO()
                    csv.writer(buffer, lineterminator="\n").writerow(row)
                    line = buffer.getvalue()
            output.write(line)
    note = "matched" if gains else "not matched (no volume test for this phone)"
    return f"{path.parent.name}/{path.name}: echo {kept}/{len(echoes)}, level {note}"


def self_check():
    quiet = [-60.0] * BANDS
    echo = [decibels(10 ** 3), *[-30.0] * BANDS, *quiet, 0.73]
    louder = correct_echo(echo, 10)
    assert abs(louder[0] - 40) < 0.01 and louder[1 + BANDS:] == echo[1 + BANDS:]
    assert all(abs(a - b) < 1e-9 for a, b in zip(correct_echo(echo, 0), echo))


def main():
    self_check()
    files = sorted(SOURCE.rglob("*.csv"))
    with ProcessPoolExecutor(6) as pool:
        for summary in pool.map(process, files):
            print(summary)


if __name__ == "__main__":
    main()
