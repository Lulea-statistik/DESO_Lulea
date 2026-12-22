"""Offline audit of verified education packages, all archived API checks and geography reconciliation."""
import gzip, hashlib, json
from collections import defaultdict
from pathlib import Path
from html.parser import HTMLParser

ROOT=Path("site/data")
OUT=Path("browser-results")
OUT.mkdir(exist_ok=True)
def read(name):return json.loads((ROOT/name).read_text(encoding="utf-8"))
def total(v):return sum(v) if all(x is not None for x in v) else None
def delta(a,b):return [x-y if x is not None and y is not None else None for x,y in zip(a,b)]
def summary(rows):
    v=[n for r in rows for n in r if n is not None]
    return {"comparable_cells":len(v),"nonzero_cells":sum(n!=0 for n in v),"max_absolute_difference":max(map(abs,v),default=None),"sum_absolute_difference":sum(map(abs,v))}
def aggregate(rows,prefix):
    groups=defaultdict(list)
    for code,row in rows.items():groups[code[:prefix] if prefix else "00"].append(row)
    return {k:[total([r[i] for r in rr]) for i in range(5)] for k,rr in groups.items()}
def sample(keys,level):
    if level=="reference":return set(keys)
    by=defaultdict(list)
    for k in sorted(keys):by[k[:2]].append(k)
    return {k for k in keys if k.startswith("2580")}|{k for kk in by.values() for k in (kk[0],kk[-1])}

m=read("education-manifest.json")
a=read("education-audit.json")
r=read("education-reconciliation.json")
years=m["years"]
assert years==list(map(str,range(2015,int(years[-1])+1))) and int(years[-1])>=2025
assert a["format"]=="education-api-audit-v1" and r["format"]=="education-reconciliation-v1"
assert set(a["sources"])==set(m["sources"])=={"TAB5956","TAB6534"}
assert set(r["years"])==set(years) and r["category_roles"]==m["category_roles"]
assert a["mismatches"]==0
geo=json.loads(Path("site/geo/manifest.json").read_text())
names={v:read(f"names-{v}.json") for v in ("2018","2025")}
regso={v:read(f"housing-regso-names-{v}.json") for v in ("2020","2025")}
for v,n in (("2018",5984),("2025",6160)):
    assert geo[v]["source_epsg"]==3006 and geo[v]["geojson_epsg"]==4326
    assert geo[v]["count"]==len(names[v])==n
    assert len({k[:4] for k in names[v]})==290
assert all(len(p)==3363 and len({k[:4] for k in p})==290 for p in regso.values())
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
assert len(packs)==3*len(years)+2
for table,src in m["sources"].items():
    audit=a["sources"][table];sy=src["years"]
    assert audit["years"]==sy and audit["mismatches"]==0
    assert set(audit["selected_codes"])=={"deso","regso","reference"}
    for level in ("deso","regso","reference"):
        keys=set(packs[f"education-{level}-{sy[0]}"])
        selected=sample(keys,level)
        assert selected==set(audit["selected_codes"][level])
        assert len(audit["selected_codes"][level])==len(selected)
        assert all(set(packs[f"education-{level}-{y}"])==keys for y in sy)
        assert audit["tested_by_level"][level]==len(sy)*5*len(selected)
        assert audit["null_by_level"][level]==sum(v is None for y in sy for k in selected for v in packs[f"education-{level}-{y}"][k])
    assert audit["tested_cells"]==sum(audit["tested_by_level"].values())
assert a["tested_cells"]==sum(s["tested_cells"] for s in a["sources"].values())

