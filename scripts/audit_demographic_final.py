"""Audit the archived source counts; nonadditivity is diagnostic, not an error."""
import gzip,hashlib,json
from collections import Counter,defaultdict
from pathlib import Path
ROOT=Path("site/data");OUT=Path("browser-results");OUT.mkdir(exist_ok=True)
def read(name):return json.loads((ROOT/name).read_text())
m=read("demographic-manifest.json")
names={v:read(f"names-{v}.json") for v in ("2018","2025")}
for v,n in names.items():
    assert len({k[:4] for k in n})==290
    assert len(n)==(5984 if v=="2018" else 6160)
def version(y):return "2018" if int(y)<=2023 else "2025"
def counts(row):
    return {"valid":sum(v is not None for v in row),"missing":sum(v is None for v in row),"zero":sum(v==0 for v in row),"positive":sum(v is not None and v>0 for v in row)}
def valid(v):return v is None or type(v) is int and v>=0
coverage=[];residuals=[];sex_residuals=[];overrides=Counter()
expected={f"demographic-{y}-{g}" for y in m["sources"]["age"]["years"] for g in m["sexes"]}|{f"household-{y}" for y in m["sources"]["household"]["years"]}
assert set(m["packages"])==expected
for key,meta in m["packages"].items():
    raw=(ROOT/(key+".json")).read_bytes();compressed=(ROOT/(key+".bin")).read_bytes()
    assert gzip.decompress(compressed)==raw
    assert hashlib.sha256(raw).hexdigest()==meta["sha256"]
    assert len(raw)==meta["raw_bytes"]
    assert len(compressed)==meta["gzip_bytes"]
def unpack(y,g):
    p=read(f"demographic-{y}-{g}.json");rows=p["rows"];over=p["total_overrides"]
    assert set(rows)==set(names[version(y)])
    assert set(over)<=set(rows)
    result={}
    for code,row in rows.items():
        assert set(row)=={"age","background","birth_region","civil_status"}
        age_total=row["age"][m["sources"]["age"]["total_index"]]
        assert set(over.get(code,{}))<={"background","birth_region","civil_status"}
        for topic in row:
            src=m["sources"][topic];ti=src["total_index"];v=list(row[topic])
            if topic!="age":
                total=over.get(code,{}).get(topic,age_total)
                if topic in over.get(code,{}):
                    assert total!=age_total
                    overrides[topic]+=1
                v.insert(ti,total)
            assert len(v)==len(src["categories"]) and all(map(valid,v))
            result.setdefault(topic,{})[code]=v
    return result
def audit(topic,y,g,rows):
    src=m["sources"][topic];ti=src["total_index"];cats=src["categories"]
    assert set(rows)==set(names[version(y)])
    by=defaultdict(list)
    for k,row in rows.items():
        assert len(row)==len(cats) and all(map(valid,row))
        by[k[:4]].append(row)
    for i,cat in enumerate(cats):
        national=counts([v[i] for v in rows.values()])
        municipalities=[]
        for code,rr in sorted(by.items()):
            vals=[v[i] for v in rr];c=counts(vals)
            c["code"]=code;c["areas"]=len(vals)
            c["share_eligible"]=sum(v[i] is not None and v[ti] is not None and v[ti]>0 for v in rr)
            municipalities.append(c)
        assert sum(c["valid"] for c in municipalities)==national["valid"]
        coverage.append({"topic":topic,"year":y,"sex":g,"category":cat,"areas":len(rows),**national,"municipalities":municipalities})
    delta=[sum(v[:ti]+v[ti+1:])-v[ti] for v in rows.values() if all(x is not None for x in v)]
    residuals.append({"topic":topic,"year":y,"sex":g,"complete":len(delta),"nonzero":sum(d!=0 for d in delta),"min":min(delta,default=None),"max":max(delta,default=None),"mean_absolute":sum(map(abs,delta))/len(delta) if delta else None})
for y in m["years"]:
    packs={g:unpack(y,g) for g in m["sexes"]}
    for g,p in packs.items():
        for topic,rows in p.items():audit(topic,y,g,rows)
    for topic,total in packs["totalt"].items():
        men=packs["män"][topic];women=packs["kvinnor"][topic]
        for i,cat in enumerate(m["sources"][topic]["categories"]):
            d=[men[k][i]+women[k][i]-row[i] for k,row in total.items() if None not in (men[k][i],women[k][i],row[i])]
            sex_residuals.append({"topic":topic,"year":y,"category":cat,"complete":len(d),"nonzero":sum(x!=0 for x in d),"min":min(d,default=None),"max":max(d,default=None)})
    if y in m["sources"]["household"]["years"]:audit("household",y,"totalt",read(f"household-{y}.json"))
summary={"packages":len(expected),"coverage_rows":len(coverage),"municipality_rows":sum(len(c["municipalities"]) for c in coverage),"source_total_overrides":dict(overrides),"missing":sum(c["missing"] for c in coverage),"zero":sum(c["zero"] for c in coverage),"valid":sum(c["valid"] for c in coverage),"additivity_by_year":{y:{"complete":sum(c["complete"] for c in residuals if c["year"]==y),"nonzero":sum(c["nonzero"] for c in residuals if c["year"]==y),"sex_complete":sum(c["complete"] for c in sex_residuals if c["year"]==y),"sex_nonzero":sum(c["nonzero"] for c in sex_residuals if c["year"]==y)} for y in m["years"]},"note":"Residuals are observed nonadditivity of published counts, not a causal estimate of CKM. Null is not zero; no totals adjusted."}
(OUT/"demographic-coverage.json").write_text(json.dumps(coverage,ensure_ascii=False,separators=(",",":")))
(OUT/"demographic-additivity.json").write_text(json.dumps({"categories":residuals,"sex":sex_residuals},ensure_ascii=False,indent=2))
(OUT/"demographic-audit-summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2))
print("DEMOGRAPHIC FINAL AUDIT",json.dumps(summary,ensure_ascii=False),flush=True)
