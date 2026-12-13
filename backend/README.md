# Backend

지형 전처리 CLI, 거리 기반 모델(Ring Model) CLI, 승인된 현장 보고를 확률 지도에 반영하는 모듈을 제공합니다. 로컬 Vite 개발 서버에서 Ring·ABM·승인 보고 미리보기 API를 제공합니다. 보고 텍스트의 규칙 기반 추출과 위치 표현의 좌표 변환 모듈을 제공하며, 둘은 연결되어 있습니다. 지휘관 승인 처리와 해시 체인 이력 저장, 반영 전후 비교 실험 모듈도 있습니다. Vercel 서버 함수(`/api/radio`, `/api/transcribe`)로 무전 텍스트 추출·승인 처리와 음성 변환을 제공합니다.


## 실종자 행동 ABM(논문 재현)

`app/abm_reproduction/`은 Hashimoto 외(2022·2026)의 에이전트 기반 실종자 행동 모델을 재현합니다. 행동 전략은 RW(무작위 보행)와 SP(머물기)·VE(높은 곳 오르기)·BT(되돌아가기)·RT(경로 따라가기)·DT(방향 유지)를 구현했습니다. RW 이외의 전략은 `strategies/`에 있습니다. 결정 지점의 행동 전환과 CT(등고선 따라가기)는 구현하지 않았습니다. CT는 논문 본문에 임계값이 없어 부록을 확인한 뒤 추가합니다. 규칙과 미구현 사유는 [행동 전략 패키지](app/abm_reproduction/strategies/README.md)를 참고하세요.

```bash
cd backend
python -m app.abm_reproduction.test_paper_rules
python -m app.abm_reproduction.strategies.test_backtracking
```

로컬 웹 ABM은 `app.abm_preview`에서 RW·RT·DT·SP·VE·BT 중 선택한 전략을 실행합니다. RT는 현재 지역의 등산로·도로·하천·물가를 격자로 변환해 사용하며, 전방에 선형 지형 셀이 없으면 RW 규칙으로 후보를 고릅니다. BT는 첫 30분간 RW로 만든 경로를 이후 되짚는 미리보기입니다. SP는 초기 이동 없이 마지막 확인 위치에 머뭅니다. 512개 경로(시드 2026)를 30분 간격으로 집계합니다. **지도 통행 조건 적용**은 현재 적용된 편집만 격자화하며 차단 셀과 막힌 모서리를 통과하지 않습니다. 미확인 셀 허용은 사용자가 선택합니다. VE와 35°·45° 실험용 경사 제한에는 `data/processed/yosemite-terrain.npz` 또는 `FINDWISE_DEM_NPZ`에 지정한 분석용 DEM이 필요합니다. 북한산은 `data/processed/bukhansan-terrain.npz` 또는 `FINDWISE_BUKHANSAN_DEM_NPZ`에 지정한 동일 격자의 분석용 DEM을 사용합니다. 표시용 고도·경사 PNG는 분석용 DEM을 대체하지 않습니다. 경사 제한이 켜지면 기준 초과 및 결측 셀은 이동에서 제외됩니다.

`app/evaluation/convert_seorak_demo.py`는 모델 담당의 설악산 산출물(manifest·config·probability_map.npz)을 해시 검증한 뒤 `data/demo/seorak/…` 데모 형식으로 변환합니다.

## 지형 격자 생성

1. 지도 지역 정보에서 격자 정의 JSON을 내보내 `data/processed/grid.json`으로 저장합니다.
2. [요세미티 자료 카탈로그](../data/catalog/yosemite.md)에서 확인한 GeoTIFF를 `data/raw/`에 저장합니다. 다운로드 가능한 HTTPS URL도 입력으로 사용할 수 있습니다.
3. 저장소 루트에서 Python 3.13으로 실행합니다. 예시의 버전은 카탈로그에 기록된 배포본 ETag입니다.

```bash
python3.13 -m venv backend/.venv
source backend/.venv/bin/activate
python -m pip install -r backend/requirements.txt
python backend/app/terrain.py \
  --dem data/raw/USGS_13_n38w120.tif \
  --grid data/processed/grid.json \
  --vertical-datum NAVD88 \
  --source-version 951230e8ff59a05ae1b3a94eaebe19e7-87 \
  --output data/processed/yosemite-terrain.npz
PYTHONPATH=backend python -m unittest discover -s backend/tests
```

고도는 미터 단위로 입력합니다. 원본을 bilinear 방식으로 정렬한 다음 중심 차분으로 경사(도)를 구합니다. 격자 가장자리나 인접 고도가 결측인 셀은 경사 계산에서 제외합니다. 수직 기준 변환은 수행 범위 밖입니다. 격자를 촘촘히 설정해도 원본의 해상도와 정확도는 그대로입니다.

NPZ 필드와 평가 기준은 [평가 초안](../docs/evaluation.md)을 참고하세요.

## 거리 기반 모델 (Ring Model)

마지막 확인 위치(LKP)를 중심으로 ISRID 거리 분위수(25·50·75·95%) 고리에 확률을 나눈 격자를 만듭니다. 거리만 사용하며 지형과 경과시간은 반영하지 않습니다.

```bash
python backend/app/ring_model.py \
  --grid data/processed/grid.json \
  --subject-type hiker_temperate_mountain \
  --lkp-lonlat -119.6 37.74 \
  --output data/processed/ring.npz
```

LKP는 `--lkp-xy X Y`(격자와 같은 투영좌표, m)로도 지정할 수 있습니다. 좌표는 예시입니다.

