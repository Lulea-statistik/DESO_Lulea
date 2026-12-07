import csv, json, math, sys
from pathlib import Path
from collections import Counter
root = Path(sys.argv[1])
m = json.loads((root / "data/manifest.json").read_text(encoding="utf-8"))
assert (root / "index.html").is_file()
assert len(m["components"]) == 17 and len(m["measures"]) == 3
for year in m["years"]:
    n = 0
    for sex in m["sexes"]:
        seen = set()
        axes = {}
        with (root / "data" / f"{year}-{sex}.csv").open(encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                key = (r["region"], r["component"], r["measure"])
                assert key not in seen, key
                seen.add(key)
                assert math.isfinite(float(r["value"]))
                assert r["component"] in m["components"] and r["measure"] in m["measures"]
                if r["measure"] == "Medelvärde för samtliga, tkr" and r["component"] in ("löneinkomst", "nettoinkomst"):
                    axes.setdefault(r["region"], set()).add(r["component"])
        n += len(seen)
        pairs = [k for k,v in axes.items() if len(v)==2]
        local = sum(k.startswith("2580") for k in pairs)
        assert pairs and local
        print(year, sex, "default scatter pairs:", len(pairs), "Lulea:", local, flush=True)
    assert n == m["audit"][year]["valid"], (year,n)
print("All partitions validated.")
