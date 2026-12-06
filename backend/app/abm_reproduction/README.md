# FindWise — ABM 개발 현황 및 데모 사용 안내

**최종 업데이트: 2026.12.06**

## 1. 개발 목적

산악 지형에서 발생한 실종 사건을 대상으로 실종자의 초기 위치(IPP), 지형 정보 및 행동 특성을 활용하여 시간에 따른 위치 확률 분포를 생성하는 모델을 개발하고 있습니다.

현재는 2022년 실종자 행동 기반 모델(Agent-Based Model, ABM)을 재현하고, 실제 산악 지형 및 실종 사건 데이터를 활용하여 시뮬레이션을 진행하고 있습니다.

프론트엔드의 히트맵 시각화 및 AI 기반 현장정보 반영 기능 개발에 활용할 수 있도록 모델 결과 데이터를 별도로 제공합니다.

## 2. 현재까지 진행한 작업

### 2.1. 실종자 행동 모델 구현

2022년 선행연구에서 제시한 여섯 가지 행동 전략을 구현하였습니다.

| 행동 | 약어 | 설명 |
|---|---|---|
| Random Walking | RW | 무작위 이동 |
| Route Traveling | RT | 등산로 등 선형 지형을 따라 이동 |
| Direction Traveling | DT | 특정 방향을 유지하며 이동 |
| Staying Put | SP | 현재 위치에 머무름 |
| View Enhancing | VE | 시야 확보를 위한 고도 기반 이동 |
| Backtracking | BT | 이전 이동 경로를 되짚어 이동 |

- 행동별 이동 규칙 구현
- 행동 선택 확률(PMF) 기반 혼합 행동 구현
- 공통 이동 및 시간 처리 정책 구현
- 지형에 따른 이동 가능 여부 반영
- 단일 및 다중 에이전트 시뮬레이션 구현

### 2.2. 실제 지형 데이터 구축 및 연결

미국 요세미티 지역을 대상으로 실제 지형 데이터를 구축하고 ABM에 연결하였습니다.

- DEM 기반 고도 정보 구축
- OpenStreetMap 기반 등산로, 도로, 하천 등 지형 정보 구축
- 선형 지형 및 접근 불가 영역 생성
- 위·경도, 투영좌표, 격자 인덱스 간 좌표 변환
- 공통 격자 기반 지형 데이터 정렬

현재 두 가지 해상도의 지형 데이터를 구축하였습니다.

| 구분 | 지도 범위 | 격자 크기 | 해상도 |
|---|---|---|---|
| 실험용 지도 | 20 × 20 km | 2,000 × 2,000 | 10 m |
| 논문 재현용 지도 | 20 × 20 km | 3,000 × 3,000 | 약 6.67 m |

현재 공유하는 단일 사건 데모에는 10 m 해상도의 실험용 지도를 사용하였습니다.

### 2.3. 실제 실종 사건 데이터 확보

YOSAR(Yosemite Search and Rescue) 실종 사건 데이터를 확보하고 초기 위치와 발견 위치를 사건 단위로 연결하였습니다.

- 전체 매칭 사건: 213건
- 등산객 대상 실험 후보 사건: 131건
- 단일 실종 사건을 대상으로 초기 데모 생성 완료

전체 실험 대상 사건의 확정 및 학습·검증·평가 데이터는 분리해둔 상태입니다.

### 2.4. 시간별 위치 확률 지도 생성

다수의 에이전트를 독립적으로 시뮬레이션하고, 특정 시간에 각 격자에 위치한 에이전트의 비율을 계산하여 위치 확률 지도를 생성합니다.

- 다중 에이전트 시뮬레이션
- 시간별 에이전트 위치 저장
- 격자별 에이전트 수 및 확률 계산
- 시간별 확률 지도의 희소 저장 및 복원
- 프론트엔드 활용을 위한 JSON 변환
- 백엔드 및 현장정보 반영 기능 활용을 위한 NPZ 저장

### 2.5 백엔드 모듈 구성 및 실행 흐름

`backend/app/abm_reproduction/`을 중심으로 ABM을 구현하였으며, 기능별로 모듈을 분리하여 관리하고 있습니다.

#### 주요 모듈

