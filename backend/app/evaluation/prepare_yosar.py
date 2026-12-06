# 요세미티 실종사건 데이터에서
# 모델 입력용 데이터와 성능 평가용 데이터를 분리하여 생성

import csv
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

from analyze_yosar import (
    load_geojson,
    get_case_key,
    is_missing,
)


# 1. Project paths
PROJECT_ROOT = Path(__file__).resolve().parents[3]

INPUT_DIR = (
    PROJECT_ROOT / "data" / "processed"
    / "yosemite" / "incidents"
)

EVALUATION_DIR = (
    PROJECT_ROOT / "data" / "evaluation" / "yosemite"
)

COHORT_VERSION = "hiker-candidate-v1"


# 2. Extract and validate coordinates
def get_coordinates(feature):
    geometry = feature.get("geometry")

    if not geometry or geometry.get("type") != "Point":
        return None

    coords = geometry.get("coordinates")

    if not isinstance(coords, list) or len(coords) < 2:
        return None

    lon, lat = coords[:2]

    if not isinstance(lon, (int, float)):
        return None

    if not isinstance(lat, (int, float)):
        return None

    if not math.isfinite(lon) or not math.isfinite(lat):
        return None

    if not (-180 <= lon <= 180 and -90 <= lat <= 90):
        return None

    return lon, lat


# 3. Group records by case key
def group_by_case(features):
    groups = defaultdict(list)

    for feature in features:
        key = get_case_key(feature)

        if key is not None:
            groups[key].append(feature)

    return groups


# 4. Generate a consistent case ID
def make_case_id(key):
    year, number = key
    return f"YOSAR-{int(year)}-{int(number):04d}"


# 5. Save CSV
def save_csv(path, rows, fields):
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open(
        "w", encoding="utf-8", newline=""
    ) as file:
        writer = csv.DictWriter(
            file, fieldnames=fields
        )

        writer.writeheader()
        writer.writerows(rows)


# 6. Prepare candidate cases
def prepare_cases(missing, located):
    missing_groups = group_by_case(missing)
    located_groups = group_by_case(located)

    input_rows = []
    truth_rows = []
    excluded = Counter()

    for key in sorted(missing_groups):
        missing_records = missing_groups[key]

        # Select hiker cases only.
        hikers = [
            feature for feature in missing_records
            if feature["properties"].get("SubjectCat")
            == "Hiker"
        ]

        if not hikers:
            excluded["non_hiker"] += 1
            continue

        # Require a unique IPP record.
        if len(missing_records) != 1:
            excluded["multiple_ipp"] += 1
            continue

        # Require a unique found record.
        found_records = located_groups.get(key, [])

        if len(found_records) == 0:
            excluded["no_found_record"] += 1
            continue

        if len(found_records) != 1:
            excluded["multiple_found_records"] += 1
            continue

        ipp = missing_records[0]
        found = found_records[0]

        ipp_props = ipp["properties"]
        found_props = found["properties"]

        # Validate SARNumber consistency.
        ipp_sar = ipp_props.get("SARNumber")
        found_sar = found_props.get("SARNumber")

        if (
            is_missing(ipp_sar)
            or is_missing(found_sar)
            or ipp_sar != found_sar
        ):
            excluded["sar_number_mismatch"] += 1
            continue

        # Validate IPP type.
        ipp_type = ipp_props.get("IPPType")

        if ipp_type not in ("PLS", "LKP"):
            excluded["unknown_ipp_type"] += 1
            continue

        # Validate coordinates.
        ipp_coords = get_coordinates(ipp)
        found_coords = get_coordinates(found)

        if ipp_coords is None:
            excluded["invalid_ipp_coordinates"] += 1
            continue

        if found_coords is None:
            excluded["invalid_found_coordinates"] += 1
            continue

        case_id = make_case_id(key)

        ipp_lon, ipp_lat = ipp_coords
        found_lon, found_lat = found_coords

        # Input data: no found-location information.
        input_rows.append({
            "case_id": case_id,
            "incident_year": int(key[0]),
            "ipp_lon": ipp_lon,
            "ipp_lat": ipp_lat,
            "ipp_type": ipp_type,
            "ipp_classification": ipp_props.get(
                "IPPClassif"
            ),
            "subject_category": "Hiker",
            "number_of_subjects": ipp_props.get(
                "NumberofSu"
            ),
        })

        # Ground truth: evaluation only.
        truth_rows.append({
            "case_id": case_id,
            "found_lon": found_lon,
            "found_lat": found_lat,
            "found_georef_unc_raw": found_props.get(
                "Georef_Unc"
            ),
        })

    excluded["missing_case_key_records"] = sum(
        get_case_key(feature) is None
        for feature in missing
    )

    return input_rows, truth_rows, excluded


