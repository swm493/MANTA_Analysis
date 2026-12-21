"""Run `.venv/Scripts/python manta_compare.py` to compare the legacy thresholds with a 1D CNN on Processed/.

Needs numpy and torch (CPU). A notification is simulated every 5 s of each recording, as the app handles it:
sensing starts when it arrives, the method judges the latest window every second, and the alert goes out at the
first confident judgment or, if none, 30 s after the first judgment. Uncertain judgments are not wrong, they wait.
Scores are averaged per recording, then per situation, then per outcome.
"""

import csv
import math
import sys
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).parent
SOURCE = ROOT / "Processed"
OUTPUT = ROOT / "manta_charts"
# 지님 is skin contact (in the hand) only. Pockets and bags count as off the body and inside (2026-12-21).
OFF_OUT, HELD, OFF_IN, UNCERTAIN = 0, 1, 2, 3
OUTCOMES = ["떨어짐·밖", "지님", "떨어짐·안"]
# Situation number in the file name -> (touching the skin, inside a pocket, bag or coat)
TRUTH = {1: (0, 0), 2: (0, 0), 3: (0, 1), 4: (0, 1), 5: (1, 0), 6: (1, 0),
         7: (1, 0), 8: (1, 0), 9: (0, 1), 10: (0, 1), 11: (0, 1), 12: (0, 1), 13: (0, 0), 14: (0, 1)}
CACHE = OUTPUT / "cache"
WINDOWS_S, RATE_HZ, BANDS = (1, 2, 3, 4), 50, 10
LEGACY_S, WAIT_S, ARRIVAL_EVERY_S = 4, 30, 5
# Least confidence to alert. 0.5 alerts at the first judgment, since a decision is always at least 0.5 sure.
LIMITS = (0.5, 0.7, 0.8, 0.9, 0.95)
SEEDS = range(3)
# Fixed before the first run and not tuned on the results.
EPOCHS, BATCH, RATE, MISSING_ECHO = 25, 64, 2e-3, 0.5
# Added 2026-12-21: hiding the light in some windows keeps the network from relying on it alone.
MISSING_LIGHT = 0.5
VARIANTS = {"CNN": ("light", "echo"), "CNN, 초음파 없음": ("light",), "CNN, 움직임만": (),
            "CNN, 초음파 없음, 화면 기울기": ("light", "face"), "CNN, 초음파 없음, 기울기": ("light", "tilt")}
RUNS = [(length, "CNN") for length in WINDOWS_S] + [(4, "CNN, 초음파 없음"), (4, "CNN, 움직임만"),
    (1, "CNN, 초음파 없음"), (1, "CNN, 초음파 없음, 화면 기울기"), (1, "CNN, 초음파 없음, 기울기")]


def legacy(acceleration, rotation, lux):
    """The threshold rules the app used until 2026-12-21: a still phone is off the body and outside. A moving one is in the
    hand, or in a pocket or bag when it reads 5 lx or less."""
    if len(acceleration) < 100 or len(rotation) < 100:
        return UNCERTAIN
    moving, turning = (math.sqrt((values ** 2).sum(1).mean()) for values in (acceleration, rotation))
    if moving >= 1.5 and turning >= 3.5:
        return UNCERTAIN
    if moving < 1.5 and turning < 0.0015:
        return OFF_OUT
    if moving < 1.5 and turning < 0.005:
        return UNCERTAIN
    return HELD if lux > 5 else OFF_IN


