"""Offline integrity checks for all annual BAS packages."""
import gzip
import hashlib
import json
import sys
from pathlib import Path
from build_bas import SOURCES, YEARS, axes_for, coordinates, expected_regions, read

def check(root):
    m = read(root / "bas-manifest.json")
    assert m["format"] == "bas-resident-v1" and m["sample_only"] is False
    years = m["years"]
    assert set(YEARS) <= set(years) and years == [str(y) for y in range(2020, int(years[-1])+1)]
    assert set(m["sources"]) == {t for pair in SOURCES.values() for t in pair[:2]}
    expected = {f"bas-{kind}-{level}-{year}" for kind in SOURCES for level in ("deso", "regso", "reference") for year in years}
    assert set(m["packages"]) == expected
    total = {"packages": len(expected), "cells": 0, "valid": 0, "null": 0, "raw_bytes": 0, "gzip_bytes": 0}
    for key, info in m["packages"].items():
        _, kind, level, year = key.split("-")
        assert (kind, level, year) == (info["kind"], info["level"], info["year"])
        assert info["source"] == SOURCES[kind][level == "reference"]
        version = None if level == "reference" else ("2025" if int(year) >= 2024 else ("2018" if level == "deso" else "2020"))
        assert info["geography_version"] == version
        raw = (root / (key + ".json")).read_bytes()
        packed = (root / (key + ".bin")).read_bytes()
        assert gzip.decompress(packed) == raw
        assert hashlib.sha256(raw).hexdigest() == info["sha256"]
        assert (len(raw), len(packed)) == (info["raw_bytes"], info["gzip_bytes"])
        obj = json.loads(raw)
        axes = axes_for(kind, level)
        assert obj["axis_order"] == list(axes) and obj["axes"] == axes
        width = len(coordinates(axes))
        rows = obj["rows"]
        assert set(rows) == expected_regions(root, level, year)
        assert all(len(row) == width and all(v is None or type(v) is int and v >= 0 for v in row) for row in rows.values())
        assert set(obj["status"]) <= set(rows)
        assert all(0 <= int(col) < width and flag not in (None, "") for flags in obj["status"].values() for col, flag in flags.items())
        valid = sum(v is not None for row in rows.values() for v in row)
        cells = len(rows) * width
        assert (info["areas"], info["columns"], info["cells"], info["valid"], info["null"]) == (len(rows), width, cells, valid, cells-valid)
        assert info["empty_areas"] == sum(all(v is None for v in row) for row in rows.values())
        assert sum(b["cells"] for b in info["batches"]) == cells
        assert sum(b["regions"] for b in info["batches"]) == len(rows)
        assert all(set(info["labels"][dim]) == set(codes) for dim, codes in axes.items())
        for field in ("cells", "valid", "null", "raw_bytes", "gzip_bytes"):
            total[field] += info[field]
    out = Path("browser-results")
    out.mkdir(exist_ok=True)
    (out / "bas-package-integrity.json").write_text(json.dumps(total, indent=2))
    print("BAS PACKAGE INTEGRITY", json.dumps(total), flush=True)

if __name__ == "__main__":
    check(Path(sys.argv[1]))