coverage=[];reconciled=[]
for y in years:
    table,src=next((k,s) for k,s in m["sources"].items() if y in s["years"])
    dv,rv=("2018","2020") if int(y)<=2023 else ("2025","2025")
    age="25–64" if int(y)<=2022 else "25–65"
    assert (src["deso_version"],src["regso_version"],src["age_by_year"][y])==(dv,rv,age)
    ref=packs[f"education-reference-{y}"]
    municipalities={k for k in ref if len(k)==4}
    counties={k for k in ref if len(k)==2 and k!="00"}
    assert len(municipalities)==290 and len(counties)==21 and set(ref)==municipalities|counties|{"00"}
    assert municipalities=={k[:4] for k in names[dv]} and counties=={k[:2] for k in names[dv]}
    by={}
    for level,lookup,version in (("deso",names[dv],dv),("regso",regso[rv],rv),("reference",src["reference_labels"],None)):
        key=f"education-{level}-{y}";rows=packs[key];info=m["packages"][key]
        assert set(rows)==set(lookup)
        assert (info["source"],info["geography_version"],info["age_group"])==(table,version,age)
        assert all(len(row)==5 and all(v is None or type(v) is int and v>=0 for v in row) for row in rows.values())
        valid=[sum(row[i] is not None for row in rows.values()) for i in range(5)]
        missing=[len(rows)-n for n in valid]
        assert valid==info["valid_by_category"] and missing==info["null_by_category"]
        assert info["expected_areas"]==len(rows) and info["source_rows"]==5*len(rows)
        complete=[total(row) for row in rows.values() if None not in row]
        coverage.append({"year":y,"age_group":age,"level":level,"areas":len(rows),"valid_cells":sum(valid),"missing_cells":sum(missing),"zero_cells":sum(v==0 for row in rows.values() for v in row),"complete_areas":len(complete),"zero_total_areas":complete.count(0),"share_eligible_areas":sum(v>0 for v in complete),"raw_bytes":info["raw_bytes"],"gzip_bytes":info["gzip_bytes"]})
        if level!="reference":by[level]={**aggregate(rows,4),**aggregate(rows,2),**aggregate(rows,0)}
    mun={k:ref[k] for k in municipalities}
    by["municipal_reference"]={**aggregate(mun,4),**aggregate(mun,2),**aggregate(mun,0)}
    assert all(set(v)==set(ref) for v in by.values())
    archived=r["years"][y]
    assert archived["age_group"]==age and set(archived["references"])==set(ref)
    results={}
    for k in ref:
        d,g,p,s=by["deso"][k],by["regso"][k],ref[k],by["municipal_reference"][k]
        results[k]={"deso":d,"regso":g,"published_reference":p,"sum_municipal_reference":s,"deso_minus_regso":delta(d,g),"deso_minus_reference":delta(d,p),"regso_minus_reference":delta(g,p),"municipal_sum_minus_reference":delta(s,p),"totals":{"deso":total(d),"regso":total(g),"published_reference":total(p)}}
        assert results[k]==archived["references"][k],(y,k)
    comparisons=("deso_minus_regso","deso_minus_reference","regso_minus_reference","municipal_sum_minus_reference")
    stats={level:{key:summary([results[k][key] for k in keys]) for key in comparisons} for level,keys in (("municipality",municipalities),("county",counties),("national",{"00"}))}
    assert stats==archived["summary"]
    reconciled.append({"year":y,"summary":stats,"lulea":results["2580"],"national":results["00"]})

# Static navigation verification plus direct-link routing (also exercised in Chromium).
class Links(HTMLParser):
    def __init__(self):super().__init__();self.nav=False;self.nav_links=[];self.links=[]
    def handle_starttag(self,tag,attrs):
        if tag=="nav":self.nav=True
        if tag=="a":
            href=dict(attrs).get("href","");self.links.append(href)
            if self.nav:self.nav_links.append(href)
    def handle_endtag(self,tag):
        if tag=="nav":self.nav=False
pages=["index.html","ekonomisk-standard.html","inkomstfordelning.html","demografi.html","bostadsbestand.html","utbildningsniva.html","arbetsmarknad.html","tidsutveckling.html","kartor.html","korrelationer.html","korrelationstabell.html"]
for page in pages:
    parser=Links();parser.feed(Path("site",page).read_text(encoding="utf-8"))
    assert set(parser.nav_links)==set(pages),(page,parser.nav_links)
    if page=="arbetsmarknad.html":
        assert "kartor.html?source=bas" in parser.links
    if page=="utbildningsniva.html":
        assert {f"{p}?source=education" for p in ("tidsutveckling.html","kartor.html","korrelationer.html")}<=set(parser.links)
report={"format":"education-final-audit-v1","years":years,"packages":len(packs),"cells":sum(c["valid_cells"]+c["missing_cells"] for c in coverage),"valid_cells":sum(c["valid_cells"] for c in coverage),"missing_cells":sum(c["missing_cells"] for c in coverage),"raw_bytes":raw_bytes,"gzip_bytes":gzip_bytes,"reduction_pct":100*(1-gzip_bytes/raw_bytes),"archived_api_tested_cells":a["tested_cells"],"archived_api_mismatches":a["mismatches"],"reference_years":{"municipality":len(years)*290,"county":len(years)*21,"national":len(years)},"navigation_pages":pages,"coverage":coverage,"reconciliation":reconciled,"policy":"Offline exact audit of all packages and archived reconciliation. API checks reused from verified snapshot in code-only builds; no independent producer or new SCB request. Source discrepancies stay diagnostic. Null never means zero."}
(OUT/"education-final-audit.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
print("EDUCATION FINAL AUDIT",json.dumps({k:v for k,v in report.items() if k not in ("coverage","reconciliation")},ensure_ascii=False),flush=True)
print("EDUCATION FINAL RECONCILIATION",json.dumps({"lulea_reference_nonzero_cells":sum(v!=0 for x in reconciled for v in x["lulea"]["deso_minus_reference"] if v is not None),"national_reference_nonzero_cells":sum(v!=0 for x in reconciled for v in x["national"]["deso_minus_reference"] if v is not None),"latest_lulea":reconciled[-1]["lulea"],"latest_national":reconciled[-1]["national"]},ensure_ascii=False),flush=True)
