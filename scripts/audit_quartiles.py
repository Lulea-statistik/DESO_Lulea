import csv,io,zipfile,json,re,sys,math
from collections import Counter,defaultdict
from pathlib import Path
archive=Path(sys.argv[1])
measures=["Kvartil 1, andel personer, procent","Kvartil 2, andel personer, procent","Kvartil 3, andel personer, procent","Kvartil 4, andel personer, procent","Medianvärde, tkr","Medelvärde, tkr","Antal personer totalt"]
rows=defaultdict(dict);counts=Counter();missing=Counter();regions=set();years=set()
with zipfile.ZipFile(archive) as z:
    member=next(n for n in z.namelist() if n.lower().endswith(".csv"))
    print("Archive member",member,"bytes",z.getinfo(member).file_size,flush=True)
    with z.open(member) as raw,io.TextIOWrapper(raw,encoding="cp1252",newline="") as src:
        reader=csv.reader(src);header=next(reader);print("Header",header,flush=True)
        assert len(header)==4,header
        fields=[s.strip().lower() for s in header]
        ri=fields.index("region");yi=fields.index("år");mi=fields.index("tabellinnehåll")
        vi=next(i for i in range(4) if i not in (ri,yi,mi))
        for line in reader:
            region,year,measure,value=(line[i].strip() for i in (ri,yi,mi,vi))
            assert measure in measures,measure
            years.add(year);regions.add(region);counts[measure]+=1
            if value=="..":missing[measure]+=1;continue
            v=float(value.replace(",", "."));assert math.isfinite(v)
            if measure in measures[:4]:assert 0<=v<=100,(region,year,measure,v)
            if measure==measures[-1]:assert v>=0 and v.is_integer()
            key=(year,region);assert measure not in rows[key],(key,measure)
            rows[key][measure]=v
assert years==set(map(str,range(2011,2025))),years
report={"source":"SCB TAB6684","header":header,"years":sorted(years),"regions":len(regions),"rows":sum(counts.values()),"measure_rows":dict(counts),"missing":dict(missing),"coverage":{}}
for year in sorted(years):
    expected=6160 if year=="2024" else 5984
    deso={r:v for (y,r),v in rows.items() if y==year and re.fullmatch(r"[0-9]{4}[ABC][0-9]{4}",r)}
    complete=[sum(v[m] for m in measures[:4]) for v in deso.values() if all(m in v for m in measures[:4])]
    coverage={m:sum(m in v for v in deso.values()) for m in measures}
    local={m:sum(m in v for r,v in deso.items() if r.startswith("2580")) for m in measures}
    national_candidates={r:v for (y,r),v in rows.items() if y==year and r.lower() in ("00","riket","sverige","00 riket")}
    item={"deso_with_values":len(deso),"expected_geometries":expected,"lulea_with_values":sum(r.startswith("2580") for r in deso),"coverage":coverage,"lulea_coverage":local,"complete_quartile_groups":len(complete),"quartile_sum_min":min(complete,default=None),"quartile_sum_max":max(complete,default=None),"quartile_sum_outside_99_8_100_2":sum(abs(v-100)>0.2000001 for v in complete),"national_candidates":national_candidates}
    assert len(deso)<=expected
    report["coverage"][year]=item
    print(year,item,flush=True)
report["non_deso_examples"]=sorted(r for r in regions if not re.fullmatch(r"[0-9]{4}[ABC][0-9]{4}",r))[:30]
Path("quartiles-audit.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
print("Audit complete",report["rows"],"rows",flush=True)
