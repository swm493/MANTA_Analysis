# MANTA Analysis

[MANTA](https://github.com/swm493/MANTA) `collector`가 저장한 센서 CSV를 브라우저에서 열어 측정 세션끼리 비교하고, 차트를 PNG나 SVG로 내보낸다.

## 요구 사항

- 뷰어: Node.js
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
| `--input` | `Data` | `manta_plot.py`가 읽을 CSV 폴더 |
| `--output` | `manta_charts` | `manta_plot.py`가 SVG를 쓸 폴더 |

## 데이터

`Data/`에는 원본 CSV가 있다. 파일 이름은 `manta_<수집 시각>_<상황 설명>.csv`이다. 상황 설명과 CSV의 세션 이름은 대부분 영어로 옮겼고, 센서 값, 시각 등 나머지 필드는 그대로다. 필드 설명은 [수집기 README](https://github.com/swm493/MANTA/blob/main/collector/README.md#csv)에 있다.