def read(job):
    """Judge every second from 4 s after the start. Saves the CNN inputs of each window length to CACHE and
    returns the legacy answers. Window i of every length ends at the same time."""
    index, path = job
    times, data = defaultdict(list), defaultdict(list)
    with path.open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            if row["event"] == "sample":
                kind = row["sensor_type_name"].rsplit(".", 1)[-1]
                times[kind].append(int(row["elapsed_ns"]) / 1e9)
                data[kind].append([float(value) for value in row["values"].split()])
    def ordered(kind, first, width):
        order = np.argsort(times[kind], kind="stable")
        values = np.array([data[kind][i][first:first + width] for i in order]).reshape(len(order), width)
        return np.array(times[kind])[order], values
    motion = [ordered(kind, 0, 3) for kind in ("linear_acceleration", "gyroscope")]
    light_at, light = ordered("light", 0, 1)
    light = light[:, 0]
    echo_at, echo = ordered("echo", 1, BANDS)
    down_at, down = ordered("gravity", 0, 3)
    start = max(stamp[0] for stamp, _ in motion)
    end = min(stamp[-1] for stamp, _ in motion)
    stops = np.arange(start + LEGACY_S, end, 1.0)
    earlier = np.searchsorted(light_at, stops, "right") - 1
    lux = np.where(earlier >= 0, light[np.maximum(earlier, 0)] if len(light) else 0, math.nan)
    lights = np.stack([np.where(np.isnan(lux), 0, np.log1p(np.nan_to_num(lux)) / 5), np.isnan(lux)], 1)
    # Which way is up as seen from the phone: about (0, 0, 1) when it lies with the screen up.
    tilt = down[np.maximum(np.searchsorted(down_at, stops, "right") - 1, 0)] / 9.81
    rules = [legacy(*(values[(stamp >= stop - LEGACY_S) & (stamp < stop)] for stamp, values in motion), level)
             for stop, level in zip(stops, lux)]
    for length in WINDOWS_S:
        waves, echoes = [], []
        for stop in stops:
            grid = np.linspace(stop - length, stop, RATE_HZ * length, endpoint=False)
            waves.append([np.interp(grid, stamp, values[:, axis]) for stamp, values in motion for axis in range(3)])
            heard = echo[(echo_at >= stop - length) & (echo_at < stop)]
            # Phones differ in loudness, so keep only the shape of the sweep across bands.
            shape = heard.mean(0) if len(heard) else np.zeros(BANDS)
            echoes.append([*((shape - shape.mean()) / 10), float(not len(heard))])
        np.savez(CACHE / f"{index}_{length}.npz", wave=np.array(waves, np.float32),
                 light=lights.astype(np.float32), tilt=tilt.astype(np.float32), echo=np.array(echoes, np.float32))
    return np.array(rules)


def load(index, length, step=1):
    with np.load(CACHE / f"{index}_{length}.npz") as saved:
        return tuple(saved[name][::step] for name in ("wave", "light", "tilt", "echo"))


