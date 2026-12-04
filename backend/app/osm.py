"""Assemble OSM multipolygon ways without filling holes or repairing invalid data."""
from shapely.geometry import (
    MultiPolygon,
    Polygon,
    mapping,
    shape,
)

def join_rings(segments):
    pending = [
        [tuple(point) for point in segment]
        for segment in segments
    ]

    if any(len(segment) < 2 for segment in pending):
        raise ValueError("Incomplete OSM way geometry")

    rings = []
    while pending:
        ring = pending.pop()
        if len(ring) < 2:
            raise ValueError("Incomplete OSM way geometry")
        while ring[-1] != ring[0]:
            matches = [(index, segment) for index, segment in enumerate(pending)
                       if segment[0] == ring[-1] or segment[-1] == ring[-1]]
            if len(matches) != 1:
                raise ValueError("Open or ambiguous OSM water boundary")
            index, segment = matches[0]
            pending.pop(index)
            if segment[-1] == ring[-1]:
                segment = segment[::-1]
            ring.extend(segment[1:])
        polygon = Polygon(ring)
        if not polygon.is_valid or polygon.area == 0:
            raise ValueError("Invalid OSM water ring")
        rings.append(ring)
    return rings

def water_geometry(relation):
    segments = {"outer": [], "inner": []}
    for member in relation["members"]:
        if member["type"] != "way":
            if member.get("role") in ("outer", "inner"):
                raise ValueError("Nested water boundary relations require review")
            continue
        role = member.get("role") or "outer"
        if role not in segments:
            raise ValueError("Unsupported water boundary role")
        segments[role].append([(point["lon"], point["lat"]) for point in member.get("geometry", [])])
    outer = join_rings(segments["outer"])
    if not outer:
        raise ValueError("Water relation has no exterior")
    shells = [Polygon(ring) for ring in outer]
    holes = [[] for _ in outer]
    for ring in join_rings(segments["inner"]):
        hole = Polygon(ring)
        candidates = [index for index, shell in enumerate(shells) if shell.contains(hole)]
        if not candidates:
            raise ValueError("Water island is outside every exterior")
        owner = min(candidates, key=lambda index: shells[index].area)
        holes[owner].append(ring)
    geometry = MultiPolygon([Polygon(shell, inner) for shell, inner in zip(outer, holes)])
    if not geometry.is_valid:
        raise ValueError("Overlapping or invalid water multipolygon")
    return mapping(geometry)


# Common OSM geometry validation

def validate_geometry(geometry):
    """Validate a supported GeoJSON geometry in WGS84."""

    if not isinstance(geometry, dict):
        raise TypeError("geometry must be a dictionary")

    supported_types = {
        "LineString",
        "MultiLineString",
        "Polygon",
        "MultiPolygon",
    }

    if geometry.get("type") not in supported_types:
        raise ValueError("Unsupported OSM geometry type")

    geom = shape(geometry)

    if geom.is_empty:
        raise ValueError("Empty OSM geometry")

    if geom.has_z:
        raise ValueError("OSM geometry must be two-dimensional")

    if not geom.is_valid:
        raise ValueError("Invalid OSM geometry")

    west, south, east, north = geom.bounds

    if not (
        -180 <= west <= east <= 180
        and -90 <= south <= north <= 90
    ):
        raise ValueError("Coordinates are outside WGS84 bounds")

    if geom.geom_type in {"Polygon", "MultiPolygon"}:
        if geom.area <= 0:
            raise ValueError("Waterbody has no area")

    else:
        if geom.length <= 0:
            raise ValueError("Linear feature has no length")

    return geom


# Common GeoJSON feature generation

def build_osm_features(
    *,
    osm_type,
    osm_id,
    tags,
    geometry,
):
    """Convert one OSM object into common GeoJSON features.

    Input geometry must be in EPSG:4326.
    Waterbody boundaries are derived before spatial clipping.
    """

    from .map_module.osm_schema import (
        classify_osm_tags,
        classify_shoreline,
        build_feature_properties,
    )

    geom = validate_geometry(geometry)

    classes = classify_osm_tags(
        tags,
        geom.geom_type,
    )

    features = []

    def make_feature(feature_class, feature_geometry):
        properties = build_feature_properties(
            feature_class,
            osm_type=osm_type,
            osm_id=osm_id,
            tags=tags,
        )

        feature_id = (
            f"osm-{osm_type}-{osm_id}-"
            f"{feature_class.kind}-"
            f"{feature_class.subtype}"
        )

        return {
            "type": "Feature",
            "id": feature_id,
            "geometry": mapping(feature_geometry),
            "properties": properties,
        }

    for feature_class in classes:

        features.append(
            make_feature(feature_class, geom)
        )

        # Preserve both exterior and interior boundaries.
        if feature_class.kind == "waterbody":

            shoreline_class = classify_shoreline(
                feature_class
            )

            shoreline_geometry = geom.boundary

            features.append(
                make_feature(
                    shoreline_class,
                    shoreline_geometry,
                )
            )

    return features