| 항목 | 규칙 |
| --- | --- |
| 고리별 확률 | 25 / 25 / 25 / 20%. 나머지 5%는 LKP 중심 50 × 50 km 정사각형에서 95% 고리를 뺀 면적에 균등 배분 (Sava 외, 2016) |
| 고리 안 분배 | 면적당 밀도 균등 (고리 확률 ÷ 고리 면적 × 셀 면적) |
| 격자 밖 확률 | 버린 뒤 합이 1이 되도록 다시 정규화. 격자 안에 남은 비율은 `in_grid_mass`에 기록 |

출력 NPZ는 `probability`(북→남 행, 서→동 열, 합 1)와 JSON 문자열 `metadata`(격자, LKP, 대상, 거리값과 출처, `in_grid_mass`)를 담습니다. 같은 경로의 기존 결과는 덮어쓰지 않습니다.

거리값은 `backend/app/ring_profiles.json`에서 대상·기후·지형별로 읽습니다(단위 m). 등산객의 온대·건조 산악 값만 채워져 있고, Sava 외(2016) Table 1(마일)을 km로 환산해 Doherty 외(2014)와 대조했습니다. 치매·자살 우려자는 Koester(2008) 표가 필요해 비어 있으며, 값이 비어 있으면 실행하지 않습니다. 발견점 등 평가 정답으로 거리값을 조정하지 않습니다. Yosemite 기준 링은 교차검증의 학습 폴드 안에서만 계산합니다.

- 개발 격자(6 km)는 등산객 95% 거리(약 18~19 km)보다 작아 확률의 절반 미만만 들어옵니다. `in_grid_mass`로 확인합니다.
- 바깥 5%의 밀도는 격자 크기와 무관합니다. LKP에서 25 km보다 먼 셀은 확률이 0입니다.
- 웹에서 **Ring 모델 실행**을 누르면 로컬 Vite 서버가 `ring_preview.py`를 호출해 동일한 계산 함수의 결과를 지도에 전달합니다. 실행에는 `backend/.venv/bin/python`을 사용하며, 다른 환경은 Vite 실행 전에 `FINDWISE_PYTHON`에 Python 실행 파일의 절대 경로를 지정할 수 있습니다.
- CLI가 저장한 NPZ는 분석용 파일입니다. 웹의 시간별 결과 가져오기는 기존 JSON 형식을 사용합니다.

## Ring 기준선과 ABM 비교 평가

요세미티 ABM 본실험 결과 묶음(`yosemite-final-24h_full.zip`)의 사건마다 Ring 모델을 실행하고, 두 모델을 같은 함수로 채점해 표와 그림을 만듭니다.

```bash
PYTHONPATH=backend python -m app.evaluation.compare_ring_abm \
  --abm-zip ~/orca/yosemite-final-24h-handoff/yosemite-final-24h_full.zip \
  --output data/evaluation/yosemite/ring-vs-abm \
  --subject-type hiker_temperate_mountain --workers 8
```

- Ring의 입력은 사건별 격자와 IPP뿐입니다. 발견점은 채점에만 씁니다. 결과는 발견점에서 나온 값이므로 `data/evaluation/` 아래에 두고 커밋하지 않습니다.
- Ring에는 시간 축이 없습니다. Ring 지도 한 장을 ABM의 모든 시점(0~24시간)과 비교합니다.
- ABM 지도는 에이전트 500명의 위치 표본이라 10 m 셀에서는 거의 겹치지 않습니다. 순위 지표는 250 m(대표)와 100 m 구간으로 묶어 계산합니다.
- 재계산한 ABM 지표를 묶음 안의 `metrics/frame_metrics.csv`와 대조하고, 다르면 종료 코드 1로 끝납니다.

| 지표 | 정의 |
| --- | --- |
| `bin_*_recall_at_{A}km2` | 확률이 높은 구간부터 A km²를 수색했을 때 발견 구간이 포함되는 비율. 동점은 비율로 포함하고 확률 0인 구간은 수색하지 않음 (ABM 실험과 같은 규칙) |
| `bin_*_recall_zl_at_{A}km2` | 위와 같되 확률 0인 구간을 마지막에 무작위 순서로 수색 |
| `bin_*_area_to_find_km2` | 발견 구간까지 수색하는 면적의 기댓값 (0 구간은 마지막에 수색) |
| `mass_within_{r}m` | 발견점 반경 r 안의 확률 합 |
| `expected_distance_m` | 발견점까지의 확률 가중 평균 거리 |
| `in_grid_mass` | Ring 확률 중 격자 안에 들어온 비율 (정규화 전) |

Ring은 격자 전체에 확률이 있고 ABM은 약 500개 셀에만 있습니다. 0 구간을 수색하지 않는 규칙만 쓰면 넓은 면적에서 ABM이 불리하므로 두 규칙을 모두 기록합니다.

집계는 세 집합으로 냅니다: `all`(발견점이 격자 밖이면 적중률 0), `found_in_grid`, `paper_compatible`.

출력: `ring_case_metrics.csv`(사건당 1행), `abm_frame_metrics.csv`(사건 × 시점), `comparison_aggregate.csv`, `paired_comparison.csv`(사건별 Ring − ABM 차이, 우세 건수, Wilcoxon 부호순위 검정), `summary.md`, `run.json`, `figures/`(수색 면적별 발견 비율, 시간별 적중률, 시간별 거리 지표, 사건별 산점도, 예시 지도).

## 지형과 이동 조건

### 분석 자료 준비 상태

로컬 Vite 개발 서버의 `GET /api/analysis-status?region=bukhansan`은 해당 지역의 수치 DEM을 검사합니다. 지역·격자 정의와 파일/환경변수 경로는 `frontend/src/map/regions.ts` 설정을 따르며, 모델 실행과 같은 경로를 사용합니다. 지역 ID를 모르면 400, Python 환경을 실행할 수 없으면 503, DEM 없음/검증 실패는 상태 JSON의 `missing`/`invalid`로 반환합니다. 서버의 실제 파일 경로는 응답하지 않습니다. 정적 빌드에는 이 API가 없습니다.

