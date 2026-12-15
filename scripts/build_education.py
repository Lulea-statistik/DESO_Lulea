"""Build lossless, code-keyed annual SCB education-level packages via PxWeb API 2."""
import gzip
import hashlib
import itertools
import json
import re
import sys
import time
import urllib.parse
import urllib.request
import urllib.error
from collections import defaultdict
from pathlib import Path

BASE = "https://statistikdatabasen.scb.se/api/v2/tables/"
SOURCES = (
    ("TAB5956", "UtbSUNBefDesoRegso", "2018", "2020", 2015, 2023),
    ("TAB6534", "UtbSUNBefDesoRegsoN", "2025", "2025", 2024, None),
)
DESO = re.compile(r"^([0-9]{4}[ABC][0-9]{4})(?:_DeSO2025)?$", re.IGNORECASE)
REGSO = re.compile(r"^([0-9]{4}R[0-9]{3})(?:_RegSO2025)?$", re.IGNORECASE)

def normalise_label(value):
    return " ".join(value.split()).casefold()

def codes(dim):
    index = dim["category"]["index"]
    return sorted(index, key=index.get) if isinstance(index, dict) else list(index)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def dump(path, obj):
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    compressed = gzip.compress(raw, compresslevel=9, mtime=0)
    path.write_bytes(raw)
    path.with_suffix(".bin").write_bytes(compressed)
    assert json.loads(raw) == obj
    assert gzip.decompress(path.with_suffix(".bin").read_bytes()) == raw
    return {"raw_bytes": len(raw), "gzip_bytes": len(compressed), "sha256": sha(raw)}

def request(table, endpoint, selection=None):
    query = {"lang": "sv"}
    if selection is not None:
        query["outputFormat"] = "json-stat2"
    url = BASE + table + "/" + endpoint + "?" + urllib.parse.urlencode(query)
    body = None if selection is None else json.dumps({"selection": [
        {"variableCode": k, "valueCodes": v} for k, v in selection.items()
    ]}).encode("utf-8")
    headers = {"Accept": "application/json", "User-Agent": "DeSO-Lulea education builder"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    for attempt in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=body, headers=headers), timeout=180) as r:
                raw = r.read()
            if selection is not None:
                time.sleep(.65)
            return json.loads(raw), len(raw), sha(raw)
        except urllib.error.HTTPError as e:
            print("SCB HTTP", e.code, url, e.read(1200).decode(errors="replace"), flush=True)
            if e.code not in (408, 429, 500, 502, 503, 504) or attempt == 4:
                raise
            time.sleep(5 * (attempt + 1))
        except (OSError, ValueError):
            if attempt == 4:
                raise
            time.sleep(5 * (attempt + 1))

def get_regions(dim, dv, rv, expected_deso):
    by_level = defaultdict(dict)
    labels = dim["category"]["label"]
    for raw in codes(dim):
        dm, rm = DESO.fullmatch(raw), REGSO.fullmatch(raw)
        if dm:
            level, code = "deso", dm.group(1).upper()
            assert "_deso2025" not in raw.casefold() or dv == "2025"
        elif rm:
            level, code = "regso", rm.group(1).upper()
            assert "_regso2025" not in raw.casefold() or rv == "2025"
        else:
            level, code = "reference", raw
        assert code not in by_level[level], (level, code, raw)
        by_level[level][code] = {"api_code": raw, "label": labels[raw]}
    assert set(by_level["deso"]) == expected_deso, (
        "DeSO coverage", len(by_level["deso"]), len(expected_deso),
        sorted(expected_deso - set(by_level["deso"]))[:20],
        sorted(set(by_level["deso"]) - expected_deso)[:20])
    assert 3000 <= len(by_level["regso"]) <= 4000, ("RegSO coverage", len(by_level["regso"]))
    assert any(k.startswith("2580") for k in by_level["regso"])
    return by_level

