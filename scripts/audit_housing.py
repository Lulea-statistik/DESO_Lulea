"""Separate SCB API queries to spot-check stored housing packages by area code."""
import gzip
import hashlib
import itertools
import json
import sys
import time
import urllib.request
from collections import defaultdict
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
    return sorted(set(keys[:2] + keys[-2:] + local))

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

def sums_by_municipality(rows, width):
    by_municipality = defaultdict(list)
    for code, values in rows.items():
        assert len(values) == width
        assert all(v is None or (type(v) is int and v >= 0) for v in values)
        by_municipality[code[:4]].append(values)
    return {
        municipality: [sum(r[i] for r in group) if all(r[i] is not None for r in group) else None
                       for i in range(width)]
        for municipality, group in by_municipality.items()
    }

def delta(a, b):
    return [x-y if x is not None and y is not None else None for x,y in zip(a,b)]

def complete_total(values):
    return sum(values) if all(v is not None for v in values) else None

def summary(deltas):
    differences = [v for row in deltas for v in row if v is not None]
    return {"comparable_cells": len(differences), "nonzero_cells": sum(v != 0 for v in differences),
            "max_absolute_difference": max(map(abs, differences), default=None),
            "sum_absolute_difference": sum(map(abs, differences))}

# Separate municipal table, same statistical producer. Never use reconciliation
# to overwrite source values: differences may reflect geographic coverage.
meta = request(BASE + "TAB824/metadata?lang=sv")
dims = meta["dimension"]
others = set(meta["id"]) - {"Region", "Tid", "ContentsCode"}
assert len(others) == 2, meta["id"]
tenure_names = {"hyresrätt", "bostadsrätt", "äganderätt", "uppgift saknas"}
def labelmap(dim):
    out = {}
    for code in codes(dim):
        label = normalise_label(dim["category"]["label"][code])
        assert label not in out, label
        out[label] = code
    return out
tenure_matches = [k for k in others if tenure_names <= set(labelmap(dims[k]))]
assert len(tenure_matches) == 1, (others, tenure_matches)
tenure = tenure_matches[0]
house = (others - {tenure}).pop()
house_labels = labelmap(dims[house])
assert set(house_labels) == {"småhus", "flerbostadshus", "övriga hus", "specialbostäder"}, house_labels
category_order = sorted(tenure_names)
tenure_codes = [labelmap(dims[tenure])[label] for label in category_order]
house_codes = codes(dims[house])
municipality_codes = [c for c in codes(dims["Region"]) if len(c) == 4 and c.isdigit()]
assert len(municipality_codes) == 290 and "2580" in municipality_codes
years = manifest["years"]
assert set(years) <= set(codes(dims["Tid"]))
query = {"Region": municipality_codes, "Tid": years, tenure: tenure_codes, house: house_codes}
if "ContentsCode" in dims:
    query["ContentsCode"] = codes(dims["ContentsCode"])
    assert len(query["ContentsCode"]) == 1
assert len(municipality_codes) * len(years) * len(tenure_codes) * len(house_codes) <= 150000
api = request(BASE + "TAB824/data?lang=sv&outputFormat=json-stat2", query)
order = api["id"]
assert set(order) == set(query)
for k in order:
    assert set(codes(api["dimension"][k])) == set(query[k])
values = api["value"]
ref_cells = defaultdict(dict)
for i, combo in enumerate(itertools.product(*(codes(api["dimension"][k]) for k in order))):
    record = dict(zip(order, combo))
    value = values.get(str(i)) if isinstance(values, dict) else values[i]
    assert value is None or (type(value) in (int,float) and value >= 0 and int(value) == value)
    key = (record["Tid"], record["Region"], record[tenure])
    assert record[house] not in ref_cells[key]
    ref_cells[key][record[house]] = None if value is None else int(value)
assert len(ref_cells) == len(years)*len(municipality_codes)*len(tenure_codes)
references = {}
for year in years:
    references[year] = {}
    for municipality in municipality_codes:
        row = []
        for cat_code in tenure_codes:
            cells = ref_cells[(year, municipality, cat_code)]
            assert set(cells) == set(house_codes)
            row.append(complete_total(list(cells.values())))
        references[year][municipality] = row

reconciliation = {"format": "housing-reconciliation-v1",
    "categories": category_order,
    "reference_table": "TAB824 (BO0104T04)",
    "policy": "No imputation. A sum is null if any included component is null. DeSO/RegSO and municipal reference differences are diagnostics, not automatically errors or proof of comparability. Source counts are never adjusted.",
    "years": {}}
for year in years:
    source = next(s for s in manifest["sources"].values() if year in s["years"])
    indices = [list(map(normalise_label, source["categories"])).index(cat) for cat in category_order]
    grouped = {}
    for level in ("deso", "regso"):
        rows = packs[f"housing-{level}-{year}"]
        grouped[level] = sums_by_municipality({k: [r[i] for i in indices] for k,r in rows.items()}, len(indices))
        assert set(grouped[level]) == set(municipality_codes), (year, level, set(municipality_codes)-set(grouped[level]))
    comparisons = {}
    for municipality in sorted(municipality_codes):
        a,b,r = grouped["deso"][municipality], grouped["regso"][municipality], references[year][municipality]
        comparisons[municipality] = {"deso": a, "regso": b, "municipal_reference": r,
            "deso_minus_regso": delta(a,b), "deso_minus_reference": delta(a,r), "regso_minus_reference": delta(b,r),
            "totals": {"deso": complete_total(a), "regso": complete_total(b), "municipal_reference": complete_total(r)}}
    stats = {k: summary([row[k] for row in comparisons.values()]) for k in
             ("deso_minus_regso", "deso_minus_reference", "regso_minus_reference")}
    reconciliation["years"][year] = {"municipalities": comparisons, "summary": stats, "lulea": comparisons["2580"]}
    print("Housing reconciliation", year, json.dumps({"summary": stats, "lulea": comparisons["2580"]}, ensure_ascii=False), flush=True)
(root / "housing-reconciliation.json").write_text(json.dumps(reconciliation, ensure_ascii=False, separators=(",", ":"), allow_nan=False))
print("Housing municipal reconciliation complete", len(years), "years", flush=True)

