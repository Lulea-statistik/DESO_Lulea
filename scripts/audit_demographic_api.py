import csv,io,json,re,time,urllib.request,urllib.parse,zipfile
from collections import Counter,defaultdict
from pathlib import Path
from itertools import product
TABLES=["TAB6568","TAB6571","TAB6572","TAB6570","TAB6574"]
BASE="https://statistikdatabasen.scb.se/api/v2/tables/"
BULK="https://www.statistikdatabasen.scb.se/Resources/PX/bulk/ssd/sv/"
OUT=Path("demographic-api-audit");OUT.mkdir(exist_ok=True)
def get(url):
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"DeSO public statistics audit"}),timeout=180) as r:return r.read()
        except Exception:
            if attempt==3:raise
            time.sleep(3*(attempt+1))
def js(url):return json.loads(get(url))
def codes(d):
    idx=d["category"]["index"]
    return sorted(idx,key=idx.get) if isinstance(idx,dict) else idx
def norm(s):return str(s).strip().lower().replace("–","-").replace("−","-")
def bare(code):
    m=re.match(r"^([0-9]{4}[ABC][0-9]{4})(?:$|_)",code)
    return m.group(1) if m else None
report={};totals={}
for table in TABLES:
    meta=js(BASE+table+"/metadata?lang=sv")
    dims=meta["dimension"];ids=meta["id"]
    region=next(i for i in ids if norm(i)=="region")
    year=next(i for i in ids if norm(i) in ("tid","år","time"))
    content=next((i for i in ids if norm(i)=="contentscode"),None)
    sex=next((i for i in ids if norm(i) in ("kon","kön","sex")),None)
    category=next(i for i in ids if i not in (region,year,content,sex))
    labels={i:dims[i]["category"]["label"] for i in ids}
    regions=defaultdict(list)
    for code in codes(dims[region]):
        if bare(code):regions[bare(code)].append(code)
    versions=Counter(code[9:] or "(no suffix)" for group in regions.values() for code in group)
    sample=sorted({*["0114A0010","2580C1190","2580C1191","2580C1192","2580C1290","2580C1291","2580C1292"],*[k for k in sorted(regions) if k.startswith("2580")][:8]})
    sample=[k for k in sample if k in regions]
    selected=[code for k in sample for code in regions[k]]
    years=[y for y in codes(dims[year]) if y in ("2010","2011","2023","2024","2025")]
    query={i:(selected if i==region else years if i==year else codes(dims[i])) for i in ids}
    params={"lang":"sv","outputFormat":"json-stat2",**{"valueCodes["+i+"]":",".join(v) for i,v in query.items()}}
    url=BASE+table+"/data?"+urllib.parse.urlencode(params)
    data=js(url);dd=data["dimension"];order=data["id"];vals=data["value"]
    def val_at(i):return vals.get(str(i)) if isinstance(vals,dict) else vals[i]
    api=defaultdict(list);examples=[]
    for n,comb in enumerate(product(*(codes(dd[i]) for i in order))):
        row=dict(zip(order,comb));r=row[region];y=row[year]
        cat=norm(labels[category][row[category]]);g=norm(labels[sex][row[sex]]) if sex else "totalt"
        value=val_at(n)
        key=(bare(r),y,g,cat)
        api[key].append((r,value))
        if cat.startswith("totalt") and value is not None:examples.append({"code":r,"year":y,"sex":g,"value":value})
    conflicts=Counter();types=Counter();pairs=defaultdict(set);bulk_sample=defaultdict(set)
    # Stream each bulk member rather than materialize the full decoded CSV.
    raw=get(BULK+table+"_sv.zip")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        member=next(n for n in z.namelist() if n.lower().endswith(".csv"))
        with z.open(member) as binary:
            reader=csv.reader(io.TextIOWrapper(binary,encoding="cp1252",newline=""))
            header=next(reader)
            for row in reader:
                if not bare(row[0]) or len(row)!=(4 if not sex else 5):continue
                k=(row[0],row[-2],norm(row[2]) if sex else "totalt",norm(row[1]))
                if row[-1].strip() in ("..",".",""):continue
                v=int(row[-1])
                # Keep the set only when a distinct second value occurs; first value as int.
                old=pairs.get(k)
                if old is None:pairs[k]=v
                elif isinstance(old,int):
                    if old!=v:pairs[k]={old,v}
                else:old.add(v)
                if k in api:bulk_sample[k].add(v)
    for k,v in pairs.items():
        if isinstance(v,set):
            conflicts[k[1]]+=1
            types["zero_and_one_positive" if len(v)==2 and min(v)==0 else "other_conflict"]+=1
    del pairs,raw
    matches=Counter();mismatches=[];sample_rows=[]
    for k,options in api.items():
        bulk=sorted(bulk_sample.get(k,set()))
        for code,value in options:
            state="api_missing" if value is None else "match" if value in bulk else "mismatch"
            matches[state]+=1
            item={"region_code":code,"year":k[1],"sex":k[2],"category":k[3],"api":value,"bulk":bulk,"status":state}
            sample_rows.append(item)
            if state=="mismatch":mismatches.append(item)
            if k[3].startswith("totalt") and value is not None and sex:
                totals.setdefault(table,{})[(code,k[1],k[2])]=value
    result={"version_suffix_counts":dict(versions),"distinct_bare_codes":len(regions),"sample_regions":selected,"dimension_ids":ids,"conflict_types":dict(types),"conflicts_by_year":dict(conflicts),"api_bulk_comparison":dict(matches),"mismatch_examples":mismatches[:20],"api_total_examples":examples[:30]}
    report[table]=result
    (OUT/(table+"-sample.json")).write_text(json.dumps(sample_rows,ensure_ascii=False,indent=2))
    print(table,json.dumps(result,ensure_ascii=False),flush=True)
    (OUT/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    time.sleep(1)
comparison={}
for table in ("TAB6571","TAB6572","TAB6570"):
    a,b=totals["TAB6574"],totals[table];keys=a.keys()&b.keys()
    comparison[table]={"common":len(keys),"different":sum(a[k]!=b[k] for k in keys),"age_only":len(a.keys()-b.keys()),"other_only":len(b.keys()-a.keys())}
print("API total comparisons (sample only)",json.dumps(comparison),flush=True)
report["sample_total_comparisons"]=comparison
(OUT/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
print("Demographic API audit completed; no production data written",flush=True)
