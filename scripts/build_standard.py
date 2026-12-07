import csv, io, json, math, re, sys, zipfile
from pathlib import Path
from collections import defaultdict, Counter

out=Path(sys.argv[2]); out.mkdir(parents=True,exist_ok=True)
ages=["totalt ålder","0-19 år","20-64 år","20-65 år","65+ år","66+ år"]
measures=["Låg ekonomisk standard, procent","Hög ekonomisk standard, procent","Antal personer totalt"]
data=defaultdict(dict)
audit=defaultdict(Counter)
coverage=defaultdict(set)
local=defaultdict(set)
seen=set()
with zipfile.ZipFile(sys.argv[1]) as z, z.open("TAB6685_sv.csv") as f, io.TextIOWrapper(f,encoding="cp1252",newline="") as src:
    reader=csv.reader(src)
    assert next(reader)==["region","ålder","år","tabellinnehåll","Låg resp. hög ekonomisk standard"]
    for row in reader:
        region,age,year,measure,value=map(str.strip,row)
        if not re.fullmatch(r"[0-9]{4}[ABC][0-9]{4}",region):
            audit[year]["excluded"]+=1
            continue
        assert age in ages and measure in measures and re.fullmatch(r"20[0-9]{2}",year)
        audit[year]["rows"]+=1
        if value=="..":
            audit[year]["missing"]+=1
            continue
        v=float(value.replace(",","."))
        assert math.isfinite(v) and v>=0 and (v<=100 if measure!=measures[2] else v.is_integer()),row
        key=(year,region,age,measure)
        assert key not in seen,key
        seen.add(key)
        index=ages.index(age)*3+measures.index(measure)
        data[year].setdefault(region,[None]*18)[index]=int(v) if v.is_integer() else v
        audit[year]["valid"]+=1
        coverage[year,age,measure].add(region)
        if region.startswith("2580"): local[year,age,measure].add(region)
assert sorted(data)==[str(y) for y in range(2011,2025)]
manifest={"source":"SCB TAB6685","years":sorted(data),"ages":ages,"measures":measures,"audit":{}}
for year,regions in sorted(data.items()):
    assert len(regions)<= (6160 if year=="2024" else 5984)
    assert sum(c.startswith("2580") for c in regions)<= (48 if year=="2024" else 46)
    assert audit[year]["rows"]==audit[year]["missing"]+audit[year]["valid"]
    assert sum(v is not None for row in regions.values() for v in row)==audit[year]["valid"]
    report={**audit[year],"deso":len(regions),"lulea":sum(c.startswith("2580") for c in regions),"coverage":[{"age":a,"measure":m,"deso":len(coverage[year,a,m]),"lulea":len(local[year,a,m])} for a in ages for m in measures]}
    manifest["audit"][year]=report
    (out/f"standard-{year}.json").write_text(json.dumps(regions,ensure_ascii=False,separators=(",",":")),encoding="utf-8")
    print(year,json.dumps(report,ensure_ascii=False),flush=True)
(out/"standard-manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,separators=(",",":")),encoding="utf-8")
print("Standard data bytes:",sum(p.stat().st_size for p in out.glob("standard-*.json")),flush=True)
