"""Common OSM classification schema for FindWise."""

from collections.abc import Mapping
from dataclasses import dataclass


# 1. Schema versions

OSM_SCHEMA_VERSION = 1
OSM_CLASSIFICATION_VERSION = 1
OSM_VECTOR_CRS = "EPSG:4326"


# 2. Common feature kinds

FEATURE_KINDS = (
    "trail",
    "road",
    "waterway",
    "waterbody",
    "shoreline",
    "railway",
    "powerline",
)


# 3. OSM tag classification rules

TRAIL_HIGHWAYS = frozenset({
    "path",
    "footway",
    "track",
    "steps",
    "bridleway",
})

ROAD_HIGHWAYS = {
    "motorway": "major",
    "motorway_link": "major",
    "trunk": "major",
    "trunk_link": "major",
    "primary": "major",
    "primary_link": "major",
    "secondary": "secondary",
    "secondary_link": "secondary",
    "tertiary": "connecting",
    "tertiary_link": "connecting",
    "residential": "local",
    "service": "local",
    "unclassified": "local",
    "living_street": "local",
}

WATERWAY_TYPES = frozenset({
    "river",
    "stream",
    "canal",
    "ditch",
    "drain",
})

WATERBODY_TYPES = {
    "river": "river_area",
    "lake": "lake",
    "reservoir": "reservoir",
}

SHORELINE_TYPES = {
    "river_area": "river_boundary",
    "lake": "lake_boundary",
    "reservoir": "reservoir_boundary",
    "other": "other",
}

RAILWAY_TYPES = frozenset({
    "rail",
    "light_rail",
    "narrow_gauge",
    "tram",
    "subway",
})

POWERLINE_TYPES = frozenset({
    "line",
    "minor_line",
})


# 4. Supported subtypes

FEATURE_SUBTYPES = {
    "trail": TRAIL_HIGHWAYS,
    "road": frozenset(ROAD_HIGHWAYS.values()),
    "waterway": WATERWAY_TYPES,
    "waterbody": frozenset({
        "river_area",
        "lake",
        "reservoir",
        "other",
    }),
    "shoreline": frozenset(SHORELINE_TYPES.values()),
    "railway": RAILWAY_TYPES,
    "powerline": POWERLINE_TYPES,
}


# 5. Raster mask names

PRIMARY_MASK_NAMES = tuple(
    f"{kind}_mask"
    for kind in FEATURE_KINDS
)

SUBTYPE_MASK_NAMES = (
    "road_major_mask",
    "road_secondary_mask",
    "road_connecting_mask",
    "road_local_mask",
    "river_area_mask",
    "lake_mask",
    "reservoir_mask",
    "waterbody_other_mask",
    "river_boundary_mask",
    "lake_boundary_mask",
    "reservoir_boundary_mask",
    "shoreline_other_mask",
)

MASK_NAMES = PRIMARY_MASK_NAMES + SUBTYPE_MASK_NAMES


# 6. Classification result

@dataclass(frozen=True)
class FeatureClass:
    """A physical OSM feature classification."""

    kind: str
    subtype: str

    def __post_init__(self):
        if self.kind not in FEATURE_SUBTYPES:
            raise ValueError(
                f"Unsupported feature kind: {self.kind}"
            )

        if self.subtype not in FEATURE_SUBTYPES[self.kind]:
            raise ValueError(
                f"Unsupported subtype for {self.kind}: "
                f"{self.subtype}"
            )


# 7. Classify OSM tags

def classify_osm_tags(
    tags: Mapping[str, str],
    geometry_type: str,
) -> tuple[FeatureClass, ...]:
    """Classify OSM tags using the geometry type.

    Multiple classifications are allowed when an object
    represents more than one physical feature.
    """

    if not isinstance(tags, Mapping):
        raise TypeError("tags must be a mapping")

    results = []

    is_line = geometry_type in {
        "LineString",
        "MultiLineString",
    }

    is_polygon = geometry_type in {
        "Polygon",
        "MultiPolygon",
    }

    highway = tags.get("highway")
    waterway = tags.get("waterway")
    railway = tags.get("railway")
    power = tags.get("power")

    if is_line:

        # Trail and road
        if highway in TRAIL_HIGHWAYS:
            results.append(
                FeatureClass("trail", highway)
            )

        elif highway in ROAD_HIGHWAYS:
            results.append(
                FeatureClass(
                    "road",
                    ROAD_HIGHWAYS[highway],
                )
            )

        # Waterway
        if waterway in WATERWAY_TYPES:
            results.append(
                FeatureClass("waterway", waterway)
            )

        # Railway
        if railway in RAILWAY_TYPES:
            results.append(
                FeatureClass("railway", railway)
            )

        # Powerline
        if power in POWERLINE_TYPES:
            results.append(
                FeatureClass("powerline", power)
            )

    if is_polygon:

        # River area
        if waterway == "riverbank":
            results.append(
                FeatureClass("waterbody", "river_area")
            )

        # Other water bodies
        elif tags.get("natural") == "water":
            subtype = WATERBODY_TYPES.get(
                tags.get("water"),
                "other",
            )

            results.append(
                FeatureClass("waterbody", subtype)
            )

        # Legacy reservoir tagging
        elif tags.get("landuse") == "reservoir":
            results.append(
                FeatureClass("waterbody", "reservoir")
            )

    return tuple(results)


# 8. Derive shoreline classification

def classify_shoreline(
    feature: FeatureClass,
) -> FeatureClass:
    """Return the boundary class of a water body."""

    if feature.kind != "waterbody":
        raise ValueError(
            "Shorelines must be derived from water bodies"
        )

    return FeatureClass(
        "shoreline",
        SHORELINE_TYPES[feature.subtype],
    )


# 9. Map feature classes to raster masks

def get_mask_names(
    feature: FeatureClass,
) -> tuple[str, ...]:
    """Return the primary and optional subtype masks."""

    primary = f"{feature.kind}_mask"

    if feature.kind == "road":
        return (
            primary,
            f"road_{feature.subtype}_mask",
        )

    if feature.kind == "waterbody":

        if feature.subtype == "other":
            return primary, "waterbody_other_mask"

        return primary, f"{feature.subtype}_mask"

    if feature.kind == "shoreline":

        if feature.subtype == "other":
            return primary, "shoreline_other_mask"

        return primary, f"{feature.subtype}_mask"

    return (primary,)


# 10. Common feature properties

def build_feature_properties(
    feature: FeatureClass,
    *,
    osm_type: str,
    osm_id: int,
    tags: Mapping[str, str],
) -> dict:
    """Build common properties for a GeoJSON feature."""

    if osm_type not in {"node", "way", "relation"}:
        raise ValueError(
            f"Unsupported OSM object type: {osm_type}"
        )

    if (
        isinstance(osm_id, bool)
        or not isinstance(osm_id, int)
        or osm_id <= 0
    ):
        raise ValueError(
            "osm_id must be a positive integer"
        )

    if not isinstance(tags, Mapping):
        raise TypeError("tags must be a mapping")

    return {
        "kind": feature.kind,
        "subtype": feature.subtype,
        "name": tags.get("name"),
        "osm_type": osm_type,
        "osm_id": osm_id,
        "osm_tags": dict(tags),
    }