def train_network(train, length, inputs, seed):
    """Returns the trained network and the function that prepares its inputs. manta_export.py uses it too."""
    import torch
    from torch import nn
    torch.set_num_threads(1)
    torch.manual_seed(seed)

    class Network(nn.Module):
        def __init__(self):
            super().__init__()
            layers, width = [], 8
            for wider in (16, 32, 48):
                layers += [nn.Conv1d(width, wider, 7, padding=3), nn.BatchNorm1d(wider), nn.ReLU(), nn.MaxPool1d(3)]
                width = wider
            self.motion = nn.Sequential(*layers)
            self.head = nn.Sequential(nn.Linear(2 * width + 2 + 3 + BANDS + 1, 32), nn.ReLU(), nn.Dropout(0.3),
                                      nn.Linear(32, 2))

        def forward(self, wave, light, tilt, echo):
            # Motion spans 0.0005 to 20, so compress it. Lengths do not depend on how the phone is turned.
            wave = torch.cat([wave, wave[:, :3].norm(dim=1, keepdim=True), wave[:, 3:].norm(dim=1, keepdim=True)], 1)
            scale = torch.tensor([0.02] * 3 + [0.002] * 3 + [0.02, 0.002]).view(1, 8, 1)
            found = self.motion(torch.asinh(wave / scale) / 3)
            return self.head(torch.cat([found.mean(2), found.amax(2), light, tilt, echo], 1))

    def prepare(parts):
        wave, light, tilt, echo = (torch.from_numpy(np.concatenate([part[k] for part in parts])) for k in range(4))
        if "light" not in inputs:
            light = torch.zeros_like(light)
        if "tilt" not in inputs:
            tilt[:, :2 if "face" in inputs else 3] = 0
        if "echo" not in inputs:
            echo = torch.zeros_like(echo)
            echo[:, -1] = 1
        return wave, light, tilt, echo

    # Training windows overlap by about half, as before.
    wave, light, tilt, echo = prepare([load(item["index"], length, max(1, round(length / 2))) for item in train])
    truth, weight = [], []
    tree = defaultdict(lambda: defaultdict(list))
    for item in train:
        tree[item["outcome"]][item["situation"]].append(item["index"])
    for item in train:
        count = item["count"]
        situations = tree[item["outcome"]]
        # Outcomes weigh the same, then situations within an outcome, then recordings within a situation.
        weight += [1 / (len(tree) * len(situations) * len(situations[item["situation"]]) * count)] * count
        truth += [TRUTH[item["situation"]]] * count
    truth = torch.tensor(truth, dtype=torch.float32)
    weight = torch.tensor(weight) * len(weight)
    network = Network()
    optimizer = torch.optim.AdamW(network.parameters(), RATE, weight_decay=1e-2)
    steps = EPOCHS * math.ceil(len(wave) / BATCH)
    schedule = torch.optim.lr_scheduler.OneCycleLR(optimizer, RATE, steps)
    for _ in range(EPOCHS):
        for batch in torch.randperm(len(wave)).split(BATCH):
            # Turn each window at random: which way the phone faces must not give the answer away.
            turn = torch.linalg.qr(torch.randn(len(batch), 3, 3))[0]
            turned = torch.cat([turn @ wave[batch, :3], turn @ wave[batch, 3:]], 1)
            heard = echo[batch].clone()
            drop = torch.rand(len(batch)) < MISSING_ECHO
            heard[drop] = torch.tensor([0.0] * BANDS + [1.0])
            lit = light[batch].clone()
            if "light" in inputs:
                lit[torch.rand(len(batch)) < MISSING_LIGHT] = torch.tensor([0.0, 1.0])
            loss = nn.functional.binary_cross_entropy_with_logits(
                network(turned, lit, tilt[batch], heard), truth[batch], reduction="none").mean(1)
            optimizer.zero_grad()
            (loss * weight[batch]).mean().backward()
            optimizer.step()
            schedule.step()
    return network.eval(), prepare


def train_and_predict(job):
    """Train on some recordings. Returns P(touching the skin) and P(inside) for each window of the others, and the
    milliseconds one judgment takes on one CPU thread."""
    import torch
    train, test, length, inputs, seed = job
    network, prepare = train_network(train, length, inputs, seed)
    with torch.no_grad():
        found = {index: torch.sigmoid(network(*prepare([load(index, length)]))).numpy() for index in test}
        one = [part[:1] for part in prepare([load(test[0], length)])]
        for _ in range(20):
            network(*one)
        began = time.perf_counter()
        for _ in range(200):
            network(*one)
    return found, (time.perf_counter() - began) / 200 * 1000, sum(p.numel() for p in network.parameters())


def decide(chance):
    """Turn the two outputs into an outcome and the confidence in it."""
    skin, inside = chance[:, 0], chance[:, 1]
    outcome = np.where(skin >= 0.5, HELD, np.where(inside >= 0.5, OFF_IN, OFF_OUT))
    certain = np.where(skin >= 0.5, skin, np.minimum(1 - skin, np.maximum(inside, 1 - inside)))
    return outcome, certain


