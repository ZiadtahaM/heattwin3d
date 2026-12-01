"""Tiny dependency-free glTF 2.0 binary (GLB) writer.

Writes one mesh / one triangle primitive with POSITION, NORMAL and one or more
``_FEATURE_ID_n`` attributes, EXT_mesh_features (feature IDs -> property
tables) and EXT_structural_metadata (schema + property tables).

:func:`build_glb` is the single-table form used by the envelope/pilot builds;
:func:`build_glb_multi` writes several feature-ID sets (e.g. building + roof
face for LoD2), compact component types (uint16 indices / feature IDs when they
fit) and ``doubleSided`` materials.
"""

from __future__ import annotations

import json
import struct

import numpy as np

ARRAY_BUFFER, ELEMENT_ARRAY_BUFFER = 34962, 34963
FLOAT, UNSIGNED_INT, UNSIGNED_SHORT, UNSIGNED_BYTE = 5126, 5125, 5123, 5121

_NP = {"FLOAT64": np.float64, "FLOAT32": np.float32, "INT32": np.int32, "UINT32": np.uint32,
       "UINT8": np.uint8, "INT64": np.int64, "UINT16": np.uint16}


class _Bin:
    """Binary buffer builder; every bufferView starts 8-byte aligned (required for metadata)."""

    def __init__(self):
        self.data = bytearray()
        self.views: list[dict] = []

    def add(self, raw: bytes, target: int | None = None) -> int:
        pad = (-len(self.data)) % 8
        self.data += b"\x00" * pad
        view = {"buffer": 0, "byteOffset": len(self.data), "byteLength": len(raw)}
        if target is not None:
            view["target"] = target
        self.data += raw
        self.views.append(view)
        return len(self.views) - 1


def _property_table(binb: _Bin, schema: dict, class_name: str, records: list[dict]) -> dict:
    """Encode records as an EXT_structural_metadata property table."""
    cls = schema["classes"][class_name]
    props = {}
    for name, p in cls["properties"].items():
        vals = [r[name] for r in records]
        if p["type"] == "STRING" and not p.get("required", False) and all(str(v) == "" for v in vals):
            # all strings empty -> the values buffer view would have byteLength 0 (invalid glTF): omit
            # the optional property; it reads back as its default "". Scalars are always written.
            continue
        if p["type"] == "STRING":
            enc = [str(v).encode("utf-8") for v in vals]
            offsets = np.zeros(len(enc) + 1, np.uint32)
            offsets[1:] = np.cumsum([len(e) for e in enc])
            props[name] = {"values": binb.add(b"".join(enc)),
                           "stringOffsets": binb.add(offsets.tobytes())}
        elif p["type"] == "ENUM":
            enum = schema["enums"][p["enumType"]]
            lut = {v["name"]: v["value"] for v in enum["values"]}
            arr = np.array([lut[v] for v in vals], _NP[enum.get("valueType", "UINT16")])
            props[name] = {"values": binb.add(arr.tobytes())}
        elif p["type"] == "SCALAR":
            arr = np.array(vals, _NP[p["componentType"]])
            props[name] = {"values": binb.add(arr.tobytes())}
        elif p["type"] == "BOOLEAN":
            # bitstream, LSB first (3D Metadata spec)
            bits = np.packbits(np.array([bool(v) for v in vals], np.uint8), bitorder="little")
            props[name] = {"values": binb.add(bits.tobytes())}
        else:  # pragma: no cover - not used by our schema
            raise NotImplementedError(p["type"])
    return {"name": class_name, "class": class_name, "count": len(records), "properties": props}


def build_glb(positions: np.ndarray, normals: np.ndarray, feature_ids: np.ndarray,
              indices: np.ndarray, schema: dict, class_name: str, records: list[dict],
              base_color=(0.8, 0.8, 0.8, 1.0), name: str = "heattwin3d") -> bytes:
    """Return GLB bytes (one feature-ID set, one property table, float feature IDs, uint32 indices).

    ``positions`` / ``normals`` are already in glTF Y-up space.
    """
    return build_glb_multi(positions, normals, [(feature_ids, 0, class_name, len(records))], indices,
                           schema, [(class_name, records)], base_color=base_color, name=name,
                           compact=False, double_sided=False)


