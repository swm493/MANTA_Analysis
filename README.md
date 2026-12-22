# MANTA Analysis

[MANTA](https://github.com/swm493/MANTA) `collector`가 저장한 센서 CSV를 브라우저에서 열어 측정 세션끼리 비교하고, 차트를 PNG나 SVG로 내보낸다. 앱이 쓸 CNN도 여기서 비교하고 학습한다. 앱의 전체 흐름은 [Figma 흐름도](https://www.figma.com/design/3huNN2fctRpW9n1j2JFgmu/)에 있다.

## 요구 사항

- 뷰어: Node.js 20 이상
- SVG 차트: Python 3.10 이상
- CNN 비교와 학습: `numpy`, `torch`

## 사용법

모든 명령은 저장소 루트에서 실행한다.

뷰어를 연다. Windows에서는 `open_viewer.cmd`를 실행하면 브라우저가 열린다. 직접 실행하려면 아래 명령을 실행하고 출력된 주소를 연다.

```bash
node viewer/manta_viewer_server.cjs
```

```powershell
.\open_viewer.cmd
```

데이터셋과 지표를 고르고 **Distribution by dataset**에서 **Download PNG**를 누르면 그 차트를 PNG로 저장한다.

SVG 차트를 만든다.

```bash
python manta_plot.py --input Data --output manta_charts
```

### 레거시와 CNN 비교

예전 기준값 방식(레거시)과 2026-12-22까지 앱이 쓰던 CNN을, 그때 앱이 알림을 처리하는 방식대로 비교한다. P1과 P2의 측정을 함께 학습하고, 학습에 넣지 않은 측정으로 시험한다. 측정마다 5초 간격으로 알림이 왔다고 보고, 그때부터 센서를 모아 1초마다 최근 구간을 판단한다. 확신이 생기면 바로 알리고, 첫 판단 뒤 30초가 지나도 불확실하면 기본값으로 알린다. 불확실은 틀린 것이 아니라 기다리는 것으로 센다. CNN은 구간 길이 1~4초와 확신 기준 몇 가지를 함께 비교하고, 레거시는 4초 구간을 쓴다. CNN은 조도에만 기대지 않도록 학습 구간의 절반에서 조도를 가린다.

`Processed/`를 읽으므로 후처리를 먼저 실행한다. 이 스크립트만 외부 패키지(`numpy`, `torch`)가 필요하고 오래 걸린다.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install numpy torch
.venv\Scripts\python manta_compare.py
```

결과는 화면과 `manta_charts/compare_scores.csv`(방법, 구간 길이, 확신 기준별), `manta_charts/compare_speed.csv`(PC에서 판단 1번에 걸린 시간)에 나온다. 판단 시간은 PC 값이며 폰에서는 재지 않았다. `manta_charts/cache/`는 실행 중에 만드는 임시 파일이다.

`manta_export.py`는 앱에 넣을 CNN을 학습해 옆 폴더 `MANTA`에 가중치와 단위 테스트용 표본을 쓰던 스크립트다. 앱은 2026-12-22부터 CNN을 쓰지 않으므로 지금은 실행할 필요가 없다.

```powershell
.venv\Scripts\python manta_export.py
```

### 진동에 대한 반응

수집 앱의 "반응 측정" 기록에서 진동 전후의 움직임을 비교해, 앱이 반응으로 볼 비율을 구한다. 기준값은 `app`의 `MotionChange`와 같게 둔다. `numpy`가 필요하다.

```powershell
.venv\Scripts\python manta_reaction.py "Test/*반응*.csv"
```

이름이 `_무반응`인 기록 가운데 05번과 09번은 실제로는 반응한 것이다.

## 설정

| 항목 | 기본값 | 설명 |
|---|---|---|
| `MANTA_PORT` 환경 변수 | `8765` | 뷰어 서버 포트. 주소는 `http://127.0.0.1:<포트>` |
| `--input` | `Data` | `manta_plot.py`가 읽을 CSV 폴더. 하위 폴더도 읽는다. |
| `--output` | `manta_charts` | `manta_plot.py`가 SVG를 쓸 폴더 |

## 데이터

| 폴더 | 내용 |
|---|---|
| `Data/` | 분석에 쓰는 원본 측정. 뷰어와 차트가 기본으로 읽는다. |
| `Processed/` | `Data/`를 후처리한 파일. 폴더와 파일 이름은 원본과 같다. 다시 만들 수 있어 Git에 넣지 않는다. |
| `Legacy/` | 2026-12-18 이전 측정 13개. 새 분석에는 쓰지 않는다. |
| `Test/` | 수집 앱을 시험하며 만든 파일과 반응 측정. 분석에 쓰는 측정 데이터가 아니다. |

`Processed/`, `Legacy/`, `Test/`의 파일은 뷰어에서 직접 열거나 `--input`에 폴더를 지정해 본다.

### 후처리

`Data/`에 파일을 넣은 뒤 다시 실행한다. 원본은 읽기만 한다.

```bash
python manta_process.py
```

- **남기는 센서:** 선형 가속도, 자이로스코프, 중력, 조도, 근접, 초음파 반향. 값은 초음파만 바뀐다.
- **초음파 제거:** 배경 대비 상승이 3 dB 미만인 표본을 뺀다. 그런 표본이 절반을 넘는 측정은 초음파를 모두 뺀다.
- **초음파 세기 맞춤:** 배경보다 커진 부분만 조정해, 음량을 자동으로 맞추는 수집 앱의 세기에 맞춘다. P1의 폰만 적용한다. 보정값은 `Test/`의 음량 시험에서 구했고, 폰을 한 곳에 두고 잰 값이라 몇 dB 차이는 믿기 어렵다. P2의 폰은 음량 시험이 없어 측정한 세기를 그대로 둔다. 두 폰의 초음파 세기는 비교하지 않는다.

### 파일 이름

`Data/`에는 원본 CSV가 사람별 폴더(`P1_하승재`, `P2_김태희`)로 나뉘어 있다. 파일 이름은 `<상황 번호>_<상황 설명>_<수집 시각>.csv`이며 수집 시각은 UTC다. 상황 번호는 수집 앱의 상황 목록(01~14)을 따르고, 목록에 없는 상황은 99다. 수집 앱도 이 형식으로 저장한다. 이전 버전이 만든 `manta_<수집 시각>_<측정 이름>.csv`는 이 형식으로 바꿔 넣는다. `Legacy/`의 상황 설명과 CSV의 세션 이름은 대부분 영어로 옮겼고, 센서 값, 시각 등 나머지 필드는 그대로다. 필드 설명은 [수집기 README](https://github.com/swm493/MANTA/blob/main/collector/README.md#csv)에 있다.
