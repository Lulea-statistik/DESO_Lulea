"""Lossless annual BAS resident-side packages; SCB PxWeb API 2 (AM0210)."""
import argparse
import itertools
import json
import math
import re
from pathlib import Path
from build_education import codes, dump, request

SOURCES = {
    "status": ("TAB6680", "TAB3200", ["Kon", "Alder", "ContentsCode"]),
    "industry": ("TAB6681", "TAB3204", ["Kon", "SNI2007", "ContentsCode"]),
    "sector": ("TAB6682", "TAB3260", ["Kon", "ArbetsSektor", "ContentsCode"]),
}
ARCHIVE = {"status": "TAB5551", "industry": "TAB5199", "sector": "TAB4573"}
AGES = ["15-74", "16-64", "16-65", "16-66", "20-64", "20-65", "20-66"]
SEX = ["1+2", "1", "2"]
SNI = ["A-U+US", "A", "B+C", "D+E", "F", "G", "H", "I", "J", "K", "L", "M+N", "O", "P", "Q", "R+S+T+U", "US"]
SECTOR = ["010", "030", "550"]
STATUS = ["0000089X", "0000089W", "0000089V", "0000089Z", "0000089Y"]
REF_STATUS = ["000002NT", "000002NM", "000002NL", "000002NR", "000002NP", "000002NQ", "000002NO", "000002NU"]
DESO = re.compile(r"^(\d{4}[ABC]\d{4})(_DeSO2025)?$")
REGSO = re.compile(r"^(\d{4}R\d{3})(_RegSO2025)?$")
YEARS = [str(y) for y in range(2020, 2026)]


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def area_map(meta, level, year):
    result = {}
    new = int(year) >= 2024
    for raw in codes(meta["dimension"]["Region"]):
        if level == "reference":
            if re.fullmatch(r"\d{2}|\d{4}", raw):
                result[raw] = raw
        else:
            match = (DESO if level == "deso" else REGSO).fullmatch(raw)
            if match and bool(match[2]) == new:
                assert match[1] not in result, raw
                result[match[1]] = raw
    return dict(sorted(result.items()))


def axes_for(kind, level):
    ref = level == "reference"
    axes = {"Kon": SEX}
    if kind == "status":
        axes.update(Alder=AGES, ContentsCode=REF_STATUS if ref else STATUS)
    elif kind == "industry":
        axes.update(SNI2007=SNI, ContentsCode=["000002XI" if ref else "000008A0"])
    elif kind == "sector":
        axes.update(ArbetsSektor=SECTOR, ContentsCode=["000002XU" if ref else "000008A1"])
        if ref:
            axes["Alder"] = ["15-74"]
    if ref:
        axes["Fodelseregion"] = ["tot"]
    return axes


def expected_regions(out, level, year):
    new = int(year) >= 2024
    dv, rv = ("2025", "2025") if new else ("2018", "2020")
    deso = set(read(out / f"names-{dv}.json"))
    if level == "deso":
        return deso
    if level == "regso":
        return set(read(out / f"housing-regso-names-{rv}.json"))
    municipalities = {s[:4] for s in deso}
    return municipalities | {s[:2] for s in municipalities} | {"00"}


def validate_metadata(meta, axes, mapping, level, year, out, sample):
    assert set(meta["id"]) == {"Region", "Tid", *axes}, meta["id"]
    assert year in codes(meta["dimension"]["Tid"])
    for dim, selected in axes.items():
        assert set(selected) <= set(codes(meta["dimension"][dim])), (dim, selected)
    expected_n = 312 if level == "reference" else (3363 if level == "regso" else (6160 if int(year) >= 2024 else 5984))
    assert len(mapping) == expected_n, (level, year, len(mapping))
    if not sample:
        assert set(mapping) == expected_regions(out, level, year), (level, year, "geography coverage")


def coordinates(axes):
    return list(itertools.product(*axes.values()))


def decode(data, selection, axes, reverse):
    order = data["id"]
    assert set(order) == set(selection), (order, selection)
    dim = data["dimension"]
    orders = [codes(dim[k]) for k in order]
    assert all(set(v) == set(selection[k]) for k, v in zip(order, orders))
    assert data["size"] == list(map(len, orders))
    size = math.prod(data["size"])
    vals, flags = data["value"], data.get("status", {})
    assert isinstance(vals, (list, dict)) and (len(vals) == size if isinstance(vals, list) else all(0 <= int(k) < size for k in vals))
    assert isinstance(flags, (list, dict))
    if isinstance(flags, list):
        assert len(flags) == size
    else:
        assert all(0 <= int(k) < size for k in flags)
    idx = {c: i for i, c in enumerate(coordinates(axes))}
    rows = {k: [None] * len(idx) for k in reverse.values()}
    status = {}
    seen = set()
    for i, combo in enumerate(itertools.product(*orders)):
        rec = dict(zip(order, combo))
        code = reverse[rec["Region"]]
        col = idx[tuple(rec[k] for k in axes)]
        assert (code, col) not in seen
        seen.add((code, col))
        value = vals[i] if isinstance(vals, list) else vals.get(str(i))
        assert value is None or (type(value) in (int, float) and value >= 0 and int(value) == value), (rec, value)
        rows[code][col] = None if value is None else int(value)
        flag = flags[i] if isinstance(flags, list) else flags.get(str(i))
        if flag not in (None, ""):
            status.setdefault(code, {})[str(col)] = flag
    assert len(seen) == len(rows) * len(idx)
    return rows, status


