# MANTA Analysis

[MANTA](https://github.com/swm493/MANTA) `collector`가 저장한 센서 CSV를 브라우저에서 열어 측정 세션끼리 비교하고, 차트를 PNG나 SVG로 내보낸다.

## 요구 사항

- 뷰어: Node.js 20 이상
- SVG 차트: Python 3.10 이상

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
| `Test/` | 수집 앱을 시험하며 만든 파일. 측정 데이터가 아니다. |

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

`Data/`에는 원본 CSV가 사람별 폴더(`P1_하승재`, `P2_김태희`)로 나뉘어 있다. 파일 이름은 `<상황 번호>_<상황 설명>_<수집 시각>.csv`이며 수집 시각은 UTC다. 상황 번호는 수집 앱의 상황 목록(01~12)을 따르고, 목록에 없는 상황은 99다. 수집 앱도 이 형식으로 저장한다. 이전 버전이 만든 `manta_<수집 시각>_<측정 이름>.csv`는 이 형식으로 바꿔 넣는다. `Legacy/`의 상황 설명과 CSV의 세션 이름은 대부분 영어로 옮겼고, 센서 값, 시각 등 나머지 필드는 그대로다. 필드 설명은 [수집기 README](https://github.com/swm493/MANTA/blob/main/collector/README.md#csv)에 있다.