| 파일 및 폴더 | 역할 |
|---|---|
| `config.py` | 모델 설정 관리 |
| `agent.py` | 에이전트 상태 및 이동 이력 관리 |
| `grid.py` | 격자 구조 및 이동 가능 여부 관리 |
| `behaviors.py` | 공통 행동 및 이동 처리 |
| `behavior_selector.py` | PMF 기반 행동 선택 |
| `strategies/` | 6가지 행동 전략 구현 |
| `time_policy.py` | 이동 Step 및 실제 경과 시간 관리 |
| `map_builder.py` | 모델용 지형 데이터 구축 |
| `terrain_loader.py` | 실제 지형 데이터 로드 및 모델 연결 |
| `simulation_runner.py` | 단일 에이전트 시뮬레이션 |
| `ensemble_runner.py` | 다중 에이전트 시뮬레이션 |
| `probability_map.py` | 시간별 격자 위치 확률 계산 |
| `probability_storage.py` | 확률 지도의 희소 저장 및 복원 |
| `probability_export.py` | 시스템 연동용 JSON 및 NPZ 데이터 생성 |

#### 데이터 처리 흐름

```mermaid
flowchart TD
    A["입력: IPP, DEM, OSM, PMF, 경과 시간"]
    B["지형 데이터 구축<br/>map_builder.py"]
    C["지형 데이터 연결<br/>terrain_loader.py"]
    D["다중 에이전트 시뮬레이션<br/>ensemble_runner.py"]
    E["단일 에이전트 실행<br/>simulation_runner.py"]
    F["행동 선택 및 이동 규칙<br/>behavior_selector.py · strategies/"]
    G["시간별 위치 확률 계산<br/>probability_map.py"]
    H["확률 지도 저장 및 복원<br/>probability_storage.py"]
    I["연동용 데이터 생성<br/>probability_export.py"]
    J["프론트엔드 히트맵"]
    K["현장정보 반영 모듈"]

    A --> B --> C --> D
    D --> E
    F --> E
    E -->|개별 에이전트 결과| D
    D --> G --> H --> I
    I --> J
    I --> K
```

#### 백엔드 테스트 및 검증

Python의 `unittest`를 활용하여 기능별 단위 테스트, 통합 테스트 및 회귀 테스트를 진행하였습니다.

#### 테스트 구성

- `backend/app/abm_reproduction/test_*.py`: ABM 기능별 테스트
- `backend/tests/test_abm_reproduction.py`: ABM 테스트 통합 실행
- `backend/tests/`: 백엔드 전체 기능 테스트

#### 테스트 결과

2026.12.06 기준

| 테스트 범위 | 전체 | 통과 | Skip | 실패 및 오류 |
|---|---:|---:|---:|---:|
| 확률 저장 및 Export 통합 | 62 | 61 | 1 | 0 |
| Phase D 회귀 테스트 | 146 | 145 | 1 | 0 |
| ABM 전체 테스트 | 1,017 | 1,016 | 1 | 0 |
| 백엔드 전체 테스트 | 1,578 | 1,577 | 1 | 0 |

- 각 테스트 범위에는 중복되는 테스트가 포함되어 있습니다.
- Skip 1건은 Windows 환경의 심볼릭 링크 생성 권한과 관련된 테스트입니다.
- 실제 요세미티 지형 및 실종 사건을 활용한 데이터 생성 및 검증도 별도로 진행하였습니다.

#### 테스트 실행 방법

프로젝트 최상위 폴더에서 실행합니다.
(Windows PowerShell 기준)

**1. 가상환경 활성화 및 모듈 경로 설정**

```powershell
.\.venv\Scripts\Activate.ps1
$env:PYTHONPATH = "$PWD\backend"
```

**2. ABM 전체 테스트**

```powershell
python -m unittest discover -s backend/app/abm_reproduction -t backend -p "test_*.py" -v
```

**3. 백엔드 전체 테스트**

```powershell
python -m unittest discover -s backend/tests -p "test_*.py" -v
```

**4. 특정 모듈 테스트 (예시)**

```powershell
python -m unittest app.abm_reproduction.test_probability_map -v
```

※ ABM 전체 테스트 실행 시 상대 경로 import가 정상적으로
처리되도록 `-t backend` 옵션을 지정합니다.

현재까지 진행한 테스트는 모델 구현 및 데이터 처리 과정의 정상 동작을 확인하기 위한 것입니다. 실제 발견 위치를 활용한 모델의 예측 성능 평가는 추후 진행할 예정입니다.

