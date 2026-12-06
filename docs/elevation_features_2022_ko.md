# 2022 ABM 고도 기반 특징 추출

## 1. 개요 (Overview)

고도 기반 특징 추출 모듈은 2022년 에이전트 기반 실종자 행동 모델(Agent-based Model, ABM)에서 활용하기 위한 고도 기반 선형 특징을 이진 래스터 마스크 형태로 생성한다.

본 모듈은 FindWise의 공통 지형 데이터 및 GridSpec 기반 공간 격자 구조를 활용한다. 생성된 특징 마스크는 모델 전용 지형 격자를 구축하는 과정에서 GIS 기반 선형 특징과 결합하여 사용될 예정이다.

**구현 파일**

`backend/app/map_module/elevation_features.py`

**테스트 파일**

`backend/tests/test_elevation_features.py`

## 2. 참고 연구 (Research Reference)

본 모듈은 2022년 에이전트 기반 실종자 행동 모델 연구에서 제시한 고도 기반 특징 추출 절차를 바탕으로 구현하였다.

DOI: https://doi.org/10.1038/s41598-022-09502-4

논문에서 제시한 처리 방식을 따르되, 원본 연구의 구현 결과와 수치적으로 완전히 동일함을 보장하지는 않는다.

## 3. 처리 과정 (Processing Pipeline)

1. 공통 지형 NPZ 파일 및 GridSpec 로드
2. 고도 배열, 지형 유효성 마스크 및 공간 격자 검증
3. 고도 배열에 가우시안 평활화(Gaussian smoothing) 적용
4. 중앙차분법(Central difference)을 이용한 기울기 크기 계산
5. 기울기 크기 정규화(Gradient normalization)
6. Canny 경계 검출(Canny edge detection) 적용
7. 지형 유효성 조건 적용
8. 생성된 이진 특징 마스크 검증
9. 메타데이터 생성 및 원본 지형 데이터의 SHA-256 해시 기록
10. 특징 마스크와 메타데이터를 압축 NPZ 파일로 저장

## 4. 알고리즘 파라미터 (Algorithm Parameters)

| 파라미터 | 기본값 | 단위 |
|---|---:|---|
| Gaussian sigma | 2.0 | 격자 셀 |
| Canny sigma | 1.0 | 격자 셀 |
| Canny low threshold | 0.01 | 정규화된 값 |
| Canny high threshold | 0.3 | 정규화된 값 |

통합 처리 파이프라인에서는 실험 간 전처리 조건의 일관성을 유지하기 위해 고정된 파라미터 값을 사용한다.

Gaussian sigma와 Canny sigma는 물리적 거리가 아닌 격자 셀 단위로 정의된다. 따라서 동일한 sigma 값을 사용하더라도 격자 해상도에 따라 실제 평활화의 공간적 규모가 달라진다.

## 5. 입력 데이터 (Input Data)

### GridSpec JSON

다음과 같은 공간 격자 정보를 정의한다.

- 투영 좌표계
- 격자 원점
- 셀 크기
- 격자 행 및 열의 개수
- 공간적 범위

### 공통 지형 NPZ

필수 데이터 키는 다음과 같다.

| 키 | 설명 |
|---|---|
| `elevation_m` | 미터 단위의 고도 배열 |
| `slope_deg` | 도 단위의 경사도 배열 |
| `valid` | 지형 유효성 마스크 |
| `metadata` | 지형 데이터 메타데이터 |

특징 추출 과정에서는 고도 배열과 지형 유효성 마스크를 사용한다. 기존에 생성된 경사도 배열은 본 알고리즘에서 직접 사용하지 않는다.

공통 지형 데이터의 공간 격자는 입력으로 제공된 GridSpec과 일치해야 한다.

## 6. 출력 데이터 (Output Data)

### 출력 파일명

`elevation-features-2022.npz`

### NPZ 내부 구조

| 키 | 설명 |
|---|---|
| `elevation_feature_mask` | 2차원 boolean 래스터 배열 |
| `metadata` | 스칼라 형태의 Unicode JSON 문자열 |

### 특징 마스크의 의미

- `True`: 해당 셀에서 고도 기반 특징이 검출되었음을 의미한다.
- `False`: 해당 셀에서 고도 기반 특징이 검출되지 않았음을 의미한다.

본 특징 마스크는 그 자체로 지형의 이동 가능 여부나 이동 확률을 나타내지 않는다.

### 메타데이터