# 7. Main
def main():
    missing = load_geojson("missing.geojson")
    located = load_geojson("located.geojson")

    input_rows, truth_rows, excluded = prepare_cases(
        missing, located
    )

    # Validate the one-to-one output relationship.
    input_ids = [row["case_id"] for row in input_rows]
    truth_ids = [row["case_id"] for row in truth_rows]

    if not input_rows:
        raise RuntimeError("No candidate cases")

    if input_ids != truth_ids:
        raise RuntimeError("Input and truth IDs differ")

    if len(set(input_ids)) != len(input_ids):
        raise RuntimeError("Duplicate case IDs")

    input_path = INPUT_DIR / "cases_input.csv"
    truth_path = EVALUATION_DIR / "cases_ground_truth.csv"

    save_csv(
        input_path,
        input_rows,
        list(input_rows[0].keys()),
    )

    save_csv(
        truth_path,
        truth_rows,
        list(truth_rows[0].keys()),
    )

    solo_count = sum(
        row["number_of_subjects"] == 1
        for row in input_rows
    )

    summary = {
        "cohort_version": COHORT_VERSION,
        "status": "preliminary_candidate",
        "coordinate_system": "EPSG:4326",
        "total_missing_records": len(missing),
        "total_located_records": len(located),
        "candidate_cases": len(input_rows),
        "solo_cases": solo_count,
        "other_cases": len(input_rows) - solo_count,
        "exclusions": dict(excluded),
        "unresolved_fields": [
            "Georef_Unc",
            "Motorized_",
            "SubAge",
            "TotalTimeM",
            "TotalSearc",
        ],
        "split_status": "not_assigned",
    }

    summary_path = EVALUATION_DIR / "cohort_summary.json"

    with summary_path.open(
        "w", encoding="utf-8"
    ) as file:
        json.dump(
            summary, file,
            ensure_ascii=False,
            indent=2,
        )

    print("========== YOSAR CASE PREPARATION ==========")

    print(f"Total Missing records: {len(missing)}")
    print(f"Total Located records: {len(located)}")
    print(f"Candidate cases: {len(input_rows)}")
    print(f"Solo cases: {solo_count}")
    print(f"Other cases: {len(input_rows) - solo_count}")

    print("\n========== EXCLUSIONS ==========")

    for reason, count in sorted(excluded.items()):
        print(f"{reason}: {count}")

    print("\n========== INPUT IPP BOUNDS ==========")

    print(
        f"Latitude: "
        f"{min(r['ipp_lat'] for r in input_rows):.6f} ~ "
        f"{max(r['ipp_lat'] for r in input_rows):.6f}"
    )

    print(
        f"Longitude: "
        f"{min(r['ipp_lon'] for r in input_rows):.6f} ~ "
        f"{max(r['ipp_lon'] for r in input_rows):.6f}"
    )

    print("\n========== SAVED FILES ==========")

    print(f"Input: {input_path}")
    print(f"Ground truth: {truth_path}")
    print(f"Summary: {summary_path}")

    print("\n========== PREPARATION COMPLETE ==========")


if __name__ == "__main__":
    main()