세부 구현 내용 및 검증 결과는 `README.md`와 `VALIDATION.md`에 계속해 정리할 예정입니다.

## 3. 데모 데이터 안내

데모 데이터는 `data/demo/` 하위에 지역, 사건 ID, 모델 버전을 기준으로 구분하여 저장합니다.

현재 생성 및 검증이 완료된 실제 사건 데모는 다음과 같습니다.

### 3.1. 요세미티 실제 실종 사건 ABM 데모

**데이터 경로**

`data/demo/yosemite/YOSAR-2000-20001416/abm-2022-v1/`

| 항목 | 설정 |
|---|---|
| 사건 ID | YOSAR-2000-20001416 |
| 사건 발생 연도 | 2000년 |
| 실종자 유형 | 등산객(Hiker) |
| 실종자 수 | 1명 |
| 초기 위치 유형 | PLS |
| 초기 위치(경도) | -119.600010179929 |
| 초기 위치(위도) | 37.745325537705 |
| 모델 | 2022 ABM |
| 에이전트 수 | 500개 |
| Random Seed | 42 |
| 시뮬레이션 범위 | 0~6시간 |
| 결과 저장 간격 | 30분 |
| 전체 시간 프레임 | 13개 |
| 격자 해상도 | 10 m |
| 지도 범위 | 20 × 20 km |
| 좌표계 | EPSG:32611 |

행동 선택 확률은 2022년 선행연구에서 제시한 확률 분포를 사용하였습니다.

| RW | RT | DT | SP | VE | BT |
|---:|---:|---:|---:|---:|---:|
| 0.055 | 0.377 | 0.559 | 0.003 | 0.006 | 0.000 |

현재는 논문의 행동 확률을 활용한 재현 모델이며, 자체 데이터에 기반한 행동 확률 최적화는 진행하지 않은 상태입니다.

## 4. 데모 데이터 파일 구성

각 데모는 다음과 같은 파일을 기본적으로 제공합니다.

| 파일명 | 내용 |
|---|---|
| `case.json` | 사건 ID, 초기 위치, 기준 시각 |
| `grid.json` | 격자 범위, 크기, 해상도, 좌표계 |
| `timeline.json` | 시간별 위치 확률 데이터 |
| `probability_map.npz` | 희소 형식의 시간별 확률 지도 |
| `terrain_masks.npz` | 유효 지형, 접근 불가 영역, 선형 지형 |
| `snapshots.npz` | 시간별 개별 에이전트 위치 |
| `metadata.json` | 모델 설정, 시간 정보, 데이터 및 소스 출처 |

**프론트엔드 히트맵 개발 시에는 `timeline.json`, `grid.json`, `case.json`을 우선적으로 사용하시면 됩니다.**

**현장정보 반영 및 확률 갱신 기능 개발 시에는 `probability_map.npz`, `terrain_masks.npz`, `grid.json`을 활용하시면 됩니다.**

기존 모델의 시뮬레이션을 다시 실행하거나 원본 DEM 및 OSM 데이터를 별도로 다운로드하지 않아도, 제공된 결과 데이터를 직접 활용할 수 있습니다.

## 5. 프론트엔드에서 데이터 활용하기

### 5.1. 시간별 확률 데이터

`timeline.json`에는 시간별 위치 확률이 저장되어 있습니다.

주요 필드는 다음과 같습니다.

| 필드 | 설명 |
|---|---|
| `schema_version` | 데이터 형식 버전 |
| `grid_id` | 사용한 격자 ID |
| `model_version` | 모델 버전 |
| `lkp` | 초기 위치 좌표 `[경도, 위도]` |
| `last_seen_utc` | 시뮬레이션 기준 시각 |
| `result_kind` | 결과 데이터 유형 |
| `frames` | 시간별 확률 데이터 |

각 프레임은 다음과 같은 구조로 구성됩니다.

```json
{
  "elapsed_seconds": 3596,
  "cells": [
    [1000, 0.002],
    [1001, 0.004]
  ]
}
```

위 데이터는 형식 설명을 위한 예시입니다.

`cells`의 각 항목은 `[셀 인덱스, 확률]`을 의미합니다.

- `elapsed_seconds`: 시뮬레이션 시작 이후 경과 시간(초)
- 셀 인덱스: 전체 격자를 1차원으로 표현한 인덱스
- 확률: 해당 시간에 해당 셀을 점유한 에이전트의 비율

