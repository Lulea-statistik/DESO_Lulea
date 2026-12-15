"""Offline final audit of every archived housing value and reconciliation record."""
import gzip
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

ROOT=Path("site/data")
OUT=Path("browser-results")
OUT.mkdir(exist_ok=True)
def read(name):return json.loads((ROOT/name).read_text())
def total(values):return sum(values) if all(v is not None for v in values) else None
def delta(a,b):return [x-y if x is not None and y is not None else None for x,y in zip(a,b)]
def summary(rows):
    v=[n for r in rows for n in r if n is not None]
    return {"comparable_cells":len(v),"nonzero_cells":sum(n!=0 for n in v),"max_absolute_difference":max(map(abs,v),default=None),"sum_absolute_difference":sum(map(abs,v))}
m=read("housing-manifest.json")
a=read("housing-audit.json")
r=read("housing-reconciliation.json")
years=m["years"]
assert years==list(map(str,range(2015,int(years[-1])+1)))
assert int(years[-1])>=2025
assert set(r["years"])==set(years)
assert set(a["sources"])==set(m["sources"])=={"TAB6258","TAB6638"}
assert set(m["packages"])=={f"housing-{level}-{y}" for y in years for level in ("deso","regso")}|{"housing-regso-names-2020","housing-regso-names-2025"}
names={v:read(f"names-{v}.json") for v in ("2018","2025")}
regso={v:read(f"housing-regso-names-{v}.json") for v in ("2020","2025")}
assert all(len(p)==3363 and len({k[:4] for k in p})==290 for p in regso.values())
assert len(names["2018"])==5984 and len(names["2025"])==6160
packs={}
raw_bytes=gzip_bytes=0
for key,info in m["packages"].items():
    raw=(ROOT/(key+".json")).read_bytes();packed=(ROOT/(key+".bin")).read_bytes()
    assert gzip.decompress(packed)==raw
    assert hashlib.sha256(raw).hexdigest()==info["sha256"]
    assert len(raw)==info["raw_bytes"] and len(packed)==info["gzip_bytes"]
    packs[key]=json.loads(raw)
    assert len(packs[key])==info["areas"]
    raw_bytes+=len(raw);gzip_bytes+=len(packed)
assert a["packages"]==len(packs)
for table,source in m["sources"].items():
    assert set(source["categories"])=={"bostadsrätt","hyresrätt","äganderätt","uppgift saknas"}
    sy=source["years"];audit=a["sources"][table]
    assert audit["years"]==sy
    regions=audit["regions"]
    assert audit["tested_cells"]==len(regions)*len(sy)*4
    for level,lookup in (("deso",names[source["deso_version"]]),("regso",regso[source["regso_version"]])):
        tested={code for lev,code in regions.values() if lev==level}
        assert {k for k in lookup if k.startswith("2580")}<=tested
        assert tested<=set(lookup)
    assert sum(b["cells"] for b in source["api_batches"])==sum(len(packs[f"housing-{lev}-{y}"])*4 for y in sy for lev in ("deso","regso"))
coverage=[];reconciled=[]
for y in years:
    table,source=next((k,s) for k,s in m["sources"].items() if y in s["years"])
    dv,rv=("2018","2020") if int(y)<=2023 else ("2025","2025")
    assert (source["deso_version"],source["regso_version"])==(dv,rv)
    cats=source["categories"]
    indices=[cats.index(c) for c in r["categories"]]
    groups={}
    for level,lookup,version in (("deso",names[dv],dv),("regso",regso[rv],rv)):
        key=f"housing-{level}-{y}";rows=packs[key];info=m["packages"][key]
        assert set(rows)==set(lookup)
        assert info["source"]==table and info["geography_version"]==version and info["expected_areas"]==len(rows)
        assert all(len(v)==4 and all(x is None or type(x) is int and x>=0 for x in v) for v in rows.values())
        valid=[sum(v[i] is not None for v in rows.values()) for i in range(4)]
        missing=[len(rows)-n for n in valid]
        assert valid==info["valid_by_category"] and missing==info["null_by_category"]
        assert info["source_rows"]==4*len(rows) and info["identical_duplicates"]==0 and info["absent_cells_in_observed_areas"]==0
        assert info["lulea_valid_by_category"]==[sum(v[i] is not None for k,v in rows.items() if k.startswith("2580")) for i in range(4)]
        by=defaultdict(list)
        for k,v in rows.items():by[k[:4]].append([v[i] for i in indices])
        assert len(by)==290
        groups[level]={k:[total([v[i] for v in rr]) for i in range(4)] for k,rr in by.items()}
        complete=[total(v) for v in rows.values() if None not in v]
        coverage.append({"year":y,"level":level,"areas":len(rows),"valid_cells":sum(valid),"missing_cells":sum(missing),"zero_cells":sum(v==0 for row in rows.values() for v in row),"complete_areas":len(complete),"zero_total_areas":complete.count(0),"share_eligible_areas":sum(v>0 for v in complete),"raw_bytes":info["raw_bytes"],"gzip_bytes":info["gzip_bytes"]})
    archived=r["years"][y]["municipalities"]
    assert set(archived)==set(groups["deso"])==set(groups["regso"])
    for k,item in archived.items():
        d,g=groups["deso"][k],groups["regso"][k];ref=item["municipal_reference"]
        assert len(ref)==4 and all(v is None or type(v) is int and v>=0 for v in ref)
        assert item["deso"]==d and item["regso"]==g
        assert item["deso_minus_regso"]==delta(d,g)
        assert item["deso_minus_reference"]==delta(d,ref)
        assert item["regso_minus_reference"]==delta(g,ref)
        assert item["totals"]=={"deso":total(d),"regso":total(g),"municipal_reference":total(ref)}
    sums={key:summary([item[key] for item in archived.values()]) for key in ("deso_minus_regso","deso_minus_reference","regso_minus_reference")}
    assert sums==r["years"][y]["summary"]
    assert r["years"][y]["lulea"]==archived["2580"]
    reconciled.append({"year":y,"municipalities":len(archived),"summary":sums,"lulea":archived["2580"]})
report={"format":"housing-final-audit-v1","years":years,"packages":len(packs),"cells":sum(c["valid_cells"]+c["missing_cells"] for c in coverage),"valid_cells":sum(c["valid_cells"] for c in coverage),"missing_cells":sum(c["missing_cells"] for c in coverage),"raw_bytes":raw_bytes,"gzip_bytes":gzip_bytes,"reduction_pct":100*(1-gzip_bytes/raw_bytes),"api_tested_cells":sum(s["tested_cells"] for s in a["sources"].values()),"coverage":coverage,"reconciliation":reconciled,"policy":"All stored counts and geographic coverage verified offline; archived municipal reference totals are not independently fetched during a snapshot-only build. Differences from municipal references remain diagnostic and source values are never modified."}
(OUT/"housing-final-audit.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
print("HOUSING FINAL AUDIT",json.dumps({k:v for k,v in report.items() if k not in ("coverage","reconciliation")},ensure_ascii=False),flush=True)
print("HOUSING FINAL RECONCILIATION",json.dumps({"municipal_years":len(years)*290,"deso_regso_nonzero":sum(x["summary"]["deso_minus_regso"]["nonzero_cells"] for x in reconciled),"max_reference_difference":max((x["summary"]["deso_minus_reference"]["max_absolute_difference"] or 0) for x in reconciled),"lulea_reference_nonzero":sum(v!=0 for x in reconciled for v in x["lulea"]["deso_minus_reference"] if v is not None)},ensure_ascii=False),flush=True)
