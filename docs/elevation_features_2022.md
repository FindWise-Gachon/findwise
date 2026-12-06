# 2022 ABM Elevation Feature Extraction

## 1. Overview

The elevation feature extraction module generates a binary raster mask representing elevation-derived linear features for the 2022 agent-based lost person model.

The module operates on the common terrain and GridSpec infrastructure of FindWise. Its output is intended to be combined with GIS-derived linear features when constructing the model-specific terrain grid.

Implementation:

`backend/app/map_module/elevation_features.py`

Tests:

`backend/tests/test_elevation_features.py`

## 2. Research Reference

The implementation is based on the elevation feature extraction procedure described in the 2022 agent-based lost person modeling study.

DOI: https://doi.org/10.1038/s41598-022-09502-4

The implementation follows the reported processing approach but does not claim numerical equivalence with the original research implementation.

## 3. Processing Pipeline

1. Load the common terrain NPZ and GridSpec.
2. Validate the elevation array, terrain validity mask, and spatial grid.
3. Apply Gaussian smoothing to the elevation array.
4. Calculate the central difference gradient magnitude.
5. Normalize the gradient magnitude.
6. Apply Canny edge detection.
7. Apply terrain validity constraints.
8. Validate the generated binary feature mask.
9. Generate metadata and record the terrain source SHA-256.
10. Save the feature mask and metadata as a compressed NPZ file.

## 4. Algorithm Parameters

| Parameter | Default value | Unit |
|---|---:|---|
| Gaussian sigma | 2.0 | Grid cells |
| Canny sigma | 1.0 | Grid cells |
| Canny low threshold | 0.01 | Normalized value |
| Canny high threshold | 0.3 | Normalized value |

The integrated pipeline uses fixed parameter values to maintain consistent preprocessing across experiments.

The Gaussian and Canny sigma values are defined in grid cells rather than physical distance. Their physical scales therefore depend on the grid resolution.

## 5. Input Data

### GridSpec JSON

Defines the projected coordinate reference system, grid origin, cell size, dimensions, and spatial extent.

### Common Terrain NPZ

Required keys:

- `elevation_m`
- `slope_deg`
- `valid`
- `metadata`

Elevation and validity arrays are used for feature extraction. The existing slope array is not directly used by this algorithm.

The terrain grid must match the supplied GridSpec.

## 6. Output Data

Output filename:

`elevation-features-2022.npz`

NPZ keys:

| Key | Description |
|---|---|
| `elevation_feature_mask` | Two-dimensional boolean raster |
| `metadata` | Scalar Unicode JSON string |

Mask semantics:

- `True`: An elevation-derived feature was detected in the cell.
- `False`: No elevation-derived feature was detected in the cell.

The mask does not independently represent terrain accessibility or movement probability.

### Metadata

- Elevation feature schema version: 2
- Algorithm version: 1
- GridSpec and coordinate reference system
- Terrain source filename and SHA-256
- Algorithm description and processing order
- Gaussian and Canny parameters
- Physical sigma values
- Feature coverage statistics
- Software versions
- Creation timestamp

Schema version 2 explicitly records Canny smoothing parameters. The feature extraction algorithm remains unchanged from schema version 1.

Schema version 1 artifacts are not supported by the current loader and must be regenerated.

## 7. CLI Usage

Run from the project root with the backend Python environment activated.

PowerShell:

```powershell
$env:PYTHONPATH="backend"

python -m app.map_module.elevation_features `
    --grid data/processed/grid-tests/yosemite-eval-grid.json `
    --terrain data/processed/grid-tests/yosemite-eval-terrain-reproject.npz `
    --output data/processed/large-scale-tests/yosemite/eval-10m/elevation-features-2022.npz
```

The output path must not already exist.

Use the corresponding GridSpec and terrain files for other grid resolutions or regions.

## 8. Python Interface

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

To load an existing artifact with source and grid validation:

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

## 9. Yosemite Validation

Both test grids cover a 20 km × 20 km region in EPSG:32611.

| Metric | Evaluation grid | Paper-resolution grid |
|---|---:|---:|
| Cell size | 10 m | Approximately 6.67 m |
| Grid dimensions | 2000 × 2000 | 3000 × 3000 |
| Total cells | 4,000,000 | 9,000,000 |
| Valid terrain cells | 4,000,000 | 9,000,000 |
| Elevation feature cells | 11,616 | 13,945 |
| Feature coverage | 0.290400% | 0.154944% |
| Gaussian sigma in meters | 20.0 | 13.33 |
| Canny sigma in meters | 10.0 | 6.67 |
| Invalid-cell overlap | 0 | 0 |
| Saved vs. direct extraction differences | 0 | 0 |
| Schema V1 vs. V2 mask differences | 0 | 0 |

Both elevation feature masks were successfully validated against the corresponding common terrain and all 19 common OSM raster masks.

This confirms structural and spatial compatibility, not the semantic accuracy of every detected feature.

## 10. Testing

Run elevation feature tests:

```powershell
$env:PYTHONPATH="backend"

python -m unittest discover -s backend/tests -p "test_elevation_features.py" -v
```

Run the complete backend test suite:

```powershell
python -m unittest discover -s backend/tests -v
```

Validation results at module completion:

- Elevation feature tests: 63 passed.
- Complete backend tests: 547 passed.

Test coverage includes feature extraction, mask validation, statistics, metadata, NPZ storage, terrain loading, integrated processing, CLI execution, overwrite protection, and temporary file cleanup.

## 11. Implementation Notes and Limitations

- The Gaussian smoothing, gradient calculation, normalization, and Canny processing approach is based on the 2022 study.
- The Python numerical implementation, scikit-image Canny configuration, common grid integration, metadata schema, and storage format are FindWise implementation choices.
- The output is not claimed to be identical to the original research feature maps.
- Fixed cell-based sigma values result in different physical smoothing scales across grid resolutions.
- The elevation feature mask does not represent a walkability or accessibility mask.
- Terrain accessibility constraints must be applied separately during model-specific map construction.
- The terrain SHA-256 identifies the processed terrain source file. It is not a cryptographic verification of the feature mask itself.
- The no-overwrite storage mechanism uses temporary files and hard links and therefore requires filesystem support for hard links.
- A pyproj warning may occur during conversion to a PROJ string. The authoritative GridSpec CRS must be retained for spatial alignment.

## 12. Next Integration Step

The generated elevation feature mask will be combined with common GIS-derived linear features to construct the 2022 model-specific linear feature mask.

Terrain validity and inaccessible-area constraints will be handled separately.

The resulting model-specific terrain grid will be connected to the six behavioral strategies and behavior probability mass function of the 2022 ABM.