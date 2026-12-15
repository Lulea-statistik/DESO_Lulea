"""Separate SCB API queries to spot-check stored housing packages by area code."""
import gzip
import hashlib
import itertools
import json
import sys
import time
import urllib.request
from pathlib import Path
from build_housing import DESO, REGSO, normalise_label

BASE = "https://statistikdatabasen.scb.se/api/v2/tables/"
root = Path(sys.argv[1])
manifest = json.loads((root / "housing-manifest.json").read_text())
def request(url, selection=None):
    body = None if selection is None else json.dumps({"selection": [
        {"variableCode": k, "valueCodes": v} for k, v in selection.items()
    ]}).encode()
    headers = {"Accept": "application/json", "User-Agent": "DeSO-Lulea housing audit"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    for attempt in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=body, headers=headers), timeout=120) as r:
                return json.load(r)
        except (OSError, ValueError):
            if attempt == 4:
                raise
            time.sleep(2 ** (attempt + 1))

def codes(dim):
    index = dim["category"]["index"]
    return sorted(index, key=index.get) if isinstance(index, dict) else index

def sample(keys):
    keys = sorted(keys)
    local = [k for k in keys if k.startswith("2580")]
    assert local
    return sorted(set(keys[:2] + keys[-2:] + local[:2] + local[-2:]))

packs = {}
for key, info in manifest["packages"].items():
    raw = (root / (key + ".json")).read_bytes()
    compressed = (root / (key + ".bin")).read_bytes()
    assert gzip.decompress(compressed) == raw
    assert hashlib.sha256(raw).hexdigest() == info["sha256"]
    assert len(raw) == info["raw_bytes"] and len(compressed) == info["gzip_bytes"]
    packs[key] = json.loads(raw)
    assert len(packs[key]) == info["areas"]

results = {}
for table, src in manifest["sources"].items():
    meta = request(BASE + table + "/metadata?lang=sv")
    dims = meta["dimension"]
    other = set(meta["id"]) - {"Region", "Tid", "ContentsCode"}
    assert len(other) == 1, (table, other)
    cat = other.pop()
    labels = dims[cat]["category"]["label"]
    by_label = {normalise_label(label): code for code, label in labels.items()}
    cats = [by_label[normalise_label(label)] for label in src["categories"]]
    selected = {}
    years = src["years"]
    region_codes = codes(dims["Region"])
    for level, pattern in (("deso", DESO), ("regso", REGSO)):
        available = set.intersection(*(set(packs[f"housing-{level}-{y}"]) for y in years))
        chosen = set(sample(available))
        for code in region_codes:
            match = pattern.fullmatch(code)
            if match and match.group(1).upper() in chosen:
                assert code not in selected
                selected[code] = (level, match.group(1).upper())
        assert {k for lev, k in selected.values() if lev == level} == chosen
    query = {"Region": list(selected), cat: cats, "Tid": years}
    if "ContentsCode" in dims:
        contents = codes(dims["ContentsCode"])
        assert len(contents) == 1
        query["ContentsCode"] = contents
    api = request(BASE + table + "/data?lang=sv&outputFormat=json-stat2", query)
    order = api["id"]
    assert set(order) == set(query)
    for k in order:
        assert set(codes(api["dimension"][k])) == set(query[k])
    values = api["value"]
    tested = 0
    nulls = 0
    for i, combo in enumerate(itertools.product(*(codes(api["dimension"][k]) for k in order))):
        row = dict(zip(order, combo))
        level, code = selected[row["Region"]]
        stored = packs[f"housing-{level}-{row['Tid']}"][code][cats.index(row[cat])]
        actual = values.get(str(i)) if isinstance(values, dict) else values[i]
        assert stored == actual, (table, row, stored, actual)
        tested += 1
        nulls += actual is None
    assert tested == len(selected) * len(cats) * len(years)
    results[table] = {"tested_cells": tested, "null_cells": nulls, "regions": selected, "years": years}
    print(table, results[table], flush=True)

report = {"method": "Separate, smaller SCB PxWeb API 2.0 queries compared with API-derived packages; checks extraction, ordering and serialization, not independent source accuracy. All package SHA256 and gzip round trips verified.", "packages": len(packs), "sources": results}
(root / "housing-audit.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
print("Housing numeric spot checks passed", flush=True)