def splits(recordings):
    # P1 and P2 are in both parts, but never the same recording. Only these two people matter (2026-12-21).
    seen, fold = defaultdict(int), []
    for item in recordings:
        key = item["person"], item["situation"]
        fold.append((seen[key] + item["situation"]) % 4)
        seen[key] += 1
    yield "P1과 P2, 새 측정", [([i for i, f in enumerate(fold) if f != part],
                           [i for i, f in enumerate(fold) if f == part]) for part in range(4)]


def alerts(answer, certain, limit, first):
    """A notification every ARRIVAL_EVERY_S s. Judgments start `first` s after it, one per second. Returns the
    answer it was alerted with (UNCERTAIN if 30 s more were not enough) and the seconds until the alert."""
    found = []
    for arrival in range(0, len(answer) - first - WAIT_S, ARRIVAL_EVERY_S):
        for wait in range(first, first + WAIT_S + 1):
            if answer[arrival + wait] != UNCERTAIN and certain[arrival + wait] >= limit:
                found.append((answer[arrival + wait], wait))
                break
        else:
            found.append((UNCERTAIN, first + WAIT_S))
    return found


# 소리 놓침: should ring but judged in the hand. 손에서 소리: rings in the hand. 안밖: wrong loudness and screen.
NAMES = ["맞게 알림", "잘못 알림", "30초 넘김", "대기(초)", "소리 놓침", "손에서 소리", "떨어짐 안밖 틀림"]


def score(recordings, results):
    """Average per recording, then per situation, then per outcome, so long or repeated recordings do not dominate."""
    situations = defaultdict(list)
    for index, found in results.items():
        truth = recordings[index]["outcome"]
        rows = [[answer == truth, answer not in (truth, UNCERTAIN), answer == UNCERTAIN, wait,
                 truth != HELD and answer == HELD, truth == HELD and answer in (OFF_OUT, OFF_IN),
                 truth != HELD and answer in (OFF_OUT, OFF_IN) and answer != truth] for answer, wait in found]
        situations[truth, recordings[index]["situation"]].append(np.mean(rows, 0))
    each = {key: np.mean(rows, 0) for key, rows in situations.items()}
    outcome = {o: np.mean([row for key, row in each.items() if key[0] == o], 0) for o in sorted({k[0] for k in each})}
    return {**dict(zip(NAMES, np.mean(list(outcome.values()), 0))),
            **{OUTCOMES[o] + " 맞게": row[0] for o, row in outcome.items()},
            **{f"{key[1]:02d} 맞게": row[0] for key, row in sorted(each.items())}}


def self_check():
    still, held = np.full((200, 3), 0.0005), np.full((200, 3), 0.01)
    assert legacy(still, still, 300) == OFF_OUT and legacy(still[:50], still, 300) == UNCERTAIN
    assert legacy(held, held, 300) == HELD and legacy(held, held, 5) == OFF_IN
    assert legacy(held, still * 4, 5) == UNCERTAIN and legacy(held + 5, held + 5, 5) == UNCERTAIN
    assert list(decide(np.array([[0.1, 0.2], [0.9, 0.2], [0.2, 0.9]]))[0]) == [OFF_OUT, HELD, OFF_IN]
    answer, sure = np.array([UNCERTAIN] * 6 + [OFF_OUT] * 40), np.array([1.0] * 3 + [0.6] * 5 + [0.95] * 38)
    assert alerts(answer, sure, 0.5, 2)[:2] == [(OFF_OUT, 6), (OFF_OUT, 2)]
    assert alerts(answer, sure, 0.9, 2)[0] == (OFF_OUT, 8) and alerts(answer, sure * 0, 0.9, 2)[0] == (UNCERTAIN, 32)


