import csv,io,zipfile,json,sys,re
from pathlib import Path
from collections import defaultdict,Counter
from decimal import Decimal
archive=Path(sys.argv[1]);out=Path(sys.argv[2])
measures=["Kvartil 1, andel personer, procent","Kvartil 2, andel personer, procent","Kvartil 3, andel personer, procent","Kvartil 4, andel personer, procent","Medianvärde, tkr","Medelvärde, tkr","Antal personer totalt"]
packs=defaultdict(dict);refs={};seen=set();missing=Counter();valid=Counter()
years=set();excluded=0
with zipfile.ZipFile(archive) as z,z.open("TAB6684_sv.csv") as raw,io.TextIOWrapper(raw,encoding="cp1252",newline="") as src:
    reader=csv.reader(src)
    assert next(reader)==["region","år","tabellinnehåll","Ekonomisk standard, andel av befolkningen per inkomstklass"]
    for region,year,measure,value in reader:
        region,year,measure,value=(s.strip() for s in (region,year,measure,value))
        if region!="00 Riket" and not re.fullmatch(r"[0-9]{4}[ABC][0-9]{4}",region):
            excluded+=1;continue
        i=measures.index(measure);years.add(year)
        key=(year,region,i);assert key not in seen,key;seen.add(key)
        if value=="..":
            missing[year]+=1;continue
        v=Decimal(value.replace(",","."))
        assert v.is_finite(),key
        if i<4:assert 0<=v<=100,key
        if i==6:assert v>=0 and v==v.to_integral_value(),key
        n=int(v) if v==v.to_integral_value() else float(v)
        assert Decimal(str(n))==v,key
        row=refs.setdefault(year,[None]*7) if region=="00 Riket" else packs[year].setdefault(region,[None]*7)
        row[i]=n;valid[year]+=1
assert years==set(map(str,range(2011,2025)))
audit={}
for year in sorted(years):
    version="2025" if int(year)>=2024 else "2018"
    names=json.loads((out/f"names-{version}.json").read_text())
    rows=packs[year]
    assert set(rows)<=set(names),(year,sorted(set(rows)-set(names)))
    assert refs[year][:4]==[25]*4
    coverage=[sum(row[i] is not None for row in rows.values()) for i in range(7)]
    local=[sum(row[i] is not None for k,row in rows.items() if k.startswith("2580")) for i in range(7)]
    assert local==[48 if version=="2025" else 46]*7
    assert sum(coverage)+sum(v is not None for v in refs[year])==valid[year]
    sums=Counter(sum(row[:4]) for row in rows.values() if all(v is not None for v in row[:4]))
    assert all(99<=s<=101 for s in sums),(year,sums)
    dest=out/f"quartiles-{year}.json"
    dest.write_text(json.dumps(rows,separators=(",",":"),allow_nan=False),encoding="utf-8")
    assert json.loads(dest.read_text())==rows
    audit[year]={"geography_version":version,"geometry_count":len(names),"deso_with_values":len(rows),"valid_by_measure":coverage,"missing_by_measure":[len(names)-n for n in coverage],"lulea_valid":local,"quartile_sum_counts":dict(sums),"source_missing_rows_including_riket":missing[year]}
    print(year,audit[year],flush=True)
manifest={"source":"SCB TAB6684","format":"indexed-json-v1","years":sorted(years),"measures":measures,"national_reference":refs,"audit":audit,"excluded_non_deso_non_riket_rows":excluded}
(out/"quartiles-manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,allow_nan=False),encoding="utf-8")
print("Quartile package bytes",sum(p.stat().st_size for p in out.glob("quartiles-*.json")),flush=True)
