import csv, io, json, re, urllib.request, zipfile, time
from pathlib import Path
from collections import Counter, defaultdict
TABLES={"TAB6568":"household","TAB6571":"background","TAB6572":"birth_region","TAB6570":"civil_status","TAB6574":"age"}
BASE="https://www.statistikdatabasen.scb.se/Resources/PX/bulk/ssd/sv/"
DESO=re.compile(r"^[0-9]{4}[ABC][0-9]{4}$")
out=Path("demographic-audit");out.mkdir(exist_ok=True)
report={};totals={};categories={}
for table,topic in TABLES.items():
    for attempt in range(3):
        try:
            req=urllib.request.Request(BASE+table+"_sv.zip",headers={"User-Agent":"DeSO statistical source audit"})
            with urllib.request.urlopen(req,timeout=180) as response:raw=response.read()
            break
        except Exception:
            if attempt==2:raise
            time.sleep(3*(attempt+1))
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        members=[n for n in z.namelist() if n.lower().endswith(".csv")]
        assert len(members)==1,(table,members)
        data=z.read(members[0])
    try: decoded=data.decode("utf-8-sig");encoding="utf-8-sig"
    except UnicodeDecodeError:decoded=data.decode("cp1252");encoding="cp1252"
    reader=csv.reader(io.StringIO(decoded),delimiter=csv.Sniffer().sniff(decoded[:8192],delimiters=",;\t").delimiter)
    header=next(reader);print(table,header,flush=True)
    expected=4 if topic=="household" else 5
    assert len(header)==expected,(table,header)
    assert header[0].lower()=="region" and header[-2].lower()=="år",(table,header)
    cats=Counter();sexes=Counter();years=defaultdict(set);missing=Counter();counts=Counter();all_total={};valid=0;skipped=0;duplicates=0
    values={}
    for row in reader:
        assert len(row)==expected,(table,row)
        region,cat=row[:2];year=row[-2];sex="totalt" if topic=="household" else row[2];val=row[-1]
        if not DESO.fullmatch(region):skipped+=1;continue
        cats[cat]+=1;sexes[sex]+=1;counts[year]+=1;years[year].add(region)
        if val.strip() in ("..",".",""):missing[year]+=1;continue
        num=int(val);assert num>=0,(table,row)
        key=(region,year,sex,cat)
        if key in values:
            assert values[key]==num,(table,key)
            duplicates+=1;continue
        values[key]=num;valid+=1
        if cat.strip().casefold().startswith("totalt"):all_total[(region,year,sex)]=num
    assert all_total,(table,list(cats))
    totals[topic]=all_total
    categories[topic]=list(cats)
    report[topic]={"table":table,"header":header,"encoding":encoding,"zip_bytes":len(raw),"csv_bytes":len(data),"categories":dict(cats),"sexes":dict(sexes),"deso_by_year":{y:len(v) for y,v in sorted(years.items())},"lulea_by_year":{y:sum(k.startswith("2580") for k in v) for y,v in sorted(years.items())},"rows_by_year":dict(counts),"missing_by_year":dict(missing),"valid_unique_cells":valid,"duplicate_valid_cells":duplicates,"excluded_non_deso_rows":skipped,"published_total_cells":len(all_total)}
    print(json.dumps(report[topic],ensure_ascii=False),flush=True)
    del values,decoded,data,raw
comparisons={}
for topic in ("background","birth_region","civil_status"):
    a,b=totals["age"],totals[topic];years=sorted({k[1] for k in a}|{k[1] for k in b});result={}
    for y in years:
        ak={k for k in a if k[1]==y};bk={k for k in b if k[1]==y};both=ak&bk
        delta=[b[k]-a[k] for k in both];different=sum(d!=0 for d in delta)
        result[y]={"common":len(both),"equal":len(both)-different,"different":different,"age_only":len(ak-bk),"other_only":len(bk-ak),"max_abs_difference":max(map(abs,delta),default=None),"eligible_exact_deduplication":bool(both) and ak==bk and different==0}
    comparisons[topic]=result
    print(topic,json.dumps(result,ensure_ascii=False),flush=True)
result={"tables":report,"published_total_comparisons_against_age":comparisons,"policy":"Deduplicate only identical published totals with matching coverage; retain source-specific exceptions and missingness. Never reconstruct CKM totals by summing components. Household units and income-table populations are distinct."}
(out/"report.json").write_text(json.dumps(result,ensure_ascii=False,indent=2))
print("Demographic source audit completed",flush=True)