def main():
    self_check()
    sys.stdout.reconfigure(encoding="utf-8")
    files = [path for path in sorted(SOURCE.rglob("*.csv")) if int(path.name[:2]) in TRUTH]
    CACHE.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(8) as pool:
        recordings = []
        for index, (path, rules) in enumerate(zip(files, pool.map(read, enumerate(files)))):
            situation = int(path.name[:2])
            skin, inside = TRUTH[situation]
            recordings.append({"person": path.parent.name.split("_")[0], "situation": situation, "rules": rules,
                               "outcome": HELD if skin else OFF_IN if inside else OFF_OUT})
        print(f"측정 {len(files)}개, 판단 {sum(len(item['rules']) for item in recordings)}번(1초마다)", flush=True)
        plans = dict(splits(recordings))
        for parts in plans.values():
            assert all(not set(train) & set(test) for train, test in parts)
        keys, jobs = [], []
        for split, parts in plans.items():
            for length, variant in RUNS:
                step = max(1, round(length / 2))
                for seed in SEEDS:
                    for train, test in parts:
                        keys.append((split, length, variant, seed))
                        jobs.append(([{"index": i, "outcome": recordings[i]["outcome"],
                                       "situation": recordings[i]["situation"],
                                       "count": len(recordings[i]["rules"][::step])} for i in train],
                                     test, length, VARIANTS[variant], seed))
        chances, speed = defaultdict(dict), defaultdict(list)
        began = time.time()
        for done, (key, (found, ms, size)) in enumerate(zip(keys, pool.map(train_and_predict, jobs)), 1):
            chances[key].update(found)
            speed[key[1], key[2]].append((ms, size))
            if done % 12 == 0:
                print(f"학습 {done}/{len(jobs)}, {(time.time() - began) / 60:.0f}분", flush=True)
    rows = []
    for split, parts in plans.items():
        tested = sorted(index for _, test in parts for index in test)
        sure = {index: np.ones(len(recordings[index]["rules"])) for index in tested}
        rows.append([split, "레거시", LEGACY_S, "", "", score(recordings, {
            index: alerts(recordings[index]["rules"], sure[index], 1, LEGACY_S) for index in tested})])
        for length, variant in RUNS:
            for seed in SEEDS:
                found = {index: decide(chances[split, length, variant, seed][index]) for index in tested}
                for limit in LIMITS:
                    rows.append([split, variant, length, seed, limit, score(recordings, {
                        index: alerts(answer, certain, limit, length) for index, (answer, certain) in found.items()})])
    columns = list(dict.fromkeys(name for *_, values in rows for name in values))
    with (OUTPUT / "compare_scores.csv").open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.writer(target)
        writer.writerow(["나누기", "방법", "구간(초)", "반복", "확신 기준", *columns])
        writer.writerows([*names, *(f"{values[c]:.4f}" if c in values else "" for c in columns)]
                         for *names, values in rows)
    with (OUTPUT / "compare_speed.csv").open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.writer(target)
        writer.writerow(["구간(초)", "방법", "판단 1번(ms, PC 1스레드 중앙값)", "변수 개수"])
        writer.writerows([length, variant, f"{np.median([m for m, _ in found]):.3f}", found[0][1]]
                         for (length, variant), found in speed.items())
    for (length, variant), found in speed.items():
        print(f"{variant} {length}초: 판단 1번 {np.median([m for m, _ in found]):.2f} ms, 변수 {found[0][1]}개")
    for split in plans:
        print(f"\n[{split}] %, 대기는 초. CNN은 반복 {len(SEEDS)}회 평균")
        print("방법 | 확신 기준 | " + " | ".join(NAMES))
        for method in dict.fromkeys((row[1], row[2], row[4]) for row in rows if row[0] == split):
            runs = [row[5] for row in rows if row[0] == split and (row[1], row[2], row[4]) == method]
            mean = {name: np.mean([run[name] for run in runs]) for name in NAMES}
            print(f"{method[0]} {method[1]}초 | {method[2]} | " + " | ".join(
                f"{mean[name]:.1f}" if name == "대기(초)" else f"{100 * mean[name]:.0f}" for name in NAMES))


if __name__ == "__main__":
    main()
