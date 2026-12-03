# YOSAR API 접속
# Missing, Located 데이터 다운로드
# 필요한 속성만 선택
# 좌표계를 EPSG:4326으로 변환하여 저장
# 데이터 개수 검증
# 다운로드 메타데이터 저장

import json
import hashlib
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen


# 1. Project paths
PROJECT_ROOT = Path(__file__).resolve().parents[3]

OUTPUT_DIR = (
    PROJECT_ROOT / "data" / "raw" / "yosemite" / "incidents"
)

BASE_URL = (
    "https://services5.arcgis.com/"
    "ZY2TU3F6m1lSbSrn/ArcGIS/rest/services/"
    "YOSAR_MissingPersonData_v1/FeatureServer"
)

LAYERS = {
    "missing": 1,
    "located": 0,
}


# 2. Selected attributes
# Explicitly exclude names and free-text notes.
FIELDS = [
    "OBJECTID_1",
    "IncidYear",
    "CaseNumber",
    "SARNumber",
    "Georef_Unc",
    "Type",
    "Lat",
    "Long",
    "Extent",
    "SubjectCat",
    "SubAge",
    "SubSex",
    "NumberofSu",
    "GroupDynam",
    "IPPType",
    "IPPClassif",
    "IncidType",
    "IncidContr",
    "IncidOutco",
    "Scenario",
    "SubjMedInj",
    "LostPerson",
    "Motorized_",
    "EcoRegionD",
    "EcoRegio_1",
    "IPP_GR_Loc",
    "IPP_GR_Typ",
    "IPP_GR_Pat",
    "FindFeatur",
    "Found_GR_L",
    "Found_GR_T",
    "Found_GR_P",
    "Distance",
    "DateTimeLa",
    "DateTimeIn",
    "DateTimeSu",
    "DateTIme_1",
    "TotalTimeM",
    "TotalSearc",
]


# 3. Request JSON from the ArcGIS API
def request_json(url, params):
    request_url = f"{url}?{urlencode(params)}"

    with urlopen(request_url, timeout=120) as response:
        data = json.load(response)

    if "error" in data:
        raise RuntimeError(data["error"])

    return data


# 4. Download one layer
def download_layer(layer_id):
    url = f"{BASE_URL}/{layer_id}/query"

    # Retrieve all object IDs first.
    id_data = request_json(
        url,
        {
            "where": "1=1",
            "returnIdsOnly": "true",
            "f": "json",
        },
    )

    object_ids = sorted(id_data.get("objectIds") or [])

    if not object_ids:
        raise RuntimeError(f"No records in layer {layer_id}")

    features = []
    batch_size = 100

    # Download records in batches.
    for start in range(0, len(object_ids), batch_size):
        batch = object_ids[start:start + batch_size]

        data = request_json(
            url,
            {
                "objectIds": ",".join(map(str, batch)),
                "outFields": ",".join(FIELDS),
                "returnGeometry": "true",
                "outSR": 4326,
                "f": "geojson",
            },
        )

        features.extend(data["features"])

    # Validate downloaded records.
    received_ids = [
        feature["properties"]["OBJECTID_1"]
        for feature in features
    ]

    if sorted(received_ids) != object_ids:
        raise RuntimeError(
            f"Layer {layer_id}: downloaded IDs do not match"
        )

    return {
        "type": "FeatureCollection",
        "features": features,
    }


# 5. Save JSON
def save_json(data, path):
    with path.open("w", encoding="utf-8") as file:
        json.dump(
            data,
            file,
            ensure_ascii=False,
            indent=2,
        )


# 6. Main
def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    metadata = {
        "source": BASE_URL,
        "downloaded_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "license": "CC BY-NC-SA 4.0",
        "source_crs": "EPSG:3857",
        "output_crs": "EPSG:4326",
        "selected_fields": FIELDS,
        "layers": {},
    }

    print("========== YOSAR DOWNLOAD ==========")

    for name, layer_id in LAYERS.items():
        print(f"\nDownloading {name} layer...")

        data = download_layer(layer_id)

        output_path = OUTPUT_DIR / f"{name}.geojson"
        save_json(data, output_path)

        count = len(data["features"])

        metadata["layers"][name] = {
            "layer_id": layer_id,
            "record_count": count,
            "filename": output_path.name,
            "sha256": hashlib.sha256(
                output_path.read_bytes()
            ).hexdigest(),
        }

        print(f"Records: {count}")
        print(f"Saved: {output_path}")

    metadata_path = OUTPUT_DIR / "metadata.json"
    save_json(metadata, metadata_path)

    print("\n========== DOWNLOAD COMPLETE ==========")
    print(f"Metadata: {metadata_path}")


if __name__ == "__main__":
    main()
