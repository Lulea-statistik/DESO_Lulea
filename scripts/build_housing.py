"""Build lossless annual SCB housing-tenure packages for DeSO and RegSO."""
import csv
import gzip
import hashlib
import io
import json
import re
import sys
import zipfile
import time
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

SOURCES = (
    ("TAB6258", "BO0104T10N", "2018", "2020", 2015, 2023),
    ("TAB6638", "BO0104T01N2", "2025", "2025", 2024, None),
)
DESO = re.compile(r"^([0-9]{4}[ABC][0-9]{4})(?:_DeSO2025)?(?:\s.*)?$")
REGSO = re.compile(r"^([0-9]{4}R[0-9]{3})(?:_RegSO2025)?(?:\s.*)?$")
MISSING = {"", "..", ".", "...", "-"}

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

def normalise_label(value):
    return " ".join(value.split()).casefold()

def region_metadata(table, deso_version, regso_version):
    url = f"https://statistikdatabasen.scb.se/api/v2/tables/{table}/metadata?lang=sv"
    for attempt in range(5):
        try:
            request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "DeSO-Lulea housing builder"})
            with urllib.request.urlopen(request, timeout=90) as response:
                meta = json.load(response)
            break
        except (OSError, ValueError):
            if attempt == 4:
                raise
            time.sleep(2 ** (attempt + 1))
    region = meta["dimension"]["Region"]["category"]
    labels = region["label"]
    lookup = defaultdict(set)
    expected_regso = set()
    for code, label in labels.items():
        dm, rm = DESO.fullmatch(code), REGSO.fullmatch(code)
        if dm:
            level, canonical = "deso", dm.group(1)
            assert "_DeSO2025" not in code or deso_version == "2025"
        elif rm:
            level, canonical = "regso", rm.group(1)
            assert "_RegSO2025" not in code or regso_version == "2025"
            expected_regso.add(canonical)
        else:
            level, canonical = "reference", code
        for alias in (code, label, canonical):
            lookup[normalise_label(alias)].add((level, canonical))
    print(table, "SCB metadata RegSO count", len(expected_regso),
          "RegSO samples", [(k, v) for k, v in labels.items() if REGSO.fullmatch(k)][:5], flush=True)
    assert 3000 <= len(expected_regso) <= 4000, (table, "metadata RegSO coverage", len(expected_regso))
    return lookup, expected_regso

def read_source(archive, table, deso_version, regso_version, first, last, expected_deso):
    region_lookup, expected_regso = region_metadata(table, deso_version, regso_version)
    with zipfile.ZipFile(archive) as z:
        matches = [n for n in z.namelist() if Path(n).name.casefold() == (table + "_sv.csv").casefold()]
        assert len(matches) == 1, (table, z.namelist())
        raw = z.read(matches[0])
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252")
    dialect = csv.Sniffer().sniff(text[:16384], delimiters=",;\t")
    reader = csv.reader(io.StringIO(text, newline=""), dialect)
    header = [s.strip().casefold() for s in next(reader)]
    print(table, "CSV header", header, flush=True)
    required = ["region", "upplåtelseform", "år"]
    assert all(header.count(k) == 1 for k in required), (table, header)
    extras = [i for i, h in enumerate(header) if h not in required and h != "tabellinnehåll"]
    assert len(extras) == 1, (table, header)
    value_index = extras[0]
    ri, ci, yi = (header.index(k) for k in required)
    measure_index = header.index("tabellinnehåll") if "tabellinnehåll" in header else None
    data = defaultdict(lambda: defaultdict(dict))
    source_labels = defaultdict(dict)
    categories, years, measures = set(), set(), set()
    missing, duplicates = Counter(), Counter()
    source_rows = Counter()
    for line, fields in enumerate(reader, 2):
        if not fields or not any(s.strip() for s in fields):
            continue
        assert len(fields) == len(header), (table, line, fields)
        region, category, year, value = (fields[i].strip() for i in (ri, ci, yi, value_index))
        assert re.fullmatch(r"20[0-9]{2}", year), (table, line, year)
        assert int(year) >= first and (last is None or int(year) <= last), (table, year)
        assert region and category
        if measure_index is not None:
            measures.add(fields[measure_index].strip())
        years.add(year)
        categories.add(category)
        matches = region_lookup.get(normalise_label(region), set())
        if len(matches) == 1:
            level, code = next(iter(matches))
        else:
            dm, rm = DESO.fullmatch(region), REGSO.fullmatch(region)
            if dm and dm.group(1) in expected_deso:
                level, code = "deso", dm.group(1)
            elif rm and rm.group(1) in expected_regso:
                level, code = "regso", rm.group(1)
            else:
                raise ValueError((table, "unresolved or ambiguous CSV region", region, sorted(matches)))
        if level == "deso":
            assert code in expected_deso, (table, year, "unknown DeSO", code)
        elif level == "regso":
            assert code in expected_regso, (table, year, "unknown RegSO", code)
        old_label = source_labels[level].setdefault(code, region)
        assert old_label == region, (table, level, code, old_label, region)
        if value in MISSING:
            number = None
            missing[(year, level, value)] += 1
        else:
            assert re.fullmatch(r"[0-9]+", value), (table, line, value)
            number = int(value)
        key = (year, level)
        cells = data[key].setdefault(code, {})
        source_rows[key] += 1
        if category in cells:
            assert cells[category] == number, (table, year, level, code, category, "conflicting duplicate")
            duplicates[key] += 1
        cells[category] = number
    if measure_index is not None:
        assert len(measures) == 1, (table, measures)
    assert {c.casefold() for c in categories} == {"hyresrätt", "bostadsrätt", "äganderätt", "uppgift saknas"}, (table, categories)
    # The fourth category must be read from SCB, not assumed to be a published total.
    categories = sorted(categories, key=str.casefold)
    end = last if last is not None else max(map(int, years))
    assert end >= (2025 if last is None else first)
    assert years == set(map(str, range(first, end + 1))), (table, sorted(years))
    print(table, "categories", categories, "years", sorted(years), flush=True)
    assert set(source_labels['regso']) == expected_regso, (table, 'RegSO codes missing', sorted(expected_regso - set(source_labels['regso']))[:20])
    return data, source_labels, categories, sorted(years), missing, duplicates, source_rows

