import csv, io, zipfile, re, sys, json, math, collections
from pathlib import Path
from contextlib import ExitStack

out = Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
stats = collections.defaultdict(collections.Counter)
regions = collections.defaultdict(set)
lulea = collections.defaultdict(set)
excluded = collections.Counter()
components, measures, sexes = set(), set(), set()
years = set()
with zipfile.ZipFile(sys.argv[1]) as z, z.open("TAB6683_sv.csv") as raw, io.TextIOWrapper(raw, encoding="cp1252", newline="") as src, ExitStack() as stack:
    reader = csv.reader(src)
    assert next(reader) == ["region", "inkomstkomponent", "kön", "år", "tabellinnehåll", "Inkomststruktur nettoinkomst"]
    writers = {}
    for i, (region, component, sex, year, measure, value) in enumerate(reader, 1):
        region, component, sex, year, measure, value = (s.strip() for s in (region, component, sex, year, measure, value))
        if not re.fullmatch(r"[0-9]{4}[ABC][0-9]{4}", region):
            excluded[year] += 1
            continue
        assert re.fullmatch(r"20[0-9]{2}", year), year
        assert sex in ("män", "kvinnor", "totalt"), sex
        years.add(year)
        components.add(component)
        measures.add(measure)
        sexes.add(sex)
        stats[year]["rows"] += 1
        if value == "..":
            stats[year]["missing"] += 1
            continue
        number = float(value.replace(",", "."))
        assert math.isfinite(number), value
        key = (year, sex)
        if key not in writers:
            f = stack.enter_context((out / f"{year}-{sex}.csv").open("w", encoding="utf-8", newline=""))
            writers[key] = csv.writer(f)
            writers[key].writerow(["region", "component", "measure", "value"])
        writers[key].writerow([region, component, measure, value.replace(",", ".")])
        stats[year]["valid"] += 1
        regions[year].add(region)
        if region.startswith("2580"):
            lulea[year].add(region)
        if i % 1000000 == 0:
            print("Source rows:", i, flush=True)
assert len(components) == 17 and len(measures) == 3 and len(sexes) == 3
assert years and all(regions[y] and lulea[y] for y in years)
assert all(stats[y]["rows"] == stats[y]["missing"] + stats[y]["valid"] for y in years)
manifest = {"source": "SCB TAB6683", "years": sorted(years), "components": sorted(components), "measures": sorted(measures), "sexes": sorted(sexes), "audit": {y: {**stats[y], "deso_with_values": len(regions[y]), "lulea_with_values": len(lulea[y]), "excluded_non_deso_rows": excluded[y]} for y in sorted(years)}}
(out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(manifest, ensure_ascii=False, indent=2), flush=True)
