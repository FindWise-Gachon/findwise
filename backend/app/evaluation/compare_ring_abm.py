"""Run the ISRID ring baseline on the Yosemite ABM experiment cases and score both against found points.

Found points are evaluation truth: they are read only for scoring, never as ring inputs.
Outputs derive from found points, so write them under data/evaluation/ (git-ignored).

    PYTHONPATH=backend python -m app.evaluation.compare_ring_abm --abm-zip <full.zip> --output data/evaluation/yosemite/ring-vs-abm
"""
import argparse
import csv
import hashlib
import io
import json
import math
import os
import subprocess
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from pyproj import Transformer

from app.ring_model import DEFAULT_PROFILES, MODEL_VERSION, load_profile, read_distances, read_grid, ring_probability

AREAS = (0.1, 0.5, 1, 5, 10, 25)
RADII = (100, 250, 500, 1000)
BIN_SIZES = (100, 250)
HEADLINE_HOURS = (1, 3, 6, 12, 24)
COHORTS = ("all", "found_in_grid", "paper_compatible")
POLICY = {
    "bins": "global projected bins, full nominal bin area (same as the ABM experiment)",
    "recall_at": "fractional ties; zero-mass bins are never searched (ABM experiment policy)",
    "recall_zl_at / area_to_find": "fractional ties; zero-mass bins are searched last in random order",
    "cohort all": "found points outside the grid count as recall 0",
}


def bin_layout(grid, size):
    """Bins that overlap the grid: (first x bin, first y bin, bins across, bins down)."""
    west, north, cell, rows, columns = grid
    x0, x1 = math.floor((west + cell / 2) / size), math.floor((west + (columns - 0.5) * cell) / size)
    y0, y1 = math.floor((north - (rows - 0.5) * cell) / size), math.floor((north - cell / 2) / size)
    return x0, y0, x1 - x0 + 1, y1 - y0 + 1