확률이 0인 셀은 저장하지 않습니다.

### 5.2. 셀 인덱스 및 좌표 변환

셀 인덱스는 행 우선 방식(Row-major order)을 사용합니다.

```text
cell_index = row × columns + col
```

셀 인덱스로부터 행과 열을 복원하는 방법은 다음과 같습니다.

```javascript
const row = Math.floor(cellIndex / grid.columns);
const col = cellIndex % grid.columns;
```

격자의 원점은 좌측 상단이며, 열은 동쪽 방향으로, 행은 남쪽 방향으로 증가합니다.

셀 중심의 투영좌표는 다음과 같이 계산할 수 있습니다.

```javascript
const x = grid.origin_x + (col + 0.5) * grid.cell_size_m;
const y = grid.origin_y - (row + 0.5) * grid.cell_size_m;
```

해당 투영좌표를 지도에서 사용하는 위·경도 좌표계로 변환하여 시각화하면 됩니다.

지도 범위 및 해상도는 고정값을 별도로 지정하기보다 `grid.json`의 정보를 사용해 주시면 됩니다.

### 5.3. 시간 프레임 활용

현재 데모는 0시간부터 6시간까지 30분 간격으로 총 13개 프레임을 제공합니다.

시간 슬라이더 등에서 원하는 프레임을 선택하여 해당 프레임의 확률 분포를 표시할 수 있습니다.

모델 내부에서는 정수 단위의 이동 Step을 사용하므로 요청 시간과 실제 경과 시간 사이에 수 초의 차이가 발생할 수 있습니다.

`metadata.json`에는 다음 시간 정보가 모두 저장되어 있습니다.

- 요청 경과 시간: `requested_hours`
- 목표 이동 Step: `target_steps`
- 실제 경과 시간: `elapsed_seconds`
- UI용 정수 경과 시간: `ui_elapsed_seconds`

## 6. 백엔드에서 데이터 활용하기

### 6.1. 실행 환경

프로젝트의 기존 Python 가상환경과 `backend/requirements.txt`에 명시된 패키지를 사용하면 됩니다.

Windows PowerShell 기준으로 프로젝트 최상위 폴더에서 다음과 같이 모듈 경로를 설정합니다.

```powershell
$env:PYTHONPATH = "$PWD\backend"
```

### 6.2. 시간별 확률 지도 로드

기존 `probability_storage.py`의 함수를 활용하여 저장된 확률 지도를 불러올 수 있습니다.

```python
from pathlib import Path

from app.abm_reproduction.probability_storage import (
    load_probability_map,
    find_frame_index,
    get_probability_frame,
    get_sparse_frame,
)

demo_dir = Path(
    "data/demo/yosemite/"
    "YOSAR-2000-20001416/abm-2022-v1"
)

probability_map = load_probability_map(
    demo_dir / "probability_map.npz"
)

# 3시간 프레임 선택
frame_index = find_frame_index(
    probability_map,
    3.0,
)

# 전체 격자의 2차원 확률 배열
probability = get_probability_frame(
    probability_map,
    frame_index,
)

print(probability.shape)
print(probability.sum())

# 확률이 존재하는 셀만 조회
frame = get_sparse_frame(
    probability_map,
    frame_index,
)

print(frame.cell_indices)
print(frame.counts)
print(frame.probabilities)
```

현재 데모에서 2차원 확률 배열의 크기는 `(2000, 2000)`이며, 각 프레임의 전체 확률 합은 1입니다.

복원된 확률 배열은 원본 데이터 보호를 위해 읽기 전용으로 제공됩니다. 확률 갱신 기능에서 수정 가능한 배열이 필요한 경우 복사하여 사용하면 됩니다.

```python
updated_probability = probability.copy()
```

### 6.3. 지형 마스크 로드

```python
import numpy as np

with np.load(
    demo_dir / "terrain_masks.npz",
    allow_pickle=False,
) as data:

    valid_mask = data["valid_mask"]
    inaccessible_mask = data["inaccessible_mask"]
    linear_feature_mask = data["linear_feature_mask"]
```

| 배열 | 설명 |
|---|---|
| `valid_mask` | 유효한 지형 영역 |
| `inaccessible_mask` | 모델에서 접근 불가로 처리한 영역 |
| `linear_feature_mask` | 등산로, 도로 등 선형 지형 영역 |