def package(out, manifest, kind, table, meta, level, year, sample):
    mapping = area_map(meta, level, year)
    axes = axes_for(kind, level)
    validate_metadata(meta, axes, mapping, level, year, out, sample)
    if sample:
        keys = [k for k in ("00", "25", "2580") if k in mapping] if level == "reference" else [k for k in mapping if k.startswith("2580")][:2]
        assert keys
        mapping = {k: mapping[k] for k in keys}
    keys = list(mapping)
    cols = coordinates(axes)
    rows, flags, batches = {}, {}, []
    # Keep every request within SCB's cell limit. Respect the shared API rate limit via request().
    step = max(1, 90000 // len(cols))
    for off in range(0, len(keys), step):
        subset = keys[off:off + step]
        selection = {"Region": [mapping[k] for k in subset], "Tid": [year], **axes}
        result, nbytes, digest = request(table, "data", selection)
        values, status = decode(result, selection, axes, {mapping[k]: k for k in subset})
        assert not set(rows) & set(values)
        rows.update(values)
        flags.update(status)
        batches.append({"regions": len(subset), "cells": len(subset) * len(cols), "bytes": nbytes, "sha256": digest})
    assert set(rows) == set(mapping)
    payload = {"axes": axes, "axis_order": list(axes), "rows": rows, "status": flags}
    for dim, selected in axes.items():
        assert selected
    labels = {dim: {c: meta["dimension"][dim]["category"]["label"][c] for c in selected} for dim, selected in axes.items()}
    key = f"bas-{kind}-{level}-{year}"
    valid = sum(v is not None for row in rows.values() for v in row)
    cells = len(rows) * len(cols)
    assert valid > 0, (key, "all cells missing")
    info = {**dump(out / (key + ".json"), payload), "year": year, "kind": kind, "level": level, "source": table,
            "geography_version": None if level == "reference" else ("2025" if int(year) >= 2024 else ("2018" if level == "deso" else "2020")),
            "areas": len(rows), "columns": len(cols), "cells": cells, "valid": valid, "null": cells - valid,
            "empty_areas": sum(all(v is None for v in row) for row in rows.values()),
            "labels": labels, "batches": batches}
    manifest["packages"][key] = info
    print("BAS PACKAGE", key, json.dumps({k: info[k] for k in ("areas", "cells", "valid", "null", "gzip_bytes")}), flush=True)


def build(out, sample=False):
    out.mkdir(parents=True, exist_ok=True)
    manifest = {"format": "bas-resident-v1", "sample_only": sample, "years": YEARS,
                "sources": {}, "packages": {}, "archive_candidates": ARCHIVE,
                "policy": "Published resident-side counts only. No imputed values. Null and SCB cell status are preserved. Do not mix geography versions. Reference status has separate non-labour-force categories, not an identical column set. Sector 030 may differ across geography/reference tables; reconciliation is required before displaying comparisons. Published totals need not equal sums due to disclosure control.",
                "recommended_fixed_age": "20-64", "geography_break": [2023, 2024],
                "age_availability_note": "SCB adds 16-66 and 20-66 from 2026. Before 2026 small-area cells can be null and official reference cells can be published as zero; these age groups are not analytical observations before 2026. Preserve raw values but exclude these age-year combinations from analysis."}
    metadata = {}
    for table in sorted({t for pair in SOURCES.values() for t in pair[:2]}):
        meta, nbytes, digest = request(table, "metadata")
        metadata[table] = meta
        manifest["sources"][table] = {"title": meta["label"], "metadata_sha256": digest, "metadata_bytes": nbytes,
                                      "metadata": f"https://statistikdatabasen.scb.se/api/v2/tables/{table}/metadata?lang=sv"}
    yearsets = [set(codes(meta["dimension"]["Tid"])) for meta in metadata.values()]
    assert all(ys == yearsets[0] for ys in yearsets), "BAS tables have different reference years; review before publishing"
    years = sorted(yearsets[0])
    assert set(YEARS) <= set(years) and years == [str(y) for y in range(2020, int(years[-1])+1)]
    manifest["years"] = years
    for kind, (small, ref, _) in SOURCES.items():
        for table, levels in ((small, ("deso", "regso")), (ref, ("reference",))):
            meta = metadata[table]
            for year in years:
                for level in levels:
                    package(out, manifest, kind, table, meta, level, year, sample)
    (out / "bas-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--sample", action="store_true", help="Diagnostic sample, never for production")
    args = parser.parse_args()
    build(args.out, args.sample)
