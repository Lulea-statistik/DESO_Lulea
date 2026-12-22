"""Final BAS release audit: payloads, UI projections and static routing.

The build has already run check_bas_packages and the live/archived numeric audit.
This gate independently checks the exact browser files without a new API request.
"""
import gzip
import hashlib
import itertools
import json
import math
from pathlib import Path
from html.parser import HTMLParser

ROOT=Path("site/data")
OUT=Path("browser-results")
KINDS=("status","industry","sector")
LEVELS=("deso","regso","reference")
AGES=("15-74","16-64","16-65","16-66","20-64","20-65","20-66")
SEX=("1+2","1","2")
RATES=("000002NN","000002NK","000002NS")
PAGES=("index.html","ekonomisk-standard.html","inkomstfordelning.html","demografi.html","bostadsbestand.html","utbildningsniva.html","arbetsmarknad.html","tidsutveckling.html","kartor.html","korrelationer.html","korrelationstabell.html")

def read(path):
    return json.loads(path.read_text(encoding="utf-8"))

def payload_audit(root):
    m=read(root/"bas-manifest.json");ui=read(root/"bas-ui.json");years=m["years"]
    assert m["format"]=="bas-resident-v1" and m["sample_only"] is False
    assert years==list(map(str,range(2020,int(years[-1])+1))) and int(years[-1])>=2025
    assert set(m["packages"])=={f"bas-{kind}-{level}-{year}" for kind,level,year in itertools.product(KINDS,LEVELS,years)}
    assert ui["years"]==years and set(ui["availability"])==set(years)
    names={v:set(read(root/f"names-{v}.json")) for v in ("2018","2025")}
    coverage=[];rates=[];regso_by_version={}
    for year in years:
        version="2025" if int(year)>=2024 else "2018"
        deso=names[version];mun={k[:4] for k in deso};counties={k[:2] for k in deso}
        assert len(deso)==(6160 if version=="2025" else 5984) and len(mun)==290 and len(counties)==21
        reference=mun|counties|{"00"}
        for kind,level in itertools.product(KINDS,LEVELS):
            key=f"bas-{kind}-{level}-{year}";info=m["packages"][key]
            raw=(root/(key+".json")).read_bytes();packed=(root/(key+".bin")).read_bytes()
            assert gzip.decompress(packed)==raw and hashlib.sha256(raw).hexdigest()==info["sha256"]
            assert (len(raw),len(packed))==(info["raw_bytes"],info["gzip_bytes"])
            p=json.loads(raw);rows=p["rows"]
            if level=="deso":assert set(rows)==deso
            elif level=="reference":assert set(rows)==reference
            else:
                assert len(rows)==3363 and {k[:4] for k in rows}==mun
                regso=regso_by_version.setdefault(version,set(rows));assert regso==set(rows)
            width=math.prod(len(p["axes"][axis]) for axis in p["axis_order"])
            assert all(len(r)==width and all(v is None or type(v) is int and v>=0 for v in r) for r in rows.values())
            v=sum(x is not None for r in rows.values() for x in r);n=len(rows)*width;z=sum(x==0 for r in rows.values() for x in r)
            assert (n,v,n-v)==(info["cells"],info["valid"],info["null"])
            coverage.append({"year":year,"kind":kind,"level":level,"areas":len(rows),"valid":v,"null":n-v,"zero":z,"raw_bytes":len(raw),"gzip_bytes":len(packed)})
            if kind=="status":
                codes=p["axes"]["ContentsCode"];pop=codes[-1]
                coords=list(itertools.product(*(p["axes"][d] for d in p["axis_order"])))
                indices={tuple(c):i for i,c in enumerate(coords)}
                for age in AGES:
                    def col(cc):
                        selection={"Kon":"1+2","Alder":age,"ContentsCode":cc,"Fodelseregion":"tot"}
                        ix=indices[tuple(selection[d] for d in p["axis_order"])]
                        return [r[ix] for r in rows.values()]
                    def stats(c):return {"non_null":sum(x is not None for x in c),"positive":sum(x is not None and x>0 for x in c),"zero":sum(x==0 for x in c)}
                    population=col(pop);stats_pop=stats(population)
                    analytical=not(age in ("16-66","20-66") and int(year)<2026) and stats_pop["positive"]>0
                    national=population[list(rows).index("00")] if level=="reference" else sum(population) if None not in population else None
                    expected={"areas":len(rows),"non_null":stats_pop["non_null"],"positive":stats_pop["positive"],"national_population":national,"coverage_by_measure":{cc:stats(col(cc)) for cc in codes},"analytical":analytical}
                    assert ui["availability"][year][level][age]==expected,(year,level,age)
        raw=(root/f"bas-rates-{year}.json").read_bytes()
        packed=(root/f"bas-rates-{year}.bin").read_bytes()
        assert gzip.decompress(packed)==raw
        rate=json.loads(raw)
        assert rate["columns"]==[list(c) for c in itertools.product(SEX,AGES,RATES)]
        assert set(rate["regions"])==reference
        assert all(len(row)==len(rate["columns"]) and all(len(v)==1 and (v[0] is None or type(v[0]) in (int,float) and math.isfinite(v[0]) and 0<=v[0]<=100) for v in row) for row in rate["regions"].values())
        valid=sum(v[0] is not None for row in rate["regions"].values() for v in row)
        rates.append({"year":year,"cells":len(reference)*len(rate["columns"]),"valid":valid,"null":len(reference)*len(rate["columns"])-valid,"raw_bytes":len(raw),"gzip_bytes":len(packed)})
    return {"years":years,"packages":len(coverage),"cells":sum(c["valid"]+c["null"] for c in coverage),"valid_cells":sum(c["valid"] for c in coverage),"null_cells":sum(c["null"] for c in coverage),"zero_cells":sum(c["zero"] for c in coverage),"raw_bytes":sum(c["raw_bytes"] for c in coverage),"gzip_bytes":sum(c["gzip_bytes"] for c in coverage),"official_rate_cells":sum(c["cells"] for c in rates),"coverage":coverage,"rates":rates}