각 배열은 확률 지도와 동일한 격자 구조를 사용합니다.

현장정보 반영 기능에서는 필요한 경우 접근 불가 영역 등의 정보를 함께 활용할 수 있습니다.

## 7. 데이터 활용 시 참고 사항

- 각 시간 프레임의 확률은 해당 시점의 에이전트 위치 분포이며, 누적 이동 경로나 누적 방문 확률이 아닙니다.
- 확률이 0인 셀은 해당 시점에 시뮬레이션 에이전트가 존재하지 않았다는 의미이며, 실제 실종자가 존재할 가능성이 없다는 의미는 아닙니다.
- 현재는 500개 에이전트를 사용하므로 원본 10 m 격자의 확률 분포가 희소하게 나타날 수 있습니다.
- 시각화 과정에서 격자 집계나 스무딩을 적용하는 경우 원본 확률 데이터와 구분하여 관리할 필요가 있습니다.
- 실제 사건의 초기 위치를 사용하였으나, 정확한 마지막 목격 시각은 검증되지 않아 데모용 기준 시각을 사용하였습니다.
- 기존 프론트엔드 데이터 형식과의 호환을 위해 `lkp`, `last_seen_utc`라는 필드명을 사용하지만, 현재 사건의 실제 초기 위치 유형은 PLS입니다.
- 현재 제공하는 데이터는 모델의 초기 위치 확률 예측 결과이며, 무전 및 현장정보에 따른 확률 갱신은 적용하지 않았습니다.
- 실제 발견 위치를 기준으로 한 모델의 예측 성능 평가는 아직 진행하지 않았습니다.

## 8. 현재 검증 현황

현재까지 행동 전략, 지형 연결, 시뮬레이션 실행, 확률 지도 생성, 저장 및 복원, 데이터 내보내기에 대한 테스트를 진행하였습니다.

실제 사건 데모에 대해서도 다음 사항을 확인하였습니다.

- 500개 에이전트의 13개 시간 프레임 생성
- 총 6,500개 에이전트 위치 검증
- 시간별 확률 총합 검증
- 접근 불가 영역 내 에이전트 위치 여부 확인
- 확률 지도 저장 및 복원 결과 일치 확인
- JSON 및 NPZ 데이터 간 일치 확인
- 입력 데이터 및 기존 소스 파일 보존 확인

현재 모델 결과의 데이터 생성 및 처리 과정에 대한 검증을 완료하였으며, 예측 성능에 대한 검증은 별도로 진행할 예정입니다.

## 9. 향후 개발 계획

### 9.1. 모델 개발 및 개선

- 2022년 ABM 재현 모델의 추가 실험
- 2026년 선행연구 기반 모델 구현
- 실종자 행동 및 지형 특성 반영 방법 개선
- 실종자 유형별 행동 확률 적용 방안 검토
- 에이전트 수 및 격자 해상도에 따른 결과 비교
- 위치 확률 시각화 및 공간 집계 방식 검토

### 9.2. 모델 성능 평가

- 실제 실종 사건의 실험 대상 확정
- 사건별 초기 위치를 기준으로 한 실험 지도 구축
- 학습·검증·평가 데이터 분리
- 행동 선택 확률 최적화
- 실제 발견 위치를 활용한 정량적 성능 평가
- Ring Model, 선행연구 모델 및 자체 개발 모델 간 비교
- 모델 실행 시간 및 계산 비용 비교

### 9.3. 시스템 통합

- 프론트엔드 지도 및 시간별 히트맵 연결
- AI 기반 무전·현장정보 처리 결과와 모델 연결
- 현장정보에 따른 위치 확률 갱신 방식 검토
- 모델 결과와 수색 현황을 함께 활용하는 의사결정 지원 기능 개발

## 10. 팀원분들께

실제 사건 1건을 기반으로 시뮬레이션 진행하였고, 그때 생성되는 초기 위치 확률을 데이터로 추출해 제공합니다.

프론트엔드 및 현장정보 반영 기능 개발 시 제공된 데모 데이터를 활용해 주시면 됩니다. 어떤 식으로 데이터가 생성되는지 보여주기 위한 단계이기에, 출력 데이터의 종류와 형식에 변형이 필요할 경우 말씀 부탁드립니다.

개선이 필요하다면 편하게 변형해 주셔도 됩니다.