def category_role(label):
    """Recognize the published SUN grouping without depending on punctuation."""
    v=normalise_label(label)
    if v.startswith("förgymnasial"):return "pre_secondary"
    if v.startswith("gymnasial"):return "secondary"
    if v.startswith("eftergymnasial"):
        if "3" in v and ("kortare" in v or "mindre" in v):return "post_secondary_short"
        if "3" in v and any(w in v for w in ("längre","mer","minst")):return "post_secondary_long"
    if ("saknas" in v or "okänd" in v) and not v.startswith(("förgymnasial","gymnasial","eftergymnasial")):
        return "unknown"
    raise ValueError(("Unrecognized SCB education category",label))

ROLES=("pre_secondary","secondary","post_secondary_short","post_secondary_long","unknown")

def build_source(out, manifest, table, px, dv, rv, first, last):
    names = json.loads((out / f"names-{dv}.json").read_text(encoding="utf-8"))
    expected = set(names)
    assert len(expected) == (5984 if dv == "2018" else 6160)
    meta, _, meta_sha = request(table, "metadata")
    dims = meta["dimension"]
    other = set(meta["id"]) - {"Region", "Tid", "ContentsCode"}
    assert len(other) == 1, (table, meta["id"])
    cat = other.pop()
    labels = dims[cat]["category"]["label"]
    all_codes=codes(dims[cat])
    print(table,"published education labels",labels,flush=True)
    by_role={category_role(labels[k]):k for k in all_codes}
    assert len(all_codes)==len(by_role)==5 and set(by_role)==set(ROLES),(table,labels)
    cat_codes=[by_role[r] for r in ROLES]
    cats=[labels[k] for k in cat_codes]
    years = sorted(codes(dims["Tid"]))
    end = last if last is not None else max(map(int, years))
    assert end >= (2025 if last is None else first)
    assert years == list(map(str, range(first, end + 1))), (table, years)
    regions = get_regions(dims["Region"], dv, rv, expected)
    # Verify both levels against already validated geographic code sets.
    regso_names=json.loads((out / f"housing-regso-names-{rv}.json").read_text(encoding="utf-8"))
    assert set(regions["regso"])==set(regso_names),(table,"RegSO coverage differs from verified housing geography")
    refs=regions["reference"]
    assert {k for k in refs if re.fullmatch(r"[0-9]{4}",k)}=={k[:4] for k in expected},(table,"municipal reference coverage")
    assert "00" in refs and len([k for k in refs if re.fullmatch(r"[0-9]{2}",k) and k!="00"])==21,(table,"national/county reference coverage")
    content = {}
    if "ContentsCode" in dims:
        contents = codes(dims["ContentsCode"])
        assert len(contents) == 1, (table, contents)
        content["ContentsCode"] = contents
    print(table, "years", years, "categories", cats, "coverage",
          {k: len(v) for k, v in regions.items()}, flush=True)
    manifest["years"].extend(years)
    src = {
        "pxweb_table": px, "years": years, "categories": cats,
        "category_codes": cat_codes, "category_roles": list(ROLES), "deso_version": dv, "regso_version": rv,
        "age_by_year": {y: "25–64" if int(y)<=2022 else "25–65" for y in years},
        "api_metadata": BASE + table + "/metadata?lang=sv",
        "api_metadata_sha256": meta_sha,
        "api_download_bytes": 0, "api_batches": []
    }
    manifest["sources"][table] = src
    name_key = f"education-regso-names-{rv}"
    regso_names = {code: entry["label"] for code, entry in sorted(regions["regso"].items())}
    manifest["packages"][name_key] = {
        **dump(out / (name_key + ".json"), regso_names), "source": table,
        "areas": len(regso_names), "level": "regso-names", "geography_version": rv
    }
    for level, version in (("deso", dv), ("regso", rv), ("reference", None)):
        mapping = regions[level]
        if not mapping:
            continue
        if level == "reference":
            src["reference_labels"] = {code: entry["label"] for code, entry in sorted(mapping.items())}
        keys = sorted(mapping)
        reverse = {entry["api_code"]: code for code, entry in mapping.items()}
        assert len(reverse) == len(mapping)
        rows = {y: {} for y in years}
        seen = set()
        for offset in range(0, len(keys), 250):
            batch = keys[offset:offset+250]
            query = {"Region": [mapping[k]["api_code"] for k in batch], cat: cat_codes, "Tid": years, **content}
            n_cells = 1
            for values_requested in query.values():
                n_cells *= len(values_requested)
            assert n_cells <= 120000
            data, nbytes, raw_sha = request(table, "data", query)
            src["api_download_bytes"] += nbytes
            src["api_batches"].append({"level": level, "offset": offset, "cells": n_cells, "sha256": raw_sha})
            order = data["id"]
            dd = data["dimension"]
            assert set(order) == set(query), (table, order, query.keys())
            for key in order:
                assert set(codes(dd[key])) == set(query[key]), (table, level, key)
            values = data["value"]
            assert data["size"] == [len(codes(dd[key])) for key in order]
            if isinstance(values, list):
                assert len(values) == n_cells
            else:
                assert isinstance(values, dict) and all(0 <= int(k) < n_cells for k in values)
            for i, combo in enumerate(itertools.product(*(codes(dd[k]) for k in order))):
                record = dict(zip(order, combo))
                code, year = reverse[record["Region"]], record["Tid"]
                index = cat_codes.index(record[cat])
                value = values.get(str(i)) if isinstance(values, dict) else values[i]
                assert value is None or (type(value) in (int, float) and value >= 0 and int(value) == value), (table, record, value)
                key = (year, code, index)
                assert key not in seen, (table, level, key)
                seen.add(key)
                rows[year].setdefault(code, [None] * len(cats))[index] = None if value is None else int(value)
            print(table, level, offset + len(batch), "/", len(keys), flush=True)
        assert len(seen) == len(keys) * len(years) * len(cats), (table, level, "missing API cells")
        for year in years:
            package = dict(sorted(rows[year].items()))
            assert set(package) == set(keys)
            valid = [sum(row[i] is not None for row in package.values()) for i in range(len(cats))]
            local = [sum(row[i] is not None for code, row in package.items() if code.startswith("2580")) for i in range(len(cats))]
            key = f"education-{level}-{year}"
            info = {
                **dump(out / (key + ".json"), package), "source": table, "year": year,
                "level": level, "geography_version": version, "age_group": "25–64" if int(year)<=2022 else "25–65", "areas": len(package),
                "expected_areas": len(keys), "valid_by_category": valid, "lulea_valid_by_category": local,
                "source_rows": len(package) * len(cats), "null_by_category": [len(package) - n for n in valid],
                "identical_duplicates": 0, "absent_cells_in_observed_areas": 0
            }
            manifest["packages"][key] = info
            print(key, info, flush=True)

