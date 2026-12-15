"""Separate SCB API spot checks and published-reference reconciliation of education data."""
import itertools
import json
import sys
from collections import defaultdict
from pathlib import Path
from build_education import request, codes, category_role, ROLES, DESO, REGSO

root=Path(sys.argv[1])
def read(name):return json.loads((root/name).read_text(encoding="utf-8"))
m=read("education-manifest.json")
years=m["years"]
packs={(y,l):read(f"education-{l}-{y}.json") for y in years for l in ("deso","regso","reference")}
def sample(keys,level):
    if level=="reference":
        return set(keys)  # all published municipal, county and national counts
    by=defaultdict(list)
    for k in sorted(keys):
        by[k[:2]].append(k)
    return {k for k in keys if k.startswith("2580")}|{k for kk in by.values() for k in (kk[0],kk[-1])}

audits={}
for table,source in m["sources"].items():
    meta,_,_=request(table,"metadata")
    dims=meta["dimension"]
    other=set(meta["id"])-{"Region","Tid","ContentsCode"}
    assert len(other)==1
    cat=other.pop()
    by_role={category_role(label):k for k,label in dims[cat]["category"]["label"].items()}
    assert set(by_role)==set(ROLES)
    cats=[by_role[r] for r in ROLES]
    assert cats==source["category_codes"]
    sy=source["years"]
    assert set(sy)==set(codes(dims["Tid"]))
    chosen={}
    for level in ("deso","regso","reference"):
        keys=set(packs[(sy[0],level)])
        assert all(set(packs[(y,level)])==keys for y in sy)
        chosen[level]=sample(keys,level)
    selected={}
    for raw in codes(dims["Region"]):
        dm,rm=DESO.fullmatch(raw),REGSO.fullmatch(raw)
        level,canonical=("deso",dm.group(1).upper()) if dm else ("regso",rm.group(1).upper()) if rm else ("reference",raw)
        if canonical in chosen[level]:
            assert raw not in selected
            selected[raw]=(level,canonical)
    assert set(selected.values())=={(l,k) for l,keys in chosen.items() for k in keys}
    tested=defaultdict(int);nulls=defaultdict(int);seen=set()
    # Reverse region/category/year selection order and use smaller batches than the builder.
    # Decode using response dimension indices, not request order.
    selected_codes=sorted(selected,reverse=True)
    for offset in range(0,len(selected_codes),73):
        batch=selected_codes[offset:offset+73]
        query={"Tid":list(reversed(sy)),cat:list(reversed(cats)),"Region":batch}
        if "ContentsCode" in dims:
            query["ContentsCode"]=codes(dims["ContentsCode"])
            assert len(query["ContentsCode"])==1
        data,_,_=request(table,"data",query)
        order=data["id"];dd=data["dimension"]
        assert set(order)==set(query)
        assert all(set(codes(dd[k]))==set(query[k]) for k in order)
        n=len(batch)*len(cats)*len(sy)
        values=data["value"]
        assert data["size"]==[len(codes(dd[k])) for k in order]
        assert isinstance(values,dict) or len(values)==n
        for i,combo in enumerate(itertools.product(*(codes(dd[k]) for k in order))):
            record=dict(zip(order,combo))
            level,code=selected[record["Region"]]
            year=record["Tid"];idx=cats.index(record[cat])
            key=(level,code,year,idx)
            assert key not in seen
            seen.add(key)
            actual=values.get(str(i)) if isinstance(values,dict) else values[i]
            expected=packs[(year,level)][code][idx]
            assert actual is None or type(actual) in (int,float)
            assert actual==expected,(table,key,actual,expected)
            tested[level]+=1
            nulls[level]+=actual is None
    assert len(seen)==len(selected)*len(sy)*5
    assert all(tested[l]==len(chosen[l])*len(sy)*5 for l in chosen)
    audits[table]={"years":sy,"selected_codes":{l:sorted(keys) for l,keys in chosen.items()},"tested_by_level":dict(tested),"null_by_level":dict(nulls),"tested_cells":sum(tested.values()),"mismatches":0}
    print("EDUCATION API AUDIT",table,json.dumps({k:v for k,v in audits[table].items() if k!="selected_codes"},ensure_ascii=False),flush=True)