def map_metrics(ix, mass, grid, found, found_in_grid):
    """Score one probability map (cell indices + masses summing to 1) against a found point.

    One function for both models: the ring passes every cell, the ABM its occupied cells.
    """
    west, north, cell, rows, columns = grid
    x = west + (ix % columns + 0.5) * cell
    y = north - (ix // columns + 0.5) * cell
    dist = np.hypot(x - found[0], y - found[1])
    out = {"expected_distance_m": float(mass @ dist)}
    for r in RADII:
        out[f"mass_within_{r}m"] = float(mass[dist <= r].sum())
    for size in BIN_SIZES:
        x0, y0, across, down = bin_layout(grid, size)
        key = (np.floor(y / size).astype(np.int64) - y0) * across + np.floor(x / size).astype(np.int64) - x0
        # Rounding turns float noise in sums of equal cells (uniform ring annuli) into exact ties.
        bins = np.round(np.bincount(key, weights=mass, minlength=across * down), 12)
        p, area = f"bin_{size}m_", size**2 / 1e6
        out[p + "occupied_bins"] = int((bins > 0).sum())
        if not found_in_grid:
            names = ["found_probability", "required_area_km2", "area_to_find_km2", "rank_higher", "rank_tied"]
            names += [f"{kind}_at_{a:g}km2" for kind in ("recall", "recall_zl") for a in AREAS]
            out.update({p + name: None for name in names})
            continue
        c = float(bins[(math.floor(found[1] / size) - y0) * across + math.floor(found[0] / size) - x0])
        higher, tied = int((bins > c).sum()), int((bins == c).sum())
        out.update({
            p + "found_probability": c,
            p + "required_area_km2": (higher + tied) * area if c else None,
            p + "area_to_find_km2": (higher + (tied + 1) / 2) * area,
            p + "rank_higher": higher,
            p + "rank_tied": tied,
        })
        for a in AREAS:
            share = float(np.clip((math.floor(a / area + 1e-9) - higher) / tied, 0, 1))
            out[p + f"recall_at_{a:g}km2"] = share if c else 0.0
            out[p + f"recall_zl_at_{a:g}km2"] = share
    return out


def load_case(archive, folder):
    """Read one ABM run folder from the zip without extracting it."""
    def read_json(name):
        return json.loads(archive.read(folder + name))

    grid_doc, signature = read_json("grid.json"), read_json("manifest.json")["signature"]
    assessment = read_json("statistics.json")["assessment"]
    project = Transformer.from_crs("EPSG:4326", grid_doc["crs"], always_xy=True).transform
    with np.load(io.BytesIO(archive.read(folder + "probability_map.npz")), allow_pickle=False) as z:
        frames = {k: z[k] for k in ("requested_hours", "frame_offsets", "cell_indices", "counts")}
        frames["num_agents"] = int(z["num_agents"])
    return {
        "case_id": folder.split("/")[-3],
        "run_id": folder.split("/")[-2],
        "grid_doc": grid_doc,
        "grid": read_grid(grid_doc),
        "ipp": project(float(signature["input"]["ipp_lon"]), float(signature["input"]["ipp_lat"])),
        "found": project(float(signature["truth"]["found_lon"]), float(signature["truth"]["found_lat"])),
        "found_in_grid": assessment["found_xy"] is not None,
        "paper_compatible": bool(assessment["paper_compatible"]),
        "frames": frames,
    }


def abm_frame(frames, j):
    a, b = frames["frame_offsets"][j:j + 2]
    return frames["cell_indices"][a:b], frames["counts"][a:b] / frames["num_agents"]


def check_reference(archive, folder, rows):
    """Recomputed ABM metrics must equal the ones shipped with the experiment."""
    text = archive.read(folder + "metrics/frame_metrics.csv").decode("utf-8-sig")
    reference = {float(r["hour"]): r for r in csv.DictReader(io.StringIO(text))}
    problems = []
    for row in rows:
        ref = reference[row["hour"]]
        for name, value in row.items():
            if name not in ref or name in ("case_id", "run_id", "hour", "paper_compatible", "found_in_grid"):
                continue
            want = float(ref[name]) if ref[name] != "" else None
            if (value is None) != (want is None) or (value is not None and not math.isclose(value, want, rel_tol=1e-9, abs_tol=1e-9)):
                problems.append(f"{row['case_id']} h{row['hour']:g} {name}: {value} != {want}")
    return problems


def run_case(job):
    zip_path, folder, subject_type, distances = job
    with zipfile.ZipFile(zip_path) as archive:
        case = load_case(archive, folder)
        base = {k: case[k] for k in ("case_id", "run_id", "paper_compatible", "found_in_grid")}
        probability, in_grid_mass = ring_probability(case["grid_doc"], case["ipp"], distances)
        ring = dict(base, model_version=MODEL_VERSION, subject_type=subject_type, in_grid_mass=in_grid_mass,
                    **map_metrics(np.arange(probability.size), probability.ravel(), case["grid"], case["found"], case["found_in_grid"]))
        abm = [dict(base, hour=float(hour), **map_metrics(*abm_frame(case["frames"], j), case["grid"], case["found"], case["found_in_grid"]))
               for j, hour in enumerate(case["frames"]["requested_hours"])]
        return ring, abm, check_reference(archive, folder, abm)


def lower_is_better(metric):
    return "distance" in metric or "area_to" in metric or "required_area" in metric


def cohort_values(rows, cohort, metric):
    """Metric values for a cohort. In 'all', an out-of-grid found point is a miss (recall 0)."""
    values = {}
    for r in rows:
        if cohort != "all" and not r[cohort]:
            continue
        v = r[metric]
        if v is None and cohort == "all" and "recall" in metric and not r["found_in_grid"]:
            v = 0.0
        values[r["case_id"]] = v
    return values


def metric_names(row):
    return [k for k, v in row.items() if k not in ("case_id", "run_id", "paper_compatible", "found_in_grid", "hour", "model_version", "subject_type")]


def aggregate(ring, abm):
    hours = sorted({r["hour"] for r in abm})
    groups = [("ring", None, ring)] + [("abm", h, [r for r in abm if r["hour"] == h]) for h in hours]
    summary, paired = [], []
    for model, hour, rows in groups:
        for cohort in COHORTS:
            for metric in metric_names(rows[0]):
                values = cohort_values(rows, cohort, metric)
                valid = [v for v in values.values() if v is not None]
                if valid:
                    summary.append(dict(model=model, hour=hour, cohort=cohort, metric=metric, cases_total=len(values), cases_valid=len(valid),
                                        mean=float(np.mean(valid)), median=float(np.median(valid)), std=float(np.std(valid)),
                                        minimum=float(min(valid)), maximum=float(max(valid))))
    from scipy.stats import wilcoxon
    for _, hour, rows in groups[1:]:
        for cohort in COHORTS:
            for metric in metric_names(rows[0]):
                if metric not in ring[0] or metric.endswith(("occupied_bins", "rank_higher", "rank_tied")):
                    continue
                a, b = cohort_values(ring, cohort, metric), cohort_values(rows, cohort, metric)
                d = np.array([a[c] - b[c] for c in a if a[c] is not None and b.get(c) is not None])
                if not len(d):
                    continue
                gain = -d if lower_is_better(metric) else d
                p_value = float(wilcoxon(d).pvalue) if np.any(d) else None  # undefined when every difference is zero
                paired.append(dict(hour=hour, cohort=cohort, metric=metric, pairs=len(d), mean_ring_minus_abm=float(d.mean()),
                                   median_ring_minus_abm=float(np.median(d)), ring_better=int((gain > 0).sum()), tie=int((gain == 0).sum()),
                                   abm_better=int((gain < 0).sum()), wilcoxon_p=p_value))
    return summary, paired


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def write_summary(path, summary, ring):
    lookup = {(s["model"], s["hour"], s["cohort"], s["metric"]): s for s in summary}
    table = [
        ("Recall at 1 km² (250 m bins, zeros searched last), mean", "bin_250m_recall_zl_at_1km2", "mean", "{:.1%}"),
        ("Recall at 5 km² (250 m bins, zeros searched last), mean", "bin_250m_recall_zl_at_5km2", "mean", "{:.1%}"),
        ("Recall at 25 km² (250 m bins, zeros searched last), mean", "bin_250m_recall_zl_at_25km2", "mean", "{:.1%}"),
        ("Recall at 5 km² (250 m bins, zeros never searched), mean", "bin_250m_recall_at_5km2", "mean", "{:.1%}"),
        ("Recall at 25 km² (250 m bins, zeros never searched), mean", "bin_250m_recall_at_25km2", "mean", "{:.1%}"),
        ("Area searched before the find (km², 250 m bins), median", "bin_250m_area_to_find_km2", "median", "{:.2f}"),
        ("Probability mass within 1 km of the find, mean", "mass_within_1000m", "mean", "{:.1%}"),
        ("Expected distance to the find (m), median", "expected_distance_m", "median", "{:,.0f}"),
    ]
    lines = ["# Ring baseline vs ABM, Yosemite", "",
             f"Ring model `{ring[0]['model_version']}`, profile `{ring[0]['subject_type']}`. The ring has no time dimension, so one ring map is compared with every ABM hour.",
             f"Ring mass inside the 20 km grid before renormalising: mean {np.mean([r['in_grid_mass'] for r in ring]):.3f}.", ""]
    for cohort in COHORTS:
        n = lookup[("ring", None, cohort, "expected_distance_m")]["cases_total"]
        lines += [f"## Cohort `{cohort}` ({n} cases)", "", "| Metric | Ring | " + " | ".join(f"ABM {h}h" for h in HEADLINE_HOURS) + " |",
                  "|---|" + "---:|" * (1 + len(HEADLINE_HOURS))]
        for label, metric, stat, fmt in table:
            cells = [lookup.get((m, h, cohort, metric)) for m, h in [("ring", None)] + [("abm", float(h)) for h in HEADLINE_HOURS]]
            lines.append(f"| {label} | " + " | ".join(fmt.format(c[stat]) if c else "n/a" for c in cells) + " |")
        lines.append("")
    lines += ["In `all`, a found point outside the grid counts as recall 0; area to find is undefined for those cases and they are left out of that row.",
              "Sources: `comparison_aggregate.csv`, `paired_comparison.csv`, `ring_case_metrics.csv`, `abm_frame_metrics.csv`.", ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def write_figures(folder, ring, abm, zip_path, folders, distances):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import LogNorm

    plt.rcParams.update({"axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.color": "#e6e6e6",
                         "grid.linewidth": 0.6, "axes.axisbelow": True, "lines.linewidth": 2, "savefig.dpi": 160, "savefig.bbox": "tight",
                         "figure.constrained_layout.use": True})
    ring_color, abm_color = "#f47230", "#257de0"
    hour_colors = dict(zip(HEADLINE_HOURS, plt.cm.Blues(np.linspace(0.35, 1.0, len(HEADLINE_HOURS)))))
    hours = sorted({r["hour"] for r in abm})
    by_hour = {h: {r["case_id"]: r for r in abm if r["hour"] == h} for h in hours}
    folder.mkdir(exist_ok=True)

    def mean_of(rows, cohort, metric, stat=np.mean):
        return float(stat([v for v in cohort_values(rows, cohort, metric).values() if v is not None]))

    # 1. Share of cases found as the searched area grows.
    k = np.unique(np.round(np.logspace(0, math.log10(6400), 160)).astype(int))
    def curve(rows):
        return np.mean([np.clip((k - r["bin_250m_rank_higher"]) / r["bin_250m_rank_tied"], 0, 1) for r in rows], axis=0)
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), sharey=True)
    for ax, cohort in zip(axes, ("found_in_grid", "paper_compatible")):
        keep = [r for r in ring if r[cohort] and r["found_in_grid"]]
        ids = {r["case_id"] for r in keep}
        for h in HEADLINE_HOURS:
            ax.plot(k * 0.0625, curve([r for r in by_hour[float(h)].values() if r["case_id"] in ids]), color=hour_colors[h], label=f"ABM {h} h")
        ax.plot(k * 0.0625, curve(keep), color=ring_color, linewidth=2.6, label="Ring")
        ax.set(xscale="log", xlabel="Area searched, highest probability first (km²)", title=f"{cohort} ({len(keep)} cases)", ylim=(0, 1))
    axes[0].set_ylabel("Share of cases found")
    axes[0].legend(frameon=False)
    fig.suptitle("Cases found vs searched area (250 m bins, empty bins searched last)")
    fig.savefig(folder / "recall_vs_area.png"); plt.close(fig)

    # 2 and 3. Metrics over elapsed hours; the ring is constant in time.
    def over_time(name, panels, title):
        fig, axes = plt.subplots(1, len(panels), figsize=(11, 4))
        for ax, (cohort, metric, stat, ylabel) in zip(axes, panels):
            ax.plot(hours, [mean_of(list(by_hour[h].values()), cohort, metric, stat) for h in hours], color=abm_color, marker="o", markersize=4, label="ABM")
            level = mean_of(ring, cohort, metric, stat)
            ax.axhline(level, color=ring_color, linewidth=2, label="Ring")
            ax.annotate("Ring", (24, level), xytext=(0, 5), textcoords="offset points", ha="right", color="#191919")
            ax.set(xlabel="Hours since the subject was last seen", ylabel=ylabel, xticks=range(0, 25, 3))
            ax.set_ylim(bottom=0)
        axes[0].legend(frameon=False)
        fig.suptitle(title)
        fig.savefig(folder / name); plt.close(fig)
    n_in = sum(r["found_in_grid"] for r in ring)
    over_time("recall_over_time.png",
              [("found_in_grid", "bin_250m_recall_zl_at_5km2", np.mean, "Mean recall, top 5 km²"),
               ("found_in_grid", "bin_250m_recall_zl_at_25km2", np.mean, "Mean recall, top 25 km²")],
              f"Recall at a fixed search area ({n_in} cases found inside the grid, 250 m bins)")
    over_time("distance_over_time.png",
              [("all", "mass_within_1000m", np.mean, "Mean probability within 1 km of the find"),
               ("all", "expected_distance_m", np.median, "Median expected distance to the find (m)")],
              f"Closeness of the map to the find ({len(ring)} cases)")

    # 4. Per-case area to find, ring against ABM.
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.8), sharey=True)
    metric = "bin_250m_area_to_find_km2"
    for ax, h in zip(axes, (6.0, 24.0)):
        pairs = np.array([(r[metric], by_hour[h][r["case_id"]][metric]) for r in ring if r["found_in_grid"]])
        ax.scatter(pairs[:, 0], pairs[:, 1], s=22, color=abm_color, alpha=0.6, edgecolor="white", linewidth=0.6)
        ax.plot([0.03, 500], [0.03, 500], color="#666666", linewidth=1, linestyle="--")
        ax.set(xscale="log", yscale="log", xlim=(0.03, 500), ylim=(0.03, 500), xlabel="Ring: area searched before the find (km²)",
               title=f"ABM at {h:g} h ({len(pairs)} cases)")
        ax.text(0.97, 0.03, f"ABM needs less area: {(pairs[:, 1] < pairs[:, 0]).sum()}", transform=ax.transAxes, ha="right", va="bottom")
        ax.text(0.03, 0.97, f"Ring needs less area: {(pairs[:, 1] > pairs[:, 0]).sum()}", transform=ax.transAxes, ha="left", va="top")
        ax.set_aspect("equal")
    axes[0].set_ylabel("ABM: area searched before the find (km²)")
    fig.suptitle("Per-case area searched before the find (250 m bins, empty bins searched last)")
    fig.savefig(folder / "area_to_find_scatter.png"); plt.close(fig)

    # 5. Example maps: where the ABM does best, a middle case, where the ring does best.
    gaps = sorted((by_hour[24.0][r["case_id"]][metric] - r[metric], r["case_id"]) for r in ring if r["found_in_grid"])
    picks = [gaps[0][1], gaps[len(gaps) // 2][1], gaps[-1][1]]
    fig, axes = plt.subplots(3, 3, figsize=(12, 12))
    with zipfile.ZipFile(zip_path) as archive:
        for row, case_id in zip(axes, picks):
            case = load_case(archive, next(f for f in folders if f"/{case_id}/" in f))
            west, north, cell, rows, columns = case["grid"]
            extent = [0, columns * cell / 1000, 0, rows * cell / 1000]
            def km(point):
                return (point[0] - west) / 1000, (point[1] - (north - rows * cell)) / 1000
            probability, _ = ring_probability(case["grid_doc"], case["ipp"], distances)
            maps = [("Ring", probability.reshape(200, 10, 200, 10).sum(axis=(1, 3)))]
            for h in (6, 24):
                ix, mass = abm_frame(case["frames"], h)
                coarse = np.zeros((rows // 10, columns // 10))
                np.add.at(coarse, (ix // columns // 10, ix % columns // 10), mass)
                maps.append((f"ABM {h} h", coarse))
            for ax, (name, values) in zip(row, maps):
                image = ax.imshow(np.ma.masked_equal(values, 0), extent=extent, cmap="Blues", norm=LogNorm(vmin=1e-7, vmax=0.05), interpolation="nearest")
                ax.plot(*km(case["ipp"]), marker="+", color="#191919", markersize=12, markeredgewidth=2, linestyle="none", label="Last seen (IPP)")
                ax.plot(*km(case["found"]), marker="o", markerfacecolor="none", markeredgecolor="#ec4647", markersize=11, markeredgewidth=2, linestyle="none", label="Found")
                ax.set(title=f"{name} — {case_id}", xlabel="km east", ylabel="km north")
                ax.grid(False)
    axes[0][0].legend(frameon=True, loc="upper right")
    fig.colorbar(image, ax=axes, shrink=0.4, label="Probability per 100 m cell")
    fig.suptitle("Example maps. Rows: ABM needs least area at 24 h, middle case, Ring needs least area")
    fig.savefig(folder / "example_maps.png"); plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--abm-zip", type=Path, required=True, help="yosemite-final-24h_full.zip from the ABM experiment")
    parser.add_argument("--output", type=Path, required=True, help="output folder; keep it under data/evaluation/")
    parser.add_argument("--subject-type", default="hiker_temperate_mountain")
    parser.add_argument("--workers", type=int, default=os.cpu_count())
    args = parser.parse_args()

    distances = read_distances(load_profile(json.loads(DEFAULT_PROFILES.read_text(encoding="utf-8")), args.subject_type), args.subject_type)
    zip_path = args.abm_zip.expanduser()
    with zipfile.ZipFile(zip_path) as archive:
        folders = sorted(n[:-len("manifest.json")] for n in archive.namelist() if "/cases/" in n and n.endswith("/manifest.json"))
    jobs = [(str(zip_path), folder, args.subject_type, distances) for folder in folders]
    if args.workers > 1:
        with ProcessPoolExecutor(args.workers) as pool:
            results = list(pool.map(run_case, jobs))
    else:
        results = [run_case(job) for job in jobs]

    ring = [r[0] for r in results]
    abm = [row for r in results for row in r[1]]
    mismatches = [m for r in results for m in r[2]]
    summary, paired = aggregate(ring, abm)
    out = args.output
    out.mkdir(parents=True, exist_ok=True)
    for name, rows in (("ring_case_metrics", ring), ("abm_frame_metrics", abm), ("comparison_aggregate", summary), ("paired_comparison", paired)):
        write_csv(out / f"{name}.csv", rows)
    write_summary(out / "summary.md", summary, ring)
    write_figures(out / "figures", ring, abm, zip_path, folders, distances)
    commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=Path(__file__).parent).stdout.strip()
    (out / "run.json").write_text(json.dumps({
        "ring_model_version": MODEL_VERSION, "subject_type": args.subject_type, "distances_m": distances, "cases": len(ring),
        "abm_zip": zip_path.name, "abm_zip_sha256": hashlib.file_digest(zip_path.open("rb"), "sha256").hexdigest(), "commit": commit,
        "policy": POLICY, "abm_reference_mismatches": mismatches,
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"RING VS ABM: {len(ring)} cases, {len(abm)} ABM frames, {len(mismatches)} mismatches against the ABM experiment metrics -> {out}")
    if mismatches:
        print("\n".join(mismatches[:20]))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