class Links(HTMLParser):
    def __init__(self):super().__init__();self.nav=False;self.nav_links=[];self.links=[];self.scripts=[]
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if tag=="nav":self.nav=True
        if tag=="a":
            href=attrs.get("href","");self.links.append(href)
            if self.nav:self.nav_links.append(href)
        if tag=="script" and "src" in attrs:self.scripts.append(attrs["src"])
    def handle_endtag(self,tag):
        if tag=="nav":self.nav=False

def audit(root=ROOT,site=Path("site")):
    report=payload_audit(root);years=report["years"]
    m=read(root/"bas-manifest.json");a=read(root/"bas-audit.json");r=read(root/"bas-reconciliation.json");rates=read(root/"bas-reference-rates.json");ui=read(root/"bas-ui.json")
    assert a["format"]=="bas-audit-v1" and r["format"]=="bas-reconciliation-v1" and rates["format"]=="bas-reference-rates-v1"
    assert a["manifest_sha256"]==hashlib.sha256((root/"bas-manifest.json").read_bytes()).hexdigest()
    assert a["rates_sha256"]==hashlib.sha256((root/"bas-reference-rates.json").read_bytes()).hexdigest()
    assert set(a["packages"])==set(m["packages"]) and all(v["mismatches"]==0 and v["package_sha256"]==m["packages"][k]["sha256"] for k,v in a["packages"].items())
    assert set(r["years"])==set(rates["years"])==set(years)
    for year in years:
        assert ui["availability"][year]==r["years"][year]["availability"]
        annual=read(root/f"bas-rates-{year}.json");source=rates["years"][year]
        assert annual=={"columns":source["columns"],"regions":{k:[[v[0]] for v in row] for k,row in source["regions"].items()}}
    geo=read(site/"geo"/"manifest.json")
    for v,n in (("2018",5984),("2025",6160)):
        assert (geo[v]["source_epsg"],geo[v]["geojson_epsg"],geo[v]["count"])==(3006,4326,n)
    for page in PAGES:
        parser=Links();parser.feed((site/page).read_text(encoding="utf-8"))
        assert set(parser.nav_links)==set(PAGES),(page,parser.nav_links)
        if page=="arbetsmarknad.html":assert {f"{p}?source=bas" for p in ("kartor.html","tidsutveckling.html","korrelationer.html")}<=set(parser.links)
        if page in ("arbetsmarknad.html","kartor.html","tidsutveckling.html","korrelationer.html","korrelationstabell.html"):assert parser.scripts.index("bas.js")<parser.scripts.index("explorer.js")
    report.update(format="bas-final-audit-v1",archived_api_tested_cells=sum(v["tested"] for v in a["packages"].values()),archived_api_mismatches=0,navigation_pages=list(PAGES),reduction_pct=100*(1-report["gzip_bytes"]/report["raw_bytes"]),policy="Exact browser payloads, projections, archived reconciliation and API provenance. Existing numeric audit runs before this gate. No new API queries in snapshot-only builds; residuals are diagnostic; null is not zero.")
    OUT.mkdir(exist_ok=True)
    (OUT/"bas-final-audit.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print("BAS FINAL AUDIT",json.dumps({k:v for k,v in report.items() if k not in ("coverage","rates")},ensure_ascii=False),flush=True)

if __name__=="__main__":audit()