def sum_complete(values):
    return sum(values) if all(v is not None for v in values) else None
def aggregate(rows,prefix_len):
    groups=defaultdict(list)
    for code,row in rows.items():
        key=code[:prefix_len] if prefix_len else "00"
        groups[key].append(row)
    return {k:[sum_complete([r[i] for r in rr]) for i in range(5)] for k,rr in groups.items()}
def delta(a,b):
    return [x-y if x is not None and y is not None else None for x,y in zip(a,b)]
def summary(rows):
    v=[n for r in rows for n in r if n is not None]
    return {"comparable_cells":len(v),"nonzero_cells":sum(n!=0 for n in v),"max_absolute_difference":max(map(abs,v),default=None),"sum_absolute_difference":sum(map(abs,v))}
reconciliation={"format":"education-reconciliation-v1","category_roles":list(ROLES),"policy":"Published counts retained unchanged. Differences between geography levels are diagnostics, not automatically errors. Null cells never treated as zero. All reference values are from the same SCB source table, not an independent statistical producer.","years":{}}
for year in years:
    ref=packs[(year,"reference")]
    municipalities={k for k in ref if len(k)==4}
    counties={k for k in ref if len(k)==2 and k!="00"}
    assert len(municipalities)==290 and len(counties)==21 and set(ref)==municipalities|counties|{"00"}
    by_level={}
    for level in ("deso","regso","municipal_reference"):
        rows=packs[(year,level)] if level!="municipal_reference" else {k:ref[k] for k in municipalities}
        by_level[level]={**aggregate(rows,4),**aggregate(rows,2),**aggregate(rows,0)}
        assert set(by_level[level])==set(ref)
    results={}
    for k in sorted(ref):
        d,g,r,p=(by_level["deso"][k],by_level["regso"][k],ref[k],by_level["municipal_reference"][k])
        results[k]={"deso":d,"regso":g,"published_reference":r,"sum_municipal_reference":p,
                    "deso_minus_regso":delta(d,g),"deso_minus_reference":delta(d,r),
                    "regso_minus_reference":delta(g,r),"municipal_sum_minus_reference":delta(p,r),
                    "totals":{"deso":sum_complete(d),"regso":sum_complete(g),"published_reference":sum_complete(r)}}
    comparisons=("deso_minus_regso","deso_minus_reference","regso_minus_reference","municipal_sum_minus_reference")
    stats={level:{key:summary([results[k][key] for k in keys]) for key in comparisons}
           for level,keys in (("municipality",municipalities),("county",counties),("national",{"00"}))}
    reconciliation["years"][year]={"age_group":"25–64" if int(year)<=2022 else "25–65","references":results,"summary":stats}
    print("EDUCATION RECONCILIATION",year,json.dumps({"summary":stats,"lulea":results["2580"],"national":results["00"]},ensure_ascii=False),flush=True)

report={"format":"education-api-audit-v1","method":"Separate smaller SCB PxWeb API 2.0 queries with reordered selections; all published reference values, all Luleå DeSO/RegSO, and first/last DeSO/RegSO in each county. Same underlying source; verifies extraction, not independent source accuracy.","sources":audits,"tested_cells":sum(v["tested_cells"] for v in audits.values()),"mismatches":0}
(root/"education-audit.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
(root/"education-reconciliation.json").write_text(json.dumps(reconciliation,ensure_ascii=False,separators=(",",":"),allow_nan=False),encoding="utf-8")
print("EDUCATION NUMERIC AUDIT COMPLETE",json.dumps({"tested_cells":report["tested_cells"],"mismatches":0,"years":len(years),"municipal_years":len(years)*290,"county_years":len(years)*21,"national_years":len(years)}),flush=True)
