"""Merge canonical rows whose sampling locations fall within a small distance."""

from __future__ import annotations

import math
from collections import Counter
from typing import Any

import pandas as pd  # type: ignore

from sql_injector import _normalize, _text, _to_float

_EARTH_RADIUS_FT = 20902231.52


def haversine_feet(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return _EARTH_RADIUS_FT * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _site_tuple_key(site_name: str, lat: float | None, lon: float | None) -> tuple[Any, ...]:
    return (site_name, lat, lon)


def _collect_site_records(df: pd.DataFrame) -> list[dict[str, Any]]:
    """Unique site identities with row counts (for picking a representative name)."""
    counts: Counter[tuple[Any, ...]] = Counter()
    meta: dict[tuple[Any, ...], dict[str, Any]] = {}

    for _, row in df.iterrows():
        name = _text(row.get("site_name"), fallback="Unknown Site")
        lat = _to_float(row.get("latitude"))
        lon = _to_float(row.get("longitude"))
        key = _site_tuple_key(name, lat, lon)
        counts[key] += 1
        if key not in meta:
            meta[key] = {
                "site_name": name,
                "latitude": lat,
                "longitude": lon,
                "watershed": _text(row.get("watershed")),
            }

    records: list[dict[str, Any]] = []
    for key, count in counts.items():
        rec = meta[key].copy()
        rec["row_count"] = count
        rec["key"] = key
        records.append(rec)
    return records


def _cluster_indices_by_distance(
    coords: list[tuple[float, float]],
    radius_feet: float,
) -> list[int]:
    """Union-find cluster ids for coordinate pairs within ``radius_feet``."""
    n = len(coords)
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i: int, j: int) -> None:
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[rj] = ri

    for i in range(n):
        lat1, lon1 = coords[i]
        for j in range(i + 1, n):
            lat2, lon2 = coords[j]
            if haversine_feet(lat1, lon1, lat2, lon2) <= radius_feet:
                union(i, j)

    return [find(i) for i in range(n)]


def _pick_representative(cluster: list[dict[str, Any]]) -> dict[str, Any]:
    """Choose canonical site fields for a geographic cluster."""
    best = max(cluster, key=lambda r: r["row_count"])
    lats = [r["latitude"] for r in cluster if r["latitude"] is not None]
    lons = [r["longitude"] for r in cluster if r["longitude"] is not None]
    rep_lat = sum(lats) / len(lats) if lats else best["latitude"]
    rep_lon = sum(lons) / len(lons) if lons else best["longitude"]

    watersheds = [r["watershed"] for r in cluster if r.get("watershed")]
    rep_watershed = Counter(watersheds).most_common(1)[0][0] if watersheds else best.get("watershed")

    return {
        "site_name": best["site_name"],
        "latitude": rep_lat,
        "longitude": rep_lon,
        "watershed": rep_watershed,
    }


def consolidate_sites_canonical(
    df: pd.DataFrame,
    radius_feet: float = 10.0,
) -> tuple[pd.DataFrame, dict[str, int]]:
    """Rewrite site_name / coordinates / watershed for locations within ``radius_feet``."""
    if df.empty:
        return df, {
            "site_identities_in": 0,
            "site_identities_out": 0,
            "geographic_site_identities_in": 0,
            "geographic_clusters_out": 0,
            "sites_collapsed": 0,
            "rows_updated": 0,
        }

    records = _collect_site_records(df)
    geo = [r for r in records if r["latitude"] is not None and r["longitude"] is not None]
    other = [r for r in records if r["latitude"] is None or r["longitude"] is None]

    merge_map: dict[tuple[Any, ...], dict[str, Any]] = {}

    geographic_clusters_out = 0
    if geo:
        coords = [(float(r["latitude"]), float(r["longitude"])) for r in geo]
        cluster_ids = _cluster_indices_by_distance(coords, radius_feet)
        geographic_clusters_out = len(set(cluster_ids))
        by_cluster: dict[int, list[dict[str, Any]]] = {}
        for rec, cid in zip(geo, cluster_ids):
            by_cluster.setdefault(cid, []).append(rec)
        for members in by_cluster.values():
            rep = _pick_representative(members)
            for rec in members:
                merge_map[rec["key"]] = rep

    for rec in other:
        merge_map[rec["key"]] = {
            "site_name": rec["site_name"],
            "latitude": rec["latitude"],
            "longitude": rec["longitude"],
            "watershed": rec.get("watershed"),
        }

    out = df.copy()
    rows_updated = 0
    for idx, row in out.iterrows():
        key = _site_tuple_key(
            _text(row.get("site_name"), fallback="Unknown Site"),
            _to_float(row.get("latitude")),
            _to_float(row.get("longitude")),
        )
        rep = merge_map.get(key)
        if rep is None:
            continue
        changed = (
            row.get("site_name") != rep["site_name"]
            or _to_float(row.get("latitude")) != rep["latitude"]
            or _to_float(row.get("longitude")) != rep["longitude"]
            or _normalize(row.get("watershed")) != _normalize(rep.get("watershed"))
        )
        if changed:
            rows_updated += 1
        out.at[idx, "site_name"] = rep["site_name"]
        out.at[idx, "latitude"] = rep["latitude"]
        out.at[idx, "longitude"] = rep["longitude"]
        out.at[idx, "watershed"] = rep["watershed"]

    site_identities_out = geographic_clusters_out + len(other)
    stats = {
        "site_identities_in": len(records),
        "site_identities_out": site_identities_out,
        "geographic_site_identities_in": len(geo),
        "geographic_clusters_out": geographic_clusters_out,
        "sites_collapsed": max(0, len(geo) - geographic_clusters_out),
        "rows_updated": rows_updated,
    }
    return out, stats