검사는 DEM 버전·격자 ID·CRS·원점·행/열·셀 크기·m 단위, 배열 모양과 수치형, boolean `valid` 마스크를 확인합니다. 유효 셀의 고도·경사는 유한해야 하고 경사는 0–90° 범위여야 합니다. 유효 셀이 하나도 없으면 실행할 수 없습니다. 마스크에서 제외한 셀은 실제 모델 입력에서도 NaN으로 처리합니다. 현재 위치의 고도·경사·통행 가능 여부는 모델 실행 시 추가 검사합니다.

북한산은 `data/processed/bukhansan-terrain.npz` 또는 `FINDWISE_BUKHANSAN_DEM_NPZ`, 요세미티는 `data/processed/yosemite-terrain.npz` 또는 `FINDWISE_DEM_NPZ`를 사용합니다. 새 파일을 준비한 후 화면의 **자료 다시 확인**을 누릅니다. 지형 PNG와 등고선 타일만으로 DEM 준비가 완료되지는 않습니다. Windows 개발 서버는 기본으로 `backend/.venv/Scripts/python.exe`를 사용하고, 다른 Python은 `FINDWISE_PYTHON`으로 지정합니다.

지도에서 내보낸 격자 JSON으로 OSM 도로·수계와 복합 수역을 가져옵니다.

```bash
python backend/app/fetch_terrain.py --grid data/processed/yosemite-grid.json --output data/raw/yosemite-terrain-v2.geojson
```

준비된 기본 파일은 개발 서버와 빌드에서 자동으로 제공됩니다. 지도 또는 통행 설정 메뉴에서 통행 상태를 바꾸고 이유를 적용합니다. 구역 지정은 두 모서리로 사각형을 만듭니다. 고급 설정에서 사용자 GeoJSON 추가와 백업·모델 입력 저장을 사용할 수 있습니다. 수정은 IndexedDB에 저장되고 마지막 확인 정보는 localStorage에 저장됩니다. 브라우저 저장소를 차단하거나 지우면 백업 파일이 필요합니다.

```bash
python backend/app/access.py data/processed/findwise-terrain-access.geojson data/processed/access.npz
```

출력 배열은 같은 격자의 `access`(0 미확인, 1 가능, 2 불가)와 `linear_features`(선형 지형 여부)입니다. 모든 접촉 셀을 포함합니다. 기본 자료에서는 불가 판정이 가능·미확인보다 우선하며, 이후 적용한 사용자 수정이 우선합니다. 모델은 미확인 영역을 허용할지 명시하고 공통 이동 함수를 호출합니다. 이 함수는 한 칸 이내 이동, 출발·도착 셀, 대각선 양옆 셀을 확인합니다.

