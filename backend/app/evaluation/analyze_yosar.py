# 요세미티 실종 데이터 분석
# 전체 고유 사건: 213건 -> 등산객 유형: 133건
# 일대일 연결 사건: 209건
# 일대다 연결 사건: 4건

# IPP 유형 분석
# PLS (point last seen): 155건
# LKP (last known position): 56건
# Unknown: 2건

import json
import math
from collections import Counter
from pathlib import Path
from statistics import mean, median


# 1. Project paths
PROJECT_ROOT = Path(__file__).resolve().parents[3]

DATA_DIR = (
    PROJECT_ROOT / "data" / "raw" / "yosemite" / "incidents"
)


# 2. Load GeoJSON
def load_geojson(filename):
    path = DATA_DIR / filename

    with path.open("r", encoding="utf-8") as file:
        data = json.load(file)

    return data["features"]


# 3. Check missing values
def is_missing(value):
    if value is None:
        return True

    if isinstance(value, str):
        return value.strip() == ""

    if isinstance(value, float):
        return not math.isfinite(value)

    return False


# 4. Extract case key
def get_case_key(feature):
    props = feature["properties"]

    year = props.get("IncidYear")
    number = props.get("CaseNumber")

    if is_missing(year) or is_missing(number):
        return None

    return year, number


# 5. Count unique cases
def count_cases(features):
    return Counter(
        key
        for feature in features
        if (key := get_case_key(feature)) is not None
    )


# 6. Print categorical distributions
def print_distribution(features, field):
    values = []

    for feature in features:
        value = feature["properties"].get(field)

        if is_missing(value):
            value = "(Missing)"
        else:
            value = str(value).strip()

        values.append(value)

    counts = Counter(values)

    print(f"\n[{field}]")

    for value, count in counts.most_common():
        percentage = count / len(features) * 100

        print(
            f"{value}: {count} ({percentage:.2f}%)"
        )


# 7. Analyze missing values
def analyze_missing_values(features):
    fields = sorted({
        field
        for feature in features
        for field in feature["properties"]
    })

    print("\n========== MISSING VALUES ==========")

    for field in fields:
        count = sum(
            is_missing(feature["properties"].get(field))
            for feature in features
        )

        percentage = count / len(features) * 100

        print(
            f"{field:15s}: "
            f"{count:3d}/{len(features)} "
            f"({percentage:6.2f}%)"
        )


# 8. Analyze case matching
def analyze_case_matching(missing, located):
    missing_counts = count_cases(missing)
    located_counts = count_cases(located)

    missing_keys = set(missing_counts)
    located_keys = set(located_counts)

    common_keys = missing_keys & located_keys

    one_to_one = 0
    one_to_many = 0
    many_to_one = 0
    many_to_many = 0

    for key in common_keys:
        m = missing_counts[key]
        l = located_counts[key]

        if m == 1 and l == 1:
            one_to_one += 1
        elif m == 1 and l > 1:
            one_to_many += 1
        elif m > 1 and l == 1:
            many_to_one += 1
        else:
            many_to_many += 1

    print("\n========== CASE MATCHING ==========")

    print(f"Missing records: {len(missing)}")
    print(f"Located records: {len(located)}")

    print(f"Unique Missing cases: {len(missing_keys)}")
    print(f"Unique Located cases: {len(located_keys)}")
    print(f"Matched cases: {len(common_keys)}")

    print(f"Missing only: {len(missing_keys - located_keys)}")
    print(f"Located only: {len(located_keys - missing_keys)}")

    print(
        f"Missing records without key: "
        f"{len(missing) - sum(missing_counts.values())}"
    )
    print(
        f"Located records without key: "
        f"{len(located) - sum(located_counts.values())}"
    )

    print(f"One-to-one: {one_to_one}")
    print(f"One-to-many: {one_to_many}")
    print(f"Many-to-one: {many_to_one}")
    print(f"Many-to-many: {many_to_many}")


# 9. Analyze age
def analyze_age(features):
    ages = []
    invalid = 0

    for feature in features:
        value = feature["properties"].get("SubAge")

        if is_missing(value):
            continue

        try:
            age = float(value)
        except (TypeError, ValueError):
            invalid += 1
            continue

        if math.isfinite(age) and 0 <= age <= 120:
            ages.append(age)
        else:
            invalid += 1

    print("\n========== AGE STATISTICS ==========")

    print(f"Valid age records: {len(ages)}")
    print(f"Invalid age records: {invalid}")

    if ages:
        print(f"Minimum: {min(ages):.2f}")
        print(f"Maximum: {max(ages):.2f}")
        print(f"Mean: {mean(ages):.2f}")
        print(f"Median: {median(ages):.2f}")


# 10. Analyze coordinates
def analyze_coordinates(features, layer_name):
    longitudes = []
    latitudes = []
    invalid = 0

    for feature in features:
        geometry = feature.get("geometry")

        if not geometry or geometry.get("type") != "Point":
            invalid += 1
            continue

        coords = geometry.get("coordinates")

        if not isinstance(coords, list) or len(coords) < 2:
            invalid += 1
            continue

        lon, lat = coords[:2]

        if (
            isinstance(lon, (int, float))
            and isinstance(lat, (int, float))
            and -180 <= lon <= 180
            and -90 <= lat <= 90
        ):
            longitudes.append(lon)
            latitudes.append(lat)
        else:
            invalid += 1

    print(f"\n========== {layer_name} COORDINATES ==========")

    print(f"Valid coordinates: {len(latitudes)}")
    print(f"Invalid coordinates: {invalid}")

    if latitudes:
        print(
            f"Latitude range: "
            f"{min(latitudes):.6f} ~ {max(latitudes):.6f}"
        )
        print(
            f"Longitude range: "
            f"{min(longitudes):.6f} ~ {max(longitudes):.6f}"
        )


# 11. Analyze time field availability
def analyze_time_fields(features):
    fields = [
        "DateTimeLa",
        "DateTimeIn",
        "DateTimeSu",
        "DateTIme_1",
        "TotalTimeM",
        "TotalSearc",
    ]

    print("\n========== TIME DATA AVAILABILITY ==========")

    for field in fields:
        available = sum(
            not is_missing(feature["properties"].get(field))
            for feature in features
        )

        percentage = available / len(features) * 100

        print(
            f"{field:15s}: "
            f"{available:3d}/{len(features)} "
            f"({percentage:.2f}%)"
        )


# 12. Main
def main():
    missing = load_geojson("missing.geojson")
    located = load_geojson("located.geojson")

    print("========== YOSAR DATA ANALYSIS ==========")

    analyze_case_matching(missing, located)

    print("\n========== MISSING LAYER DISTRIBUTIONS ==========")

    categorical_fields = [
        "IncidYear",
        "SubjectCat",
        "SubSex",
        "NumberofSu",
        "GroupDynam",
        "IPPType",
        "IPPClassif",
        "IncidType",
        "LostPerson",
        "Motorized_",
    ]

    for field in categorical_fields:
        print_distribution(missing, field)

    analyze_age(missing)

    analyze_coordinates(missing, "MISSING")
    analyze_coordinates(located, "LOCATED")

    analyze_time_fields(missing)

    print("\n--- Missing layer ---")
    analyze_missing_values(missing)

    print("\n--- Located layer ---")
    analyze_missing_values(located)

    print("\n========== ANALYSIS COMPLETE ==========")


if __name__ == "__main__":
    main()
