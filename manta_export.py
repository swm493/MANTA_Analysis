"""Run `.venv/Scripts/python manta_export.py` to train the app's CNN on every recording in Processed/.

Writes the weights to the app (PlaceNetwork.java reads them) and a few windows with their expected answers for its
unit test. The app has no ultrasound, so the network is trained without it. It learns from all recordings, so its
accuracy has to come from manta_compare.py, not from here.
"""

import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

import manta_compare as compare

APP = Path(__file__).parent.parent / "MANTA" / "app" / "src"
WEIGHTS = APP / "main" / "res" / "raw" / "place_network.bin"
SAMPLES = APP / "test" / "resources" / "place_network_samples.bin"
LENGTH_S, INPUTS, SEED = 1, compare.VARIANTS["CNN, 초음파 없음, 화면 기울기"], 0


def use_cache(folder):
    compare.CACHE = Path(folder)


def layers(network):
    """Weights and biases as the app needs them: batch normalization and the constant ultrasound inputs folded in."""
    modules = list(network.motion)
    for conv, norm in zip(modules[0::4], modules[1::4]):
        scale = (norm.weight / (norm.running_var + norm.eps).sqrt()).detach().numpy()
        weight, bias = conv.weight.detach().numpy(), conv.bias.detach().numpy()
        yield weight * scale[:, None, None], (bias - norm.running_mean.numpy()) * scale + norm.bias.detach().numpy()
    first, last = network.head[0], network.head[3]
    weight = first.weight.detach().numpy()
    # Without ultrasound the band inputs are 0 and the "missing" input, the last one, is 1. Of the tilt, only the
    # screen's direction is used: the two inputs before it are 0.
    used = np.delete(weight[:, :-compare.BANDS - 1], [-3, -2], 1)
    yield used[:, :, None], first.bias.detach().numpy() + weight[:, -1]
    yield last.weight.detach().numpy()[:, :, None], last.bias.detach().numpy()


def main():
    import torch
    sys.stdout.reconfigure(encoding="utf-8")
    files = [path for path in sorted(compare.SOURCE.rglob("*.csv")) if int(path.name[:2]) in compare.TRUTH]
    with tempfile.TemporaryDirectory() as folder:
        use_cache(folder)
        recordings = []
        with ProcessPoolExecutor(4, initializer=use_cache, initargs=(folder,)) as pool:
            for index, (path, rules) in enumerate(zip(files, pool.map(compare.read, enumerate(files)))):
                situation = int(path.name[:2])
                skin, inside = compare.TRUTH[situation]
                recordings.append({"index": index, "situation": situation, "count": len(rules),
                                   "outcome": compare.HELD if skin else compare.OFF_IN if inside else compare.OFF_OUT})
        print(f"측정 {len(files)}개로 학습 시작", flush=True)
        network, prepare = compare.train_network(recordings, LENGTH_S, INPUTS, SEED)
        # The middle window of the first recording of each situation.
        firsts = {item["situation"]: item for item in reversed(recordings)}
        parts = [tuple(values[item["count"] // 2][None] for values in compare.load(item["index"], LENGTH_S))
                 for item in firsts.values()]
    inputs = prepare(parts)
    with torch.no_grad():
        chance = torch.sigmoid(network(*inputs)).numpy()
    WEIGHTS.parent.mkdir(parents=True, exist_ok=True)
    with WEIGHTS.open("wb") as target:
        target.write(np.array(LENGTH_S, ">i4").tobytes())
        for weight, bias in layers(network):
            target.write(np.array(weight.shape, ">i4").tobytes() + weight.astype(">f4").tobytes()
                         + bias.astype(">f4").tobytes())
    SAMPLES.parent.mkdir(parents=True, exist_ok=True)
    with SAMPLES.open("wb") as target:
        target.write(np.array(len(parts), ">i4").tobytes())
        for wave, light, tilt, (skin, inside) in zip(*(part.numpy() for part in inputs[:3]), chance):
            lux = np.nan if light[1] else np.expm1(light[0] * 5)
            target.write(np.array([*wave.ravel(), lux, tilt[2], skin, inside], ">f4").tobytes())
    for situation, (skin, inside) in zip(firsts, chance):
        print(f"{situation:02d}: 피부 {skin:.2f}, 안 {inside:.2f}, 정답 {compare.TRUTH[situation]}")
    print(f"{WEIGHTS} ({WEIGHTS.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