def build_glb_multi(positions: np.ndarray, normals: np.ndarray, feature_sets: list[tuple],
                    indices: np.ndarray, schema: dict, tables: list[tuple[str, list[dict]]],
                    base_color=(0.8, 0.8, 0.8, 1.0), name: str = "heattwin3d", compact: bool = True,
                    double_sided: bool = False) -> bytes:
    """GLB with several feature-ID sets.

    ``feature_sets``: list of ``(ids_per_vertex, property_table_index, label, feature_count)``;
    set *n* becomes vertex attribute ``_FEATURE_ID_n``. ``tables``: ``(class_name, records)``.
    With ``compact`` indices are written as UNSIGNED_SHORT when there are <= 65535 vertices.
    """
    pos = np.ascontiguousarray(positions, np.float32)
    nrm = np.ascontiguousarray(normals, np.float32)
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-12)
    idx = np.asarray(indices).reshape(-1)
    if idx.max(initial=0) >= len(pos):
        raise ValueError("index out of range")
    use16 = compact and len(pos) <= 65535
    idx = np.ascontiguousarray(idx, np.uint16 if use16 else np.uint32)

    b = _Bin()
    accessors = []

    def acc(raw: np.ndarray, ctype: int, typ: str, target: int, minmax: bool = False) -> int:
        a = {"bufferView": b.add(raw.tobytes(), target), "componentType": ctype,
             "count": int(raw.shape[0]), "type": typ}
        if minmax:
            a["min"] = [float(v) for v in raw.min(axis=0)]
            a["max"] = [float(v) for v in raw.max(axis=0)]
        accessors.append(a)
        return len(accessors) - 1

    attributes = {"POSITION": acc(pos, FLOAT, "VEC3", ARRAY_BUFFER, True),
                  "NORMAL": acc(nrm, FLOAT, "VEC3", ARRAY_BUFFER)}
    fid_ext = []
    for n, (ids, table, label, count) in enumerate(feature_sets):
        ids = np.asarray(ids)
        if len(ids) != len(pos):
            raise ValueError("feature id count != vertex count")
        # FLOAT feature IDs: glTF requires 4-byte aligned vertex attribute elements, so uint16 IDs
        # would need byteStride 4 and save nothing.
        ai = acc(np.ascontiguousarray(ids, np.float32), FLOAT, "SCALAR", ARRAY_BUFFER)
        attributes[f"_FEATURE_ID_{n}"] = ai
        fid_ext.append({"featureCount": int(count), "attribute": n, "propertyTable": int(table), "label": label})
    ind = acc(idx, UNSIGNED_SHORT if use16 else UNSIGNED_INT, "SCALAR", ELEMENT_ARRAY_BUFFER)
    prop_tables = [_property_table(b, schema, cls, recs) for cls, recs in tables]

    gltf = {
        "asset": {"version": "2.0", "generator": "HeatTwin3D"},
        "extensionsUsed": ["EXT_mesh_features", "EXT_structural_metadata"],
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": name}],
        "meshes": [{
            "name": name,
            "primitives": [{
                "attributes": attributes,
                "indices": ind,
                "material": 0,
                "mode": 4,
                "extensions": {"EXT_mesh_features": {"featureIds": fid_ext}},
            }],
        }],
        "materials": [{
            "name": f"{name}-material",
            "pbrMetallicRoughness": {"baseColorFactor": list(base_color),
                                     "metallicFactor": 0.0, "roughnessFactor": 0.9},
            "alphaMode": "BLEND" if base_color[3] < 1.0 else "OPAQUE",
            "doubleSided": bool(double_sided),
        }],
        "accessors": accessors,
        "bufferViews": b.views,
        "buffers": [{"byteLength": 0}],
        "extensions": {"EXT_structural_metadata": {"schema": schema, "propertyTables": prop_tables}},
    }
    bin_chunk = bytes(b.data) + b"\x00" * ((-len(b.data)) % 4)
    gltf["buffers"][0]["byteLength"] = len(bin_chunk)
    js = json.dumps(gltf, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    js += b" " * ((-len(js)) % 4)
    total = 12 + 8 + len(js) + 8 + len(bin_chunk)
    return (struct.pack("<4sII", b"glTF", 2, total)
            + struct.pack("<I4s", len(js), b"JSON") + js
            + struct.pack("<I4s", len(bin_chunk), b"BIN\x00") + bin_chunk)


def read_glb(data: bytes) -> tuple[dict, bytes]:
    """Parse GLB bytes -> (json, bin). Used by tests and bounding-volume checks."""
    magic, version, length = struct.unpack_from("<4sII", data, 0)
    if magic != b"glTF" or version != 2 or length != len(data):
        raise ValueError("not a valid GLB 2.0 header")
    jlen, jtype = struct.unpack_from("<I4s", data, 12)
    if jtype != b"JSON":
        raise ValueError("first chunk must be JSON")
    js = json.loads(data[20:20 + jlen])
    off = 20 + jlen
    blen, btype = struct.unpack_from("<I4s", data, off)
    if btype != b"BIN\x00":
        raise ValueError("second chunk must be BIN")
    return js, data[off + 8: off + 8 + blen]


def accessor_array(js: dict, binary: bytes, i: int) -> np.ndarray:
    acc = js["accessors"][i]
    bv = js["bufferViews"][acc["bufferView"]]
    dt = {FLOAT: np.float32, UNSIGNED_INT: np.uint32, UNSIGNED_SHORT: np.uint16,
          UNSIGNED_BYTE: np.uint8}[acc["componentType"]]
    n = {"SCALAR": 1, "VEC3": 3}[acc["type"]]
    off = bv["byteOffset"] + acc.get("byteOffset", 0)
    item = np.dtype(dt).itemsize * n
    stride = bv.get("byteStride", item)
    if stride == item:
        arr = np.frombuffer(binary, dt, acc["count"] * n, off)
    else:  # strided (e.g. uint16 feature IDs padded to 4 bytes)
        raw = np.frombuffer(binary, np.uint8, stride * (acc["count"] - 1) + item, off)
        arr = np.lib.stride_tricks.as_strided(raw, (acc["count"], item), (stride, 1)).copy().view(dt).reshape(-1)
    return arr.reshape(-1, n) if n > 1 else arr


# ---------------------------------------------------------------- property tables: read + enrich

def _view_bytes(js: dict, binary: bytes, view: int) -> bytes:
    bv = js["bufferViews"][view]
    return binary[bv["byteOffset"]: bv["byteOffset"] + bv["byteLength"]]


def read_property_table(js: dict, binary: bytes, table: int = 0, names: list[str] | None = None) -> dict:
    """Decode an EXT_structural_metadata property table -> {name: list|np.ndarray}.

    Supports the types this package writes: STRING, ENUM (-> names), SCALAR, BOOLEAN.
    Properties absent from the table (omitted all-default columns) read back as their default.
    """
    meta = js["extensions"]["EXT_structural_metadata"]
    schema = meta["schema"]
    pt = meta["propertyTables"][table]
    cls = schema["classes"][pt["class"]]
    n = pt["count"]
    out = {}
    for name, p in cls["properties"].items():
        if names is not None and name not in names:
            continue
        col = pt["properties"].get(name)
        if col is None:
            out[name] = [p.get("default", "")] * n
            continue
        raw = _view_bytes(js, binary, col["values"])
        if p["type"] == "STRING":
            offs = np.frombuffer(_view_bytes(js, binary, col["stringOffsets"]), np.uint32)
            out[name] = [raw[offs[i]:offs[i + 1]].decode("utf-8") for i in range(n)]
        elif p["type"] == "ENUM":
            enum = schema["enums"][p["enumType"]]
            lut = {v["value"]: v["name"] for v in enum["values"]}
            arr = np.frombuffer(raw, _NP[enum.get("valueType", "UINT16")], n)
            out[name] = [lut[int(v)] for v in arr]
        elif p["type"] == "SCALAR":
            out[name] = np.frombuffer(raw, _NP[p["componentType"]], n).copy()
        elif p["type"] == "BOOLEAN":
            out[name] = np.unpackbits(np.frombuffer(raw, np.uint8), bitorder="little")[:n].astype(bool)
    return out


def _compact(js: dict, binary: bytes) -> tuple[dict, bytes]:
    """Drop unreferenced bufferViews (left behind when properties are replaced) and repack the buffer."""
    refs: list[tuple[dict, str]] = [(a, "bufferView") for a in js.get("accessors", []) if "bufferView" in a]
    for pt in js.get("extensions", {}).get("EXT_structural_metadata", {}).get("propertyTables", []):
        for col in pt["properties"].values():
            refs += [(col, k) for k in ("values", "stringOffsets", "arrayOffsets") if k in col]
    b = _Bin()
    remap: dict[int, int] = {}
    for obj, key in refs:
        old = obj[key]
        if old not in remap:
            bv = js["bufferViews"][old]
            remap[old] = b.add(_view_bytes(js, binary, old), bv.get("target"))
            for k in ("byteStride",):
                if k in bv:
                    b.views[remap[old]][k] = bv[k]
        obj[key] = remap[old]
    js["bufferViews"] = b.views
    data = bytes(b.data) + b"\x00" * ((-len(b.data)) % 4)
    js["buffers"][0]["byteLength"] = len(data)
    return js, data


def write_glb(js: dict, binary: bytes) -> bytes:
    raw = json.dumps(js, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    raw += b" " * ((-len(raw)) % 4)
    binary = binary + b"\x00" * ((-len(binary)) % 4)
    total = 12 + 8 + len(raw) + 8 + len(binary)
    return (struct.pack("<4sII", b"glTF", 2, total) + struct.pack("<I4s", len(raw), b"JSON") + raw
            + struct.pack("<I4s", len(binary), b"BIN\x00") + binary)


def add_properties(glb: bytes, table: int, props: dict[str, dict], values: dict[str, list],
                   enums: dict[str, dict] | None = None) -> bytes:
    """Return ``glb`` with extra (or replaced) properties in property table ``table``.

    ``props``: schema definitions of the new properties (added to the table's class);
    ``values``: one value per feature row; ``enums``: enum types the new properties use.
    Geometry and all other properties are kept byte-identical; the buffer is repacked so a
    re-run replaces earlier values without leaving orphaned buffer views. This is how
    derived planning attributes are attached to an existing tileset without re-tiling.
    """
    js, binary = read_glb(glb)
    meta = js["extensions"]["EXT_structural_metadata"]
    schema = meta["schema"]
    pt = meta["propertyTables"][table]
    cls = schema["classes"][pt["class"]]
    for name in props:
        if len(values[name]) != pt["count"]:
            raise ValueError(f"{name}: {len(values[name])} values for {pt['count']} features")
        pt["properties"].pop(name, None)
    if enums:
        schema.setdefault("enums", {}).update(enums)
    cls["properties"].update(props)
    b = _Bin()
    b.data = bytearray(binary)
    b.views = js["bufferViews"]
    tmp_schema = {"enums": schema.get("enums", {}), "classes": {pt["class"]: {"properties": props}}}
    new = _property_table(b, tmp_schema, pt["class"], [{k: values[k][i] for k in props} for i in range(pt["count"])])
    pt["properties"].update(new["properties"])
    js["bufferViews"] = b.views
    js, data = _compact(js, bytes(b.data))
    return write_glb(js, data)
