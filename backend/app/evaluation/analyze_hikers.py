# 요세미티 실종 데이터 중 등산객 유형으로 분류된 데이터 분석

# 등산객 실종사건 133건 중 일대다 연결, IPP 유형 불명 사건을 제외하면
# 최종 131건

from collections import Counter

from analyze_yosar import (
    load_geojson,
    get_case_key,
    is_missing,
    count_cases,
    print_distribution,
    analyze_case_matching,
    analyze_age,
    analyze_coordinates,
    analyze_time_fields,
    analyze_missing_values,
)


# 1. Analyze additional numeric fields
def analyze_numeric_field(features, field):
    values = []

    for feature in features:
        value = feature["properties"].get(field)

        if not is_missing(value):
            values.append(float(value))

    print(f"\n[{field}]")

    if not values:
        print("No available values")
        return

    print(f"Available: {len(values)}")
    print(f"Minimum: {min(values):.4f}")
    print(f"Maximum: {max(values):.4f}")
    print(f"Zero values: {sum(v == 0 for v in values)}")
    print(f"Negative values: {sum(v < 0 for v in values)}")


# 2. Check SARNumber consistency
def analyze_sar_consistency(missing, located):
    located_by_key = {}

    for feature in located:
        key = get_case_key(feature)
        located_by_key.setdefault(key, []).append(feature)

    matched = 0
    mismatched = 0
    unavailable = 0

    for feature in missing:
        key = get_case_key(feature)
        sar = feature["properties"].get("SARNumber")

        for found in located_by_key.get(key, []):
            found_sar = found["properties"].get("SARNumber")

            if is_missing(sar) or is_missing(found_sar):
                unavailable += 1
            elif sar == found_sar:
                matched += 1
            else:
                mismatched += 1

    print("\n========== SAR NUMBER CHECK ==========")
    print(f"Matching pairs: {matched}")
    print(f"Mismatching pairs: {mismatched}")
    print(f"Unavailable pairs: {unavailable}")


# 3. Analyze preliminary eligibility
def analyze_eligibility(missing, located):
    missing_counts = count_cases(missing)
    located_counts = count_cases(located)

    one_to_one = [
        feature
        for feature in missing
        if missing_counts[get_case_key(feature)] == 1
        and located_counts[get_case_key(feature)] == 1
    ]

    known_ipp = [
        feature
        for feature in one_to_one
        if feature["properties"].get("IPPType") in ("PLS", "LKP")
    ]

    solo = [
        feature
        for feature in known_ipp
        if feature["properties"].get("NumberofSu") == 1
        and feature["properties"].get("GroupDynam") == "Solo Subject"
    ]

    print("\n========== PRELIMINARY ELIGIBILITY ==========")
    print(f"All hiker cases: {len(missing)}")
    print(f"One-to-one cases: {len(one_to_one)}")
    print(f"One-to-one with known IPP: {len(known_ipp)}")
    print(f"Solo cases within above group: {len(solo)}")
    print(f"Other cases within above group: {len(known_ipp) - len(solo)}")

    print("\n--- Candidate IPP bounds ---")
    analyze_coordinates(known_ipp, "CANDIDATE IPP")


# 4. Main
def main():
    missing = load_geojson("missing.geojson")
    located = load_geojson("located.geojson")

    # Select hiker cases from the Missing layer.
    hiker_missing = [
        feature
        for feature in missing
        if feature["properties"].get("SubjectCat") == "Hiker"
    ]

    hiker_keys = {
        get_case_key(feature)
        for feature in hiker_missing
        if get_case_key(feature) is not None
    }

    # Select corresponding Located records.
    hiker_located = [
        feature
        for feature in located
        if get_case_key(feature) in hiker_keys
    ]

    print("========== HIKER DATA ANALYSIS ==========")

    analyze_case_matching(hiker_missing, hiker_located)
    analyze_sar_consistency(hiker_missing, hiker_located)

    print("\n========== HIKER DISTRIBUTIONS ==========")

    categorical_fields = [
        "IncidYear",
        "SubSex",
        "NumberofSu",
        "GroupDynam",
        "IPPType",
        "IPPClassif",
        "IncidType",
        "LostPerson",
        "Motorized_",
        "SubjMedInj",
    ]

    for field in categorical_fields:
        print_distribution(hiker_missing, field)

    analyze_age(hiker_missing)

    analyze_coordinates(hiker_missing, "HIKER IPP")
    analyze_coordinates(hiker_located, "HIKER FOUND")

    analyze_time_fields(hiker_missing)

    print("\n========== NUMERIC FIELD CHECK ==========")

    numeric_fields = [
        "SubAge",
        "Georef_Unc",
        "TotalTimeM",
        "TotalSearc",
    ]

    for field in numeric_fields:
        analyze_numeric_field(hiker_missing, field)

    print("\n--- Located georeferencing uncertainty ---")
    analyze_numeric_field(hiker_located, "Georef_Unc")

    analyze_missing_values(hiker_missing)

    analyze_eligibility(hiker_missing, hiker_located)

    print("\n========== HIKER ANALYSIS COMPLETE ==========")


if __name__ == "__main__":
    main()
