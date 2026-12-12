"""무전 평가 6: 목표 위치 계산과 위치 오차 계산.

북쪽은 분석 격자(EPSG:32611)의 +y, 동쪽은 +x로 계산한다(서버 locate.py와 같은 규칙).
  python compute_location_error.py targets --last-seen 37.75873 -119.54936
  python compute_location_error.py error   --last-seen 37.75873 -119.54936 --reported reported.csv
reported.csv: 문항,위도,경도 (머리글 한 줄 포함, 문항은 radio-time-test-set.tsv의 번호)
"""
import argparse, csv, math, re, sys
from pyproj import Transformer

DIRS = {"북": (0, 1), "남": (0, -1), "동": (1, 0), "서": (-1, 0),
        "북동": (1, 1), "북서": (-1, 1), "남동": (1, -1), "남서": (-1, -1)}
to_xy = Transformer.from_crs("EPSG:4326", "EPSG:32611", always_xy=True)
to_ll = Transformer.from_crs("EPSG:32611", "EPSG:4326", always_xy=True)


def parse(text):
    m = re.fullmatch(r"(북동|북서|남동|남서|북|남|동|서)쪽\s*([\d.]+)\s*(km|m)", text.strip())
    if not m:
        raise ValueError(f"목표 위치를 읽을 수 없습니다: {text!r}")
    dx, dy = DIRS[m.group(1)]
    n = math.hypot(dx, dy)
    d = float(m.group(2)) * (1000 if m.group(3) == "km" else 1)
    return dx / n * d, dy / n * d


def targets(lat, lon, tsv):
    x0, y0 = to_xy.transform(lon, lat)
    out = {}
    with open(tsv, encoding="utf-8") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            dx, dy = parse(row["목표 위치(평가자용, 마지막 확인 지점 기준)"])
            lo, la = to_ll.transform(x0 + dx, y0 + dy)
            out[int(row["문항"])] = (la, lo, x0 + dx, y0 + dy)
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=["targets", "error"])
    p.add_argument("--last-seen", nargs=2, type=float, required=True, metavar=("LAT", "LON"))
    p.add_argument("--tsv", default="radio-time-test-set.tsv")
    p.add_argument("--reported")
    a = p.parse_args()
    t = targets(a.last_seen[0], a.last_seen[1], a.tsv)
    if a.mode == "targets":
        print("문항,목표위도,목표경도")
        for k, (la, lo, _, _) in sorted(t.items()):
            print(f"{k},{la:.6f},{lo:.6f}")
        return
    if not a.reported:
        sys.exit("--reported 파일이 필요합니다")
    print("문항,위치오차_m")
    with open(a.reported, encoding="utf-8-sig") as f:
        for row in csv.reader(f):
            if not row or not row[0].strip().isdigit():
                continue
            k, la, lo = int(row[0]), float(row[1]), float(row[2])
            x, y = to_xy.transform(lo, la)
            print(f"{k},{math.hypot(x - t[k][2], y - t[k][3]):.1f}")


main()