def build(archives, out):
    out.mkdir(parents=True, exist_ok=True)
    manifest = {
        "format": "housing-tenure-v1", "years": [], "sources": {}, "packages": {},
        "policy": "Original SCB counts by tenure; missing values are null, never zero-filled. "
                  "Categories are source-specific. No invented total. Do not mix DeSO and RegSO "
                  "or compare areas across the 2023/2024 geography break without verification.",
        "reference_time": "31 December of each year",
        "geography": {"through_2023": {"deso": "2018", "regso": "2020"},
                      "from_2024": {"deso": "2025", "regso": "2025"}}
    }
    for archive, (table, px, dv, rv, first, last) in zip(archives, SOURCES):
        names = json.loads((out / f"names-{dv}.json").read_text(encoding="utf-8"))
        expected = set(names)
        assert len(expected) == (5984 if dv == "2018" else 6160)
        data, labels, cats, years, missing, duplicates, source_rows = read_source(
            archive, table, dv, rv, first, last, expected)
        manifest["years"].extend(years)
        manifest["sources"][table] = {
            "pxweb_table": px, "years": years, "categories": cats,
            "deso_version": dv, "regso_version": rv,
            "archive": f"https://www.statistikdatabasen.scb.se/Resources/PX/bulk/ssd/sv/{table}_sv.zip",
            "archive_sha256": sha(Path(archive).read_bytes())
        }
        regso_codes = set(labels["regso"])
        # Guard against accidental loss of an entire regional level.
        assert 3000 <= len(regso_codes) <= 4000, (table, "RegSO coverage", len(regso_codes))
        name_key = f"housing-regso-names-{rv}"
        manifest["packages"][name_key] = {
            **dump(out / (name_key + ".json"), dict(sorted(labels["regso"].items()))),
            "source": table, "areas": len(regso_codes), "level": "regso-names", "geography_version": rv
        }
        for year in years:
            for level, version, expected_codes in (("deso", dv, expected), ("regso", rv, regso_codes),
                                                    ("reference", None, None)):
                source = data.get((year, level), {})
                if level == "reference" and not source:
                    continue
                if expected_codes is not None:
                    assert set(source) <= expected_codes, (table, year, level)
                    assert len(source) >= .95 * len(expected_codes), (table, year, level, len(source))
                    assert any(c.startswith("2580") for c in source), (table, year, level, "Lulea missing")
                    if level == "deso":
                        assert {c for c in source if c.startswith("2580")} == {
                            c for c in expected_codes if c.startswith("2580")}, (table, year, "Lulea DeSO coverage")
                rows = {code: [cells.get(cat) for cat in cats] for code, cells in sorted(source.items())}
                # Assert exact round trip for every observed source cell; absent and published missing
                # values are distinguished in the coverage/marker audit, not converted to zero.
                for code, cells in source.items():
                    assert all(rows[code][cats.index(cat)] == value for cat, value in cells.items())
                valid = [sum(row[i] is not None for row in rows.values()) for i in range(len(cats))]
                lulea_valid = [sum(row[i] is not None for code, row in rows.items()
                                   if code.startswith("2580")) for i in range(len(cats))]
                observed = sum(len(cells) for cells in source.values())
                assert observed + duplicates[(year, level)] == source_rows[(year, level)]
                key = f"housing-{level}-{year}"
                info = {
                    **dump(out / (key + ".json"), rows), "source": table, "year": year,
                    "level": level, "geography_version": version, "areas": len(rows),
                    "expected_areas": len(expected_codes) if expected_codes is not None else None,
                    "valid_by_category": valid, "lulea_valid_by_category": lulea_valid,
                    "source_rows": source_rows[(year, level)], "identical_duplicates": duplicates[(year, level)],
                    "absent_cells_in_observed_areas": len(rows) * len(cats) - observed,
                    "missing_markers": {v: n for (y, lev, v), n in missing.items() if y == year and lev == level},
                }
                manifest["packages"][key] = info
                print(key, info, flush=True)
    assert manifest["years"] == sorted(set(manifest["years"]))
    (out / "housing-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Housing build complete:", len(manifest["packages"]), "packages", flush=True)

if __name__ == "__main__":
    assert len(sys.argv) == 4, "Usage: build_housing.py TAB6258.zip TAB6638.zip site/data"
    build([Path(sys.argv[1]), Path(sys.argv[2])], Path(sys.argv[3]))