메타데이터에는 다음 정보가 포함된다.

- 고도 기반 특징 저장 형식 버전(Schema version): 2
- 알고리즘 버전(Algorithm version): 1
- GridSpec 및 좌표 참조 시스템
- 입력 지형 데이터의 파일명 및 SHA-256 해시
- 알고리즘 설명 및 처리 순서
- Gaussian 및 Canny 파라미터
- 물리적 거리로 환산한 sigma 값
- 특징 셀의 개수 및 검출 비율 등의 통계 정보
- 사용한 소프트웨어의 버전
- 데이터 생성 시각

Schema version 2에서는 Canny 평활화 관련 파라미터를 명시적으로 기록한다. 특징 추출 알고리즘 자체는 Schema version 1과 동일하다.

현재 로더는 Schema version 1의 산출물을 지원하지 않으므로, 기존 산출물을 사용하려면 새로운 저장 형식으로 재생성해야 한다.

## 7. CLI 사용 방법 (CLI Usage)

백엔드 Python 가상환경을 활성화한 상태에서 프로젝트 최상위 디렉터리를 기준으로 실행한다.

PowerShell:

```powershell
$env:PYTHONPATH="backend"

python -m app.map_module.elevation_features `
    --grid data/processed/grid-tests/yosemite-eval-grid.json `
    --terrain data/processed/grid-tests/yosemite-eval-terrain-reproject.npz `
    --output data/processed/large-scale-tests/yosemite/eval-10m/elevation-features-2022.npz
```

CLI의 주요 인자는 다음과 같다.

| 인자 | 설명 |
|---|---|
| `--grid` | 입력 GridSpec JSON 파일 경로 |
| `--terrain` | 입력 공통 지형 NPZ 파일 경로 |
| `--output` | 출력 특징 마스크 NPZ 파일 경로 |

기존 산출물의 의도하지 않은 변경을 방지하기 위해 출력 경로에 동일한 파일이 존재하는 경우 덮어쓰기를 허용하지 않는다.

다른 격자 해상도 또는 지역에 적용할 경우 해당 지역에 대응하는 GridSpec과 공통 지형 데이터 파일을 사용한다.

## 8. Python 인터페이스 (Python Interface)

### 특징 추출 및 저장

```python
from app.map_module.grid_spec import GridSpec

from app.map_module.elevation_features import (
    build_elevation_features,
    load_elevation_features,
    load_elevation_feature_terrain,
)

grid = GridSpec.load(grid_path)

feature_mask, metadata = build_elevation_features(
    grid=grid,
    terrain_path=terrain_path,
    output_path=output_path,
)
```

`build_elevation_features()` 함수는 공통 지형 데이터 로드, 특징 추출, 메타데이터 생성 및 NPZ 저장을 하나의 처리 과정으로 수행한다.

### 기존 산출물 로드 및 검증

```python
elevation, valid_mask = load_elevation_feature_terrain(
    terrain_path,
    grid,
)

feature_mask, metadata = load_elevation_features(
    output_path,
    expected_grid=grid,
    valid_mask=valid_mask,
    terrain_path=terrain_path,
)
```

기존 산출물을 로드할 때 GridSpec, 지형 유효성 마스크 및 입력 지형 데이터의 경로를 함께 전달하여 공간 격자와 데이터 출처의 일치 여부를 검증할 수 있다.

## 9. 요세미티 실제 데이터 검증 (Yosemite Validation)

두 테스트 격자는 EPSG:32611 좌표계를 사용하며, 동일한 20 km × 20 km 크기의 요세미티 지역을 대상으로 한다.

10m 격자는 향후 모델 간 공통 평가를 위한 해상도이며, 약 6.67m 격자는 2022년 논문에서 사용한 격자 해상도를 재현하기 위한 것이다.

### 특징 추출 및 검증 결과

| 검증 항목 | 공통 평가용 격자 | 논문 해상도 격자 |
|---|---:|---:|
| 셀 크기 | 10m | 약 6.67m |
| 격자 크기 | 2000 × 2000 | 3000 × 3000 |
| 전체 셀 개수 | 4,000,000 | 9,000,000 |
| 유효 지형 셀 개수 | 4,000,000 | 9,000,000 |
| 고도 기반 특징 셀 개수 | 11,616 | 13,945 |
| 특징 검출 비율 | 0.290400% | 0.154944% |
| Gaussian sigma(m) | 20.0 | 13.33 |
