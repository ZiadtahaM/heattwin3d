"""Spatial join of LoD2 buildings with building-level heat data (e.g. Wärmeatlas BW via the Atlas).

The LoD2 ``gml:id`` (DEBW_B...) differs from the heat dataset's GEBID, but
AdV LoD2 buildings carry the ALKIS building id in ``core:externalReference/
externalObject/name``. The join therefore uses

0. an **ID join** externalReference == ALKIS_ID where both exist (records used
   at most once), and otherwise
1. a **spatial join**: every heat-data footprint ``A_j`` is assigned to the LoD2 building ``F_i``
   with the largest overlap area, if ``overlap / area(A_j) >= min_share``
   (default 0.5); otherwise, if its representative point lies inside a LoD2
   footprint, it is assigned there with quality ``point``;
2. a LoD2 building may receive several records (ALKIS split / merged
   buildings): their heat demand is summed, IDs are joined, so totals are
   never double counted (each record is used at most once);
3. the match quality per LoD2 building is the IoU of its footprint with the
   union of its assigned records.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from shapely import STRtree
from shapely.ops import unary_union


@dataclass
class Match:
    rows: list[int] = field(default_factory=list)   # indices into the heat rows
    iou: float = 0.0
    point_only: bool = False      # at least one record joined by point-in-footprint only
    by_id: bool = False           # at least one record joined by externalReference == ALKIS_ID


def spatial_best(lod2_footprints: list, heat_geoms: list, min_share: float = 0.5) -> list[tuple]:
    """Per heat record: (lod2 index, 'overlap'|'point') or (None, None)."""
    out = [(None, None)] * len(heat_geoms)
    valid = [i for i, g in enumerate(lod2_footprints) if g is not None and not g.is_empty]
    if not valid:
        return out
    tree = STRtree([lod2_footprints[i] for i in valid])
    for j, a in enumerate(heat_geoms):
        if a is None or a.is_empty or a.area <= 0:
            continue
        best, best_ov = None, 0.0
        for k in tree.query(a, predicate="intersects"):
            i = valid[int(k)]
            ov = lod2_footprints[i].intersection(a).area
            if ov > best_ov:
                best, best_ov = i, ov
        if best is not None and best_ov / a.area >= min_share:
            out[j] = (best, "overlap")
            continue
        hit = [valid[int(k)] for k in tree.query(a.representative_point(), predicate="within")]
        if hit:
            out[j] = (hit[0], "point")
    return out


def join(lod2_footprints: list, heat_geoms: list, min_share: float = 0.5,
         lod2_ids: list | None = None, heat_ids: list | None = None) -> tuple[list[Match], dict]:
    n = len(lod2_footprints)
    matches = [Match() for _ in range(n)]
    st = {"heat_records": len(heat_geoms), "assigned_id": 0, "assigned_overlap": 0, "assigned_point": 0,
          "id_and_spatial_agree": 0, "id_and_spatial_differ": 0, "id_only_no_spatial": 0}
    if not heat_geoms:
        return matches, st
    sp = spatial_best(lod2_footprints, heat_geoms, min_share)
    by_id = {}
    if lod2_ids is not None and heat_ids is not None:
        index = {}
        for j, h in enumerate(heat_ids):
            if h not in (None, ""):
                index.setdefault(str(h), j)
        for i, e in enumerate(lod2_ids):
            j = index.get(str(e)) if e not in (None, "") else None
            if j is not None and j not in by_id:
                by_id[j] = i
    for j in range(len(heat_geoms)):
        if j in by_id:
            i = by_id[j]
            matches[i].rows.append(j)
            matches[i].by_id = True
            st["assigned_id"] += 1
            si = sp[j][0]
            st["id_and_spatial_agree" if si == i else ("id_only_no_spatial" if si is None
                                                       else "id_and_spatial_differ")] += 1
            continue
        i, how = sp[j]
        if i is None:
            continue
        matches[i].rows.append(j)
        if how == "point":
            matches[i].point_only = True
            st["assigned_point"] += 1
        else:
            st["assigned_overlap"] += 1
    for i, m in enumerate(matches):
        if m.rows:
            u = unary_union([heat_geoms[j] for j in m.rows])
            f = lod2_footprints[i]
            inter = f.intersection(u).area
            union = f.union(u).area
            m.iou = float(inter / union) if union > 0 else 0.0
    return matches, st


def heat_coverage(heat_geoms: list, coverage_geom) -> np.ndarray:
    """Boolean mask: heat records whose representative point lies inside the LoD2 coverage area."""
    if coverage_geom is None:
        return np.zeros(len(heat_geoms), bool)
    from shapely.prepared import prep
    c = prep(coverage_geom)
    return np.array([g is not None and not g.is_empty and c.contains(g.representative_point())
                     for g in heat_geoms], bool)