복합 수역은 분할·역방향 경계를 연결하고 섬을 내부 구멍으로 보존합니다. 불완전하거나 교차한 경계는 오류로 중단합니다. 태그 범위 밖의 수역과 실제 통행 조건은 추가 검토가 필요합니다. 데이터 출처는 OpenStreetMap contributors이며 [ODbL 이용 조건](https://www.openstreetmap.org/copyright)을 따릅니다. 지도 내보내기에는 적용 이력과 격자·설정 버전이 포함됩니다. 변경 근거 미리보기는 적용 후에 저장됩니다.


모델에서의 호출 예시는 다음과 같습니다. `allow_unknown`은 반드시 명시합니다.

```python
from app.movement import can_move
allowed = can_move(access, (row, column), (next_row, next_column), allow_unknown=False)
```

출발 셀이 차단된 경우 이동과 제자리 유지 모두 허용하지 않습니다. 이는 초기 위치 검증을 요구하는 규칙입니다. 수역 셀의 판정은 설정 기반이며 실제 현장 통행 가능성을 보증하지 않습니다.


모델 결과의 `terrain_revision`은 내보낸 지형 패키지의 `revision`과 같아야 합니다. 프론트는 정보가 없거나 버전이 다를 때 경고를 표시합니다. 클라이언트의 표시 토글을 모델의 통행 조건으로 해석하지 않습니다.

### OSM 데이터 수집 정책

PBF 기반 추출 파이프라인(`app/map_module/osm_extract.py`)을 FindWise의 기본 OSM 데이터 수집 방식으로 사용한다.

모델 개발 및 평가 과정에서 재현성과 지형 입력 데이터의 일관성을 확보하고, 외부 API의 가용성에 의존하지 않도록 로컬 OSM PBF 스냅샷을 사용한다.

Overpass 기반 파이프라인(`app/fetch_terrain.py`)은 특정 지역의 OSM 데이터를 수집하기 위한 선택적 대안으로 유지한다.

두 파이프라인은 동일한 공통 OSM 스키마를 따르는 지형 객체(Feature)를 생성하도록 설계되었다.

**검증 현황**

- PBF 추출: 북한산 및 요세미티 테스트 영역의 실제 OSM 데이터를 활용하여 검증 완료.
- Overpass 추출: 구현 및 Mock 기반 테스트를 통한 검증 완료.
- 실제 Overpass API 연동: JSON 형식이 아닌 API 응답으로 인해 검증 보류.

주요 지형 전처리 및 ABM 평가 파이프라인은 Overpass API에 대한 접근 없이 실행할 수 있다.

## 공통 OSM 격자화 (Common OSM Rasterization)

`app/map_module/osm_grid.py`는 공통 OSM 벡터 지형 데이터를 공통 격자 규격(`GridSpec`)에 정렬된 Boolean 래스터 마스크로 변환한다.

### 주요 기능

- OSM 스키마 버전, 지형 객체의 분류, 기하 정보(Geometry) 및 공간 격자의 일관성을 검증한다.
- WGS84 좌표를 대상 투영 좌표계(CRS)로 변환한다.
- 주요 지형 유형과 세부 유형을 나타내는 19개의 Boolean 마스크를 생성한다.
- 서로 다른 지형 유형 간의 중첩을 보존한다.
- PBF 및 Overpass 기반으로 생성된 공통 GeoJSON 입력을 모두 지원한다.
- 래스터 마스크와 메타데이터를 압축된 NPZ 파일로 저장한다.
- 데이터 출처 정보, 벡터 입력 파일의 SHA256 해시값, 격자화 정책, 소프트웨어 버전 및 마스크 통계를 기록한다.
- NPZ 파일을 불러올 때 저장된 마스크와 메타데이터를 검증한다.
- 기존 출력 파일의 덮어쓰기를 방지한다.

### 격자화 정책 (Rasterization Policies)

- 선형 지형(Linear Features): `all_touched=True`
- 면형 지형(Polygon Features): `all_touched=False`
- 배열 인덱스 순서: `(row, column)`
- 마스크 자료형: `bool`
- 도로, 수역 및 수역 경계의 상위 유형 마스크는 각각의 세부 유형 마스크에 대한 합집합(OR 연산)으로 생성한다.

OSM 마스크는 접근 가능 여부나 이동 제약 조건이 아닌, 격자 내에서 검출된 공간적 지형 특성을 나타낸다. 지형 데이터의 유효성 및 접근 가능 여부에 관한 정책은 후속 모듈에서 별도로 적용한다.

### 공통 CLI 실행 방법

프로젝트 최상위 디렉터리에서 PowerShell을 사용하여 다음 명령어를 실행한다.

```powershell
$env:PYTHONPATH = "backend"

python -m app.map_module.osm_grid `
    --common `
    --grid path/to/grid.json `
    --features path/to/features.geojson `
    --output path/to/osm-grid.npz
```

생성된 NPZ 파일에는 19개의 Boolean 마스크와 JSON 문자열 형태의 메타데이터가 포함된다.

### 하위 호환성 (Backward Compatibility)

기존 등산로 및 수계(Waterway) 격자화 CLI도 계속 지원한다.

```powershell
python backend/app/map_module/osm_grid.py `
    --grid path/to/grid.json `
    --trails path/to/trails.geojson `
    --waterways path/to/waterways.geojson `
    --output path/to/legacy-osm-grid.npz
```

### 테스트 및 검증

```powershell
$env:PYTHONPATH = "backend"

python -m unittest discover -s backend/tests -p "test_osm_grid.py" -v
```

본 모듈에는 메타데이터 검증, 지형 객체 검증, 좌표계 변환, 격자화, 마스크 일관성, NPZ 저장 및 로딩, 오류 처리, CLI 호환성을 검증하는 37개의 자동화 테스트가 포함되어 있다.

또한 북한산 및 요세미티의 실제 OSM 데이터를 활용하여 셀 크기 10m, 400 × 400 크기의 격자에서 공통 OSM 격자화 파이프라인의 동작을 검증하였다.

## 현장 보고 반영 (`app/radio`)

승인된 현장 이벤트를 확률 격자에 반영하는 모듈입니다. 웹은 `/api/radio`(로컬 개발 서버와 Vercel 모두 `app.radio_preview`)로 무전을 해석(extract)하고, 사람이 승인한 보고를 현재 ABM 시점에만 반영(review)합니다. 계산 함수는 상태를 저장하지 않으며, 웹이 승인 기록과 계산 결과를 브라우저에 함께 저장한 뒤 표시합니다. 진입 불가 보고와 구역 겹침 검토는 웹에서 기록으로 관리합니다. 보고 텍스트는 규칙 기반 추출(`app/radio/extract.py`)로 이벤트 초안을 만들 수 있으며, 결과는 항상 승인 대기 상태이고 화면 연결은 후속 범위입니다. 위치 표현은 `app/radio/locate.py`가 구역명 사전이나 "여기서 북쪽 200m" 같은 상대 위치에서 좌표 후보로 바꿉니다. `extract_report`에 사전과 기준 좌표를 넘기면 추출 결과의 위치에도 좌표를 채웁니다. 위치가 불분명한 상대 위치와 취소·정정 문장은 좌표를 확정하거나 이벤트를 만들지 않습니다 (아래 "위치 확정" 참고).

| 파일 | 역할 |
| --- | --- |
| `app/radio/schema.py` | 무전 보고·이벤트 스키마 (유형, 확인 강도, 상태, JSON 변환) |
| `app/radio/update_map.py` | 격자 정의, 이벤트 반영, 우선 수색 구역 |
| `app/radio/extract.py` | 무전 텍스트에서 보고 유형·위치 표현·확인 강도를 추출 (규칙 기반, 승인 대기로 생성) |
| `app/radio/evaluate.py` | 무전 시험지(`data/samples/radio-test-set.json`)로 추출 정확도를 계산 (유형별 F1, 위치·강도 정확도) |
| `app/radio/compare.py` | 규칙 vs 규칙+AI 보조 비교(정확도, AI 호출·오류·지연, 잘못 확정한 좌표). 시험지·사전·프롬프트의 SHA-256 기록 |
| `app/radio/case_eval.py` | 사례 평가: 모델 결과에 보고를 순서대로 반영해 발견점 거리·반경 내 질량 계산. 입력 SHA-256 기록·검증 |
| `app/radio/convert_abm_npz.py` | 모델 담당의 희소 확률(probability_map.npz)을 case_eval용 timeline(frames[].cells)으로 변환. 입력 SHA-256 검증(`--sha256 npz=… grid=…`) |
| `app/radio/locate.py` | 위치 표현을 좌표로 변환 (구역명 사전 조회, "여기서 북쪽 200m" 같은 상대 위치 계산) |
| `app/radio/simulate.py` | 무전 반영 전후 비교 실험 (합성 시나리오) |
| `app/radio/review.py` | 지휘관 승인·수정 후 승인·거절 상태 전이 |
| `app/radio/history.py` | 추가 전용 이력(해시 체인)과 이력으로 지도 상태 복원 |
| `app/radio/workflow.py` | 접수 → 승인 처리 → 지도 반영 → 이력 기록을 묶는 함수 |
| `app/radio/soniox_probe.py` | 녹음 → Soniox 변환 → 추출까지 출력 형식을 점검하는 개발 도구 (운영 연동 아님) |
| `app/radio_preview.py` | /api/radio 계산 함수. 추출·승인 결과와 지도 반영 결과를 돌려줌(상태 저장 없음) |
| `app/radio_transcribe.py` | 녹음(바이트) → Soniox 변환 → 임시 파일 삭제. 오디오 SHA-256 반환 |
| `app/radio/llm_assist.py` | 규칙으로 못 읽은 문장의 유형만 AI가 제안(선택 기능, 위치는 규칙으로만 계산) |
| `app/radio/llm_client.py` | `llm_assist`용 OpenAI 호출 어댑터. `OPENAI_API_KEY`가 있을 때만 생성되며 없으면 AI 보조는 꺼짐 |

### 반영 규칙

| 이벤트 | 지도 변화 |
| --- | --- |
| 수색 완료 | 영역 셀 × (1 − POD) 후 정규화. 확률이 0이 되지 않음(POD 상한 0.95) |
| 흔적 발견 | 확률 일부(`weight`)를 발견 지점 주변 가우시안으로 옮김. 확률 0인 셀도 올라감. 단 `/api/radio`의 승인 경로는 보낸 셀 목록 안에서만 계산한다: 발견 지점에서 가까운 셀(σ의 3배 이내)만 키우고 없던 셀은 0으로 둔다. 가까운 셀이 없으면 지도는 그대로이고 표식만 남김 |
| 진입 불가·위험 요소 | 확률은 유지하고 표식만 추가 |

- 승인 또는 수정 후 승인 상태의 이벤트만 반영합니다. 승인 대기·거절은 이력만 남깁니다.
- 같은 `event_id`는 한 번만 반영합니다.
- 위치(좌표·영역)를 알 수 없으면 반영하지 않고 이력에 사유를 남깁니다.
- POD(꼼꼼히 0.8 / 보통 0.5 / 대충 0.3)와 흔적 파라미터(반경 300 m, 이동 비율 0.3, 셀 목록 방식의 증가 배수 `boost` 4.0, 영향 거리 σ의 3배)는 임시 값입니다. 셀 목록 방식은 ABM처럼 확률이 일부 셀에만 있는 격자용입니다(모델 담당과 협의 중).
- 진입 불가·위험 요소 표식은 위의 통행 조건(`access`)과 아직 연결되어 있지 않습니다. 모델의 이동 제한에는 쓰이지 않습니다.

### 사용 예

```python
import numpy as np
from app.radio.schema import Confidence, EventType, FieldEvent, Location, Status
from app.radio.update_map import GridSpec, apply_event, new_state, top_zones

grid = GridSpec.from_json_file("data/processed/grid.json")  # 지도에서 내보낸 격자 JSON
state = new_state(np.ones(grid.shape))  # 균등 확률 예시; 실제 사용 시 모델 결과로 대체

event = FieldEvent(
    "e1", EventType.SEARCHED,
    Location(value="동쪽 계곡", x=270000, y=4182000, radius_m=200),  # 임의 좌표
    Confidence.THOROUGH, status=Status.APPROVED,
)
state = apply_event(state, event, grid)  # 새 MapState를 돌려줌 (입력은 바뀌지 않음)
zones = top_zones(state.prob, grid, n=3)  # 우선 수색 구역 Top-3
```

### 승인과 이력 저장

서버 함수는 `/api/radio`로 제공합니다. 아래 예시는 Python에서 직접 호출하는 방법입니다.

- 승인(`review.py`): 승인 / 수정 후 승인 / 거절. 이미 처리된 이벤트는 다시 처리할 수 없고, 처리자가 필수입니다.
  수정할 수 있는 항목은 유형, 확인 강도, 메모, 위치뿐입니다.
- 이력(`history.py`): 항목마다 직전 항목의 SHA-256 해시를 포함하는 추가 전용 기록입니다.
  중간 항목을 고치거나 빼면 `verify()`가 찾아냅니다. 메모리와 JSON Lines 파일 저장소가 있습니다.
- 연결(`workflow.py`): `decide()`는 중복 이벤트와 현재 지도 버전을 잠금 안에서 확인하고, 계산 후 승인·지도 기록을 `append_many()`로 함께 저장합니다. 저장 전 쓰기·동기화·교체가 실패하면 기존 파일과 입력 상태가 유지되고 재시도할 수 있습니다.
- 파일 저장은 같은 디렉터리의 임시 JSONL을 쓰고 `fsync`한 뒤 `os.replace`로 교체합니다. 별도 `.lock` 파일을 사용하므로 다른 요청이 파일을 교체해도 잠금 대상이 바뀌지 않습니다. 잠금 경합은 재시도 가능한 오류로 반환합니다. macOS/Linux는 `flock`, Windows는 `msvcrt.locking`을 사용합니다. 운영 중 잠금 파일을 지우면 안 됩니다.
- 다른 요청이 먼저 처리한 뒤의 오래된 지도는 승인을 거부합니다. `replay()`로 같은 초기 확률·격자·계산 설정의 상태를 복원한 뒤 재시도합니다. 기존 JSONL 형식은 유지하며, 승인·지도 기록 쌍이 불완전하거나 반영 버전이 다르면 복원을 중단합니다. 기존 불완전 기록을 자동 삭제하거나 적용하지 않습니다.
- 현재 저장소는 로컬 시연용입니다. 파일이 유지되지 않는 배포 환경·공유 네트워크 파일 시스템·다중 서버에서는 같은 트랜잭션 계약을 가진 DB 저장소가 필요합니다.

```python
from app.radio.history import JsonlHistory, replay
from app.radio.review import APPROVE
from app.radio.update_map import new_state
from app.radio.workflow import decide, receive_report

store = JsonlHistory("data/processed/radio-history.jsonl")
receive_report(store, report)
state = new_state(prior)
for event in report.events:
    state, after = decide(state, store, grid, event, APPROVE, "지휘관A")

state = replay(prior, grid, store.entries())  # 이력만으로 지도 상태 복원
```

이력 파일은 `data/processed/` 아래에 두면 저장소에 포함되지 않습니다.

### 위치 확정 (`locate.py`)

무전 속 위치 표현을 좌표 후보로 바꿉니다. 결과는 이벤트 후보의 위치일 뿐이며 지휘관 승인 전에는 지도에 반영되지 않습니다.

```python
from app.radio.locate import Gazetteer, resolve_relative

gazetteer = Gazetteer.from_json_file("data/samples/radio-gazetteer-example.json", grid)
location, warnings = gazetteer.resolve("두 번째 갈림길 수색 완료")          # 구역명 사전
location, warnings = resolve_relative("여기서 북쪽 200m", (x, y), grid=grid)  # 보고 대원 좌표 기준

from app.radio.extract import extract_report

result = extract_report("여기서 북쪽 200m 수색 완료", "r1", gazetteer=gazetteer, reference_xy=(x, y), grid=grid)
```

- 사전은 JSON이며 항목마다 `name`, `aliases`(선택), 좌표(`x`, `y` 또는 `lon`, `lat`), `radius_m`(선택)을 적습니다. `lon`, `lat`는 격자 `crs`가 있을 때 변환합니다. (변환에 rasterio가 필요해 Vercel 배포에서는 x, y를 씁니다) 이름은 공백을 무시하고 비교하며, 겹치는 이름이나 격자 밖 좌표는 읽을 때 오류입니다. 우리말 서수(첫·두·세…열 번째)는 "1번째"처럼 숫자 형태로 통일해 비교하므로 "두 번째 갈림길"과 "2번째 갈림길"은 같은 지명입니다(Soniox가 숫자로 적는 경우 대응). "12번째" 안의 "2번째"처럼 더 큰 숫자의 일부는 지명으로 보지 않습니다.
- 한 문장에 지명이 둘 이상이면 추측하지 않고 경고만 돌려줍니다.
- 상대 위치는 기준 좌표가 없으면 계산하지 않습니다. 기준을 말하지 않은 표현("북쪽 200m")은 보고 대원 위치로 가정한다는 경고를 붙입니다. 거리가 0 이하이거나 5 km를 넘으면 반영하지 않습니다. 숫자는 아라비아 숫자만 읽습니다. "100m", "100 m", "100미터"는 같은 거리로 읽지만 "백 미터"처럼 한글로 쓴 숫자는 읽지 못합니다. Soniox 변환 결과는 "200 m", "1.5 km"처럼 숫자와 단위 사이가 띄어져 나오는데 그대로 읽습니다. 소수점이 있는 거리도 한 문장으로 처리합니다. 다만 Soniox가 "이백 미터"를 "200 m"로 바꿔 적은 것을 녹음 1건에서 확인해, 변환을 거친 문장에서는 한글 숫자가 문제되지 않았습니다.
- `extract_report`는 사전 지명 뒤에 "에서/부터/기준"이 붙은 상대 위치("두 번째 갈림길에서 북쪽 200m")를 그 지명의 좌표에서 계산합니다. 조사 없이 지명과 함께 나온 상대 위치("동쪽 계곡 근처 북쪽 200m")나 지명이 둘 이상인 경우는 기준이 불분명해 계산하지 않고 경고합니다. 이때 위치에는 지명만 남고 좌표·반경은 없으며, 승인해도 "위치 불명"으로 기록되고 지도는 바뀌지 않습니다.
- `data/samples/radio-gazetteer-example.json`의 좌표는 임의 값이며 실제 지명의 위치가 아닙니다.
- `data/samples/radio-gazetteer-bukhansan.json`은 북한산 개발용 지명 19곳(lon/lat, 격자 crs EPSG:5179 필요, 확인일 2026-12-05)입니다. 지도 핀을 기준으로 만든 시연용이며 공식 지명 좌표가 아닙니다. 사건이 정해지면 근처 지명을 추가합니다.
- `data/samples/radio-gazetteer-seorak.json`은 설악산 시연용 지명 15곳(lon/lat와 변환한 x, y, 격자 `SEORAK-2023-0526-01`·EPSG:5179, 확인일 2026-12-12)입니다. 인터넷 지도 서비스의 대략 좌표이며 공식 측량값이 아닙니다. 별칭(오색, 소공원, 천불동, 양폭, 희운각 등)을 포함하고, 발견 장소인 작은형제바위골은 평가 정답과 겹쳐 넣지 않았습니다. lon/lat만 있는 사전은 서버에서 좌표 변환 라이브러리(rasterio)가 필요한데 Vercel 배포에는 없으므로, 배포에서 쓸 사전은 x, y를 함께 둡니다.
- 명령줄: `PYTHONPATH=backend python -m app.radio.locate "여기서 북쪽 200m" --reference 270000 4182000`
- "취소", "정정", "잘못 말씀" 같은 철회·정정 문장은 이벤트를 만들지 않습니다(보고 상태 "기록만"). 어느 이벤트를 어떻게 고치는지 알 수 없으므로 지휘관이 이전 이벤트를 거절한 뒤 다시 보고하게 합니다. 이미 승인된 이벤트는 되돌릴 수 없습니다.
- "A가 아니라 B", "A는 아니고 B"는 A를 부정된 내용으로 보고 B만 읽습니다(예: "수색 완료가 아니고 아직 진행 중"은 이벤트 없음). "뿐만 아니라"는 추가이므로 부정으로 보지 않습니다. "낙석을 치워서 위험이 해소됐습니다"처럼 이미 해소된 위험은 기록만 합니다. "수색 완... 완료"처럼 끊긴 말은 이어 읽고 "음..." 같은 군말은 뺍니다(원문은 그대로 보관). 위치 없이 먼저 나온 "발견하지 못했습니다"는 뒤의 수색 완료 이벤트 메모("흔적 없음")로 붙입니다. 위치 없이 바로 이어진 진입 불가·위험 요소 문장("길이 끊겼습니다")은 앞 이벤트의 메모로 붙이고 새 이벤트를 만들지 않습니다. 이벤트는 문장마다 만들므로 한 문장에 두 유형이 함께 있으면 하나만 읽습니다.

### 격자 규약

- 좌표는 격자와 같은 투영좌표(m)이며, `origin`은 북서쪽 모서리입니다.
- 배열은 북→남 행 순서, 각 행은 서→동입니다. 인덱스는 `row * columns + column`입니다.
- 격자 값은 코드에 고정하지 않고 `GridSpec.from_dict()`/`from_json_file()`로 읽습니다.

### 평가

`PYTHONPATH=backend python -m app.radio.evaluate data/samples/radio-test-set.json`로 추출 정확도를 계산합니다. 시험지는 합성 문장 초안이며 팀 검토 전입니다. 녹음 20문장 기준 글자 오류율 1.2%는 조용한 환경의 한 사람 녹음이며, 현장 성능의 증거가 아닙니다. 잡음·다른 화자·말투 녹음 10개와 65초 이상 긴 녹음 1개는 모두 변환에 성공했고(2026-12-07, 개인 배포), 오디오 SHA-256을 기록했습니다. 알려진 오류는 TV·음악 배경에서 "하프돔"이 "하프도마르"로 인식된 것입니다.

시험지의 고유 지명 문항은 `--gazetteer`로 구역명 사전을 주면 위치 확정까지 포함해 잽니다(`--grid`, `--reference`도 받습니다). 사전 없이는 틀립니다. 예시 사전에는 시험지의 지명이 들어 있어 메커니즘 확인용이며, 정확도 평가에는 쓰지 마세요.

시험지는 다섯 종류입니다: 개발용(`radio-test-set.json` 30문항, `radio-test-set-dev-ext.json` 30문항, `radio-test-set-dev-rules.json` 17문항, `radio-test-set-dev-stt.json` 14문항)과 최종용(`radio-test-set-final.json` 60문항). 개발용은 규칙·프롬프트를 고치며 자유롭게 쓰고, 최종용은 확정 뒤 한 번만 재며 고칠 때 문장을 보고 고치지 않습니다. 자세한 내용은 `data/samples/README.md`를 참고하세요.

규칙과 AI 보조를 함께 비교합니다(`OPENAI_API_KEY`가 있으면 AI도 잰다. 시험지 문장이 OpenAI로 전송된다).

```bash
PYTHONPATH=backend python -m app.radio.compare data/samples/radio-test-set-dev-ext.json --gazetteer data/samples/radio-gazetteer-example.json
```

모델 담당 산출물의 확률 지도는 먼저 `convert_abm_npz`로 변환합니다. 요세미티 3번 사건의 명령과 입력 해시는 `data/samples/README.md`에 있습니다. 발견점(find.json)은 정답이라 저장소에 포함하지 않습니다.

사례 평가(`case_eval`): 모델 결과 위에 보고를 순서대로 반영해 발견점 거리를 잽니다. `--order random --runs N`은 무작위 순서 기준선입니다. 결과가 나빠져도 시나리오를 바꾸지 않고 그대로 기록합니다. `<해시>`는 입력 파일의 SHA-256(`sha256sum`)으로 바꿉니다.

```bash
PYTHONPATH=backend python -m app.radio.case_eval --grid grid.json --timeline timeline.json \
  --gazetteer gazetteer.json --find find.json --find-hour 20 --order greedy \
  --sha256 grid=<해시> --sha256 timeline=<해시> --out result.json
```

#### 무전 반영 전후 비교 (합성 시나리오)

```bash
PYTHONPATH=backend python -m app.radio.simulate
PYTHONPATH=backend python -m app.radio.simulate --sweep pod-scale 1.0,0.7,0.5
PYTHONPATH=backend python -m app.radio.simulate --sweep location-error 0,100,300
# 실제 Ring 모델 확률로 (격자는 5×5로 합쳐 200×200으로 계산)
PYTHONPATH=backend python -m app.radio.simulate --grid data/processed/grid.json --prior-npz data/processed/ring.npz --coarsen 5
```

무전을 반영하지 않을 때, 수색한 영역을 통째로 지울 때, 현재 규칙(확률 보정)으로 반영할 때를 같은 실종자 위치와 같은 난수로 비교합니다.
지도가 정확하고 실종자가 지도 분포에서 나온다고 가정한 합성 시나리오이므로 현장 성능의 증거가 아닙니다.
`--grid`와 `--prior-npz`로 실제 확률 격자(예: Ring 모델 결과)를 지정할 수 있고, 큰 격자는 `--coarsen 5`처럼 셀을 합쳐 계산량을 줄입니다(확률 합 보존). 격자·확률 파일의 SHA-256이 출력에 기록됩니다. Ring 결과는 위의 `ring_model.py` 명령으로 먼저 만듭니다.

### Vercel 함수 (`api/`)

| 경로 | 입력 | 설명 |
| --- | --- | --- |
| `/api/radio` | JSON | 보고 텍스트 추출, 승인·수정 후 승인·거절 처리와 지도 반영 계산 |
| `/api/transcribe` | 녹음 원본(오디오 본문) | Soniox 변환. 본문 4MB 이하 |

- 서버는 상태를 저장하지 않습니다. 승인 기록과 이력은 화면이 보관합니다.
- 같은 출처의 요청만 받습니다. 다른 Origin은 403입니다.
- `SONIOX_API_KEY`는 Vercel 환경 변수로만 설정합니다. 없으면 `/api/transcribe`는 503입니다.
- 변환 응답에 오디오 SHA-256이 들어 있어 어떤 녹음에서 나온 글인지 대조할 수 있습니다.
- AI 보조 해석은 규칙으로 읽지 못한 문장에만 쓰고, 결과는 항상 승인 대기입니다. `OPENAI_API_KEY`가 있으면 켜지고 없으면 꺼집니다. `FINDWISE_LLM_MODEL`로 모델을 바꾸고(기본 `gpt-4o-mini`) `FINDWISE_LLM=off`로 키가 있어도 끌 수 있습니다. 켜면 규칙이 못 읽은 문장이 OpenAI로 전송됩니다.
- 테스트: `test_radio_preview.py`, `test_vercel_radio.py`, `test_radio_transcribe.py`, `test_vercel_transcribe.py`, `test_radio_llm_assist.py`, `test_radio_llm_client.py`, `test_radio_ambiguity.py`, `test_radio_rules2.py`, `test_radio_rules3.py`, `test_radio_clue_existing.py`, `test_radio_locate_numbers.py`, `test_radio_compare.py`, `test_radio_gazetteer_bukhansan.py`, `test_radio_gazetteer_seorak.py`, `test_radio_preview_ui.py`, `test_radio_case_eval.py`. `OPENAI_API_KEY`가 설정된 상태로 테스트하면 실제 호출이 일어날 수 있으니 해제하고 실행합니다.
- 배포 설정: 함수가 `backend/`를 함께 쓰므로 Vercel 프로젝트의 Root Directory는 저장소 루트(비움), Framework Preset은 Other로 둡니다. 루트 `vercel.json`이 빌드 명령(`frontend/`), 출력 폴더, `backend/` 포함, 최대 실행 시간을 지정합니다. 함수 의존성은 루트 `requirements.txt`가 따르며 함수가 쓰는 `numpy`만 직접 적습니다. Vercel이 `-r backend/requirements.txt`를 읽지 못하고, 지도용 패키지(rasterio 등)는 함수 용량을 키우므로 넣지 않습니다. 개발·테스트용 전체 목록은 `backend/requirements.txt`입니다.
- 프리뷰 배포에 Vercel Authentication(배포 보호)이 켜져 있으면 외부 요청이 로그인 화면(302)으로 이동합니다. 환경 변수를 바꾸면 새 배포가 필요합니다. 옛 배포의 Redeploy는 옛 커밋을 다시 빌드하므로 새 커밋을 푸시해 배포합니다.
- `/api/radio extract` 응답은 이벤트마다 `missing`(`location`, `radius_m`)을 포함합니다. 위치를 못 구했거나 수색 완료인데 반경이 없을 때 채워지며, 화면은 이 값으로 입력 칸을 띄웁니다.
- 수색 반경은 0 초과 3,000 m 이하입니다. 넘으면 `radius_m은 3000 m 이하여야 합니다`(수정 시) 또는 `반경은 0보다 크고 3000 m 이하여야 합니다.`로 거절합니다.
- 확인 강도는 수색 완료에만 작용합니다(대충 30% · 보통 50% · 꼼꼼히 80%). 흔적 발견과 진입 불가·위험 요소에는 쓰이지 않습니다.

### 음성 변환 확인 (`soniox_probe.py`)

녹음한 무전 문장을 Soniox 비동기 API로 변환해 출력 형식과 추출 결과를 점검하는 개발 도구이며, 운영 변환은 `/api/transcribe`(`app/radio_transcribe.py`)를 사용합니다.

```bash
export SONIOX_API_KEY="발급받은 키"
PYTHONPATH=backend python -m app.radio.soniox_probe data/raw/radio-record \
  --script data/samples/radio-record-script.tsv \
  --gazetteer data/samples/radio-gazetteer-example.json \
  --out data/processed/soniox-probe.json
```

- 녹음 파일은 `s01.m4a`처럼 `data/samples/radio-record-script.tsv`의 번호와 같은 이름으로 `data/raw/radio-record/`에 둡니다. `data/raw`와 `data/processed`는 저장소에 포함되지 않으므로 목소리 파일과 결과는 커밋되지 않습니다.
- API 키는 환경 변수로만 읽고 결과 파일에 남기지 않습니다. 녹음 파일의 SHA-256을 결과에 기록하며, 같은 `--out`으로 다시 실행했을 때 파일이 바뀌어 있으면 중단합니다.
- `--gazetteer`는 구역명 사전의 이름과 별칭을 Soniox 용어(`context.terms`)로 보냅니다. `--baseline`은 이전 결과와 달라진 문장만 보여 줍니다.
- 변환이 끝나면 Soniox에 올린 파일과 변환 결과를 지웁니다(`--keep`으로 유지).
- 네트워크 없이 문장만 점검: `PYTHONPATH=backend python -m app.radio.soniox_probe --analyze-text "여기서 북쪽 200 m 수색 완료"`

### 테스트

```bash
PYTHONPATH=backend python -m unittest discover -s backend/tests
```