def build(out):
    out.mkdir(parents=True, exist_ok=True)
    manifest = {
        "format": "education-level-v1", "years": [], "sources": {}, "packages": {},
        "policy": "Original SCB population counts by education level (SUN) from PxWeb API 2. Missing cells are null, never zero-filled. The category unknown education is a published count, not a missing cell. No derived totals or rates are stored. Area codes, not names, are authoritative. Do not mix DeSO and RegSO. The age population changes in 2023, and geography changes in 2024.",
        "reference_time": "Calendar year",
        "age_groups": {"through_2022":"25–64", "from_2023":"25–65"},
        "breaks": [{"between":[2022,2023],"reason":"Age group changes from 25–64 to 25–65"},
                   {"between":[2023,2024],"reason":"DeSO and RegSO geography changes"}],
        "source_note": "SCB reports that persons not geographically assignable below municipality level are allocated to central urban areas; education levels may include completed studies without an examination. See the table footnotes.",
        "category_roles": list(ROLES),
        "geography": {"through_2023": {"deso": "2018", "regso": "2020"},
                      "from_2024": {"deso": "2025", "regso": "2025"}}
    }
    for source in SOURCES:
        build_source(out, manifest, *source)
    assert manifest["years"] == sorted(set(manifest["years"]))
    assert set(manifest["packages"])=={f"education-{level}-{year}" for year in manifest["years"] for level in ("deso","regso","reference")}|{"education-regso-names-2020","education-regso-names-2025"}
    (out / "education-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Education build complete:", len(manifest["packages"]), "packages", flush=True)

if __name__ == "__main__":
    assert len(sys.argv) == 2, "Usage: build_education.py site/data"
    build(Path(sys.argv[1]))
