"""BAS numerical audit: new source queries and reproducible reconciliation."""
import argparse
import hashlib
import itertools
import json
import math
from collections import defaultdict
from pathlib import Path
from build_bas import SOURCES, ARCHIVE, AGES, SEX, STATUS, REF_STATUS, SNI, SECTOR, area_map, read
from build_education import codes, request

LEVELS = ("deso", "regso", "reference")
STATUS_ROLES = ("employed", "unemployed", "labour_force", "outside_labour_force", "population")
POLICY = "Same SCB producer, not independent source accuracy. Exact new API cell/flag match is required. Geographic, cross-table, archive and published-rate differences are diagnostic, never corrected. Incomplete sums stay null; denominator zero is not a rate. Sector 030 classification can differ between source tables."

def hash_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def write(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False), encoding="utf-8")

def key(kind, level, year):
    return f"bas-{kind}-{level}-{year}"

class Pack:
    def __init__(self, path):
        p = read(path)
        self.axes = {k: p["axes"][k] for k in p["axis_order"]}
        self.rows, self.flags = p["rows"], p["status"]
        self.index = {c: i for i,c in enumerate(itertools.product(*self.axes.values()))}
    def index_for(self, rec):
        return self.index[tuple(rec[k] for k in self.axes)]
    def value(self, region, **rec):
        return self.rows[region][self.index_for(rec)]

def complete(values):
    seq = list(values)
    return sum(seq) if seq and all(v is not None for v in seq) else None

def diff(a,b):
    return a-b if a is not None and b is not None else None

def pct(a,b):
    return 100*a/b if a is not None and b is not None and b>0 else None

def stats(values):
    all_values = list(values)
    v = [n for n in all_values if n is not None]
    return {"comparable":len(v),"not_comparable":len(all_values)-len(v),
            "nonzero":sum(n!=0 for n in v),"max_abs":max(map(abs,v),default=None),
            "mean_abs":sum(map(abs,v))/len(v) if v else None}

def sample_codes(keys, level):
    if level=="reference":
        return sorted(keys)
    by=defaultdict(list)
    for k in sorted(keys):
        by[k[:2]].append(k)
    return sorted({k for k in keys if k.startswith("2580")} |
                  {v[i] for v in by.values() for i in (0,len(v)//2,-1)})

def records(table, selection):
    """Independent response-index decoding, without the builder's decode()."""
    data,_,digest=request(table,"data",selection)
    order=data["id"]
    assert set(order)==set(selection)
    dims=[codes(data["dimension"][d]) for d in order]
    assert all(set(v)==set(selection[k]) for k,v in zip(order,dims))
    assert data["size"]==list(map(len,dims))
    n=math.prod(data["size"])
    vals,flags=data["value"],data.get("status",{})
    for obj in (vals,flags):
        assert isinstance(obj,(list,dict))
        assert len(obj)==n if isinstance(obj,list) else all(0<=int(i)<n for i in obj)
    def get(obj,i):
        return obj[i] if isinstance(obj,list) else obj.get(str(i))
    for i,coords in enumerate(itertools.product(*dims)):
        f=get(flags,i)
        yield dict(zip(order,coords)),get(vals,i),None if f in (None,"") else f,digest

def selections(mapping, axes, years):
    # Deliberately different request and response order and batch size from builder.
    width=math.prod(map(len,axes.values()))*len(years)
    n=max(1,min(73,60000//width))
    keys=sorted(mapping,reverse=True)
    for i in range(0,len(keys),n):
        batch=keys[i:i+n]
        yield {"Tid":list(reversed(years)), **{k:list(reversed(v)) for k,v in reversed(list(axes.items()))},
               "Region":[mapping[k] for k in batch]}

def audit_current(packs, years, metadata, manifest):
    result={}
    for kind,(small,ref,_) in SOURCES.items():
        for level in LEVELS:
            table=ref if level=="reference" else small
            cohorts=[years] if level=="reference" else [[y for y in years if int(y)<2024],[y for y in years if int(y)>=2024]]
            for cohort in filter(None,cohorts):
                p=packs[kind,level,cohort[0]]
                chosen=sample_codes(p.rows,level)
                raw=area_map(metadata[table],level,cohort[0])
                mapping={k:raw[k] for k in chosen}
                reverse={v:k for k,v in mapping.items()}
                seen=set()
                for y in cohort:
                    k=key(kind,level,y)
                    result[k]={"source":table,"selected_codes":chosen,"tested":0,"null":0,"zero":0,"flagged":0,"mismatches":0,
                               "package_sha256":manifest["packages"][k]["sha256"],"query_sha256":[]}
                for sel in selections(mapping,p.axes,cohort):
                    for rec,actual,flag,digest in records(table,sel):
                        y=rec["Tid"]; region=reverse[rec["Region"]]; pack=packs[kind,level,y]
                        col=pack.index_for(rec); ident=(y,region,col)
                        assert ident not in seen; seen.add(ident)
                        expected=pack.rows[region][col]; expected_flag=pack.flags.get(region,{}).get(str(col))
                        assert actual==expected and flag==expected_flag,(table,ident,actual,expected,flag,expected_flag)
                        s=result[key(kind,level,y)];s["tested"]+=1;s["null"]+=actual is None;s["zero"]+=actual==0;s["flagged"]+=flag is not None
                        if digest not in s["query_sha256"]:s["query_sha256"].append(digest)
                assert len(seen)==len(chosen)*len(p.index)*len(cohort)
                for y in cohort:
                    s=result[key(kind,level,y)]
                    assert s["tested"]==len(chosen)*len(p.index)
    return result

def archive_check(packs,years):
    """Compare older releases by content-label correspondence; differences are revisions/diagnostics."""
    output={}
    for kind,table in ARCHIVE.items():
        meta,_,_=request(table,"metadata")
        current=SOURCES[kind][0]
        cm,_,_=request(current,"metadata")
        old_labels=meta["dimension"]["ContentsCode"]["category"]["label"]
        new_labels=cm["dimension"]["ContentsCode"]["category"]["label"]
        cmap={k:next(c for c,l in new_labels.items() if l.strip().casefold()==v.strip().casefold()) for k,v in old_labels.items()}
        ys=[y for y in years if int(y)<2024 and y in codes(meta["dimension"]["Tid"])]
        assert ys
        result={}
        for level in ("deso","regso"):
            p=packs[kind,level,ys[0]]
            mapping={k:v for k,v in area_map(meta,level,ys[0]).items() if k.startswith("2580")}
            assert set(mapping)=={k for k in p.rows if k.startswith("2580")}
            axes={d:[c for c in vals if c in codes(meta["dimension"][d])] for d,vals in p.axes.items() if d!="ContentsCode"}
            axes["ContentsCode"]=list(cmap)
            assert all(axes.values())
            diffs=defaultdict(list);missing=defaultdict(int);tested=defaultdict(int)
            reverse={v:k for k,v in mapping.items()}
            for sel in selections(mapping,axes,ys):
                for rec,actual,flag,digest in records(table,sel):
                    y=rec["Tid"];region=reverse[rec["Region"]]
                    rec["ContentsCode"]=cmap[rec["ContentsCode"]]
                    pp=packs[kind,level,y];expected=pp.rows[region][pp.index_for(rec)]
                    tested[y]+=1;missing[y]+=(actual is None)!=(expected is None)
                    diffs[y].append(diff(expected,actual))
            assert sum(tested.values())==len(mapping)*len(ys)*math.prod(map(len,axes.values()))
            result[level]={y:{"tested":tested[y],"missingness_changes":missing[y],**stats(diffs[y])} for y in ys}
        output[table]={"current_table":current,"scope":"all Luleå DeSO and RegSO, shared axes","difference":"current minus archived","levels":result}
    return output

def columns(kind):
    if kind=="status":
        return list(itertools.product(SEX,AGES,STATUS_ROLES))
    return list(itertools.product(SEX,SNI if kind=="industry" else SECTOR))

def aligned(pack,kind,level,region,availability):
    out=[]
    for col in columns(kind):
        sex=col[0]; rec={"Kon":sex}
        if level=="reference":rec["Fodelseregion"]="tot"
        if kind=="status":
            age,role=col[1:]; rec["Alder"]=age
            if not availability[level][age]["analytical"]:
                out.append(None);continue
            i=STATUS_ROLES.index(role)
            if level=="reference":
                cc=[REF_STATUS[i]] if i<3 else REF_STATUS[3:7] if i==3 else [REF_STATUS[-1]]
            else:cc=[STATUS[i]]
            out.append(complete(pack.value(region,**rec,ContentsCode=c) for c in cc))
        else:
            rec["SNI2007" if kind=="industry" else "ArbetsSektor"]=col[1]
            rec["ContentsCode"]=pack.axes["ContentsCode"][0]
            if kind=="sector" and level=="reference":rec["Alder"]="15-74"
            out.append(pack.value(region,**rec))
    return out

def availability_for(packs,y):
    output={}
    for level in LEVELS:
        p=packs["status",level,y];output[level]={}
        for age in AGES:
            rec={"Kon":"1+2","Alder":age,"ContentsCode":REF_STATUS[-1] if level=="reference" else STATUS[-1]}
            if level=="reference":rec["Fodelseregion"]="tot"
            v=[p.value(k,**rec) for k in p.rows]
            measure_coverage={}
            for cc in (REF_STATUS if level=="reference" else STATUS):
                cells=[p.value(k,**{**rec,"ContentsCode":cc}) for k in p.rows]
                measure_coverage[cc]={"non_null":sum(x is not None for x in cells),"positive":sum(x is not None and x>0 for x in cells),"zero":sum(x==0 for x in cells)}
            national=p.value("00",**rec) if level=="reference" else complete(v)
            permitted=not (age in ("16-66","20-66") and int(y)<2026)
            output[level][age]={"areas":len(v),"non_null":sum(x is not None for x in v),"positive":sum(x is not None and x>0 for x in v),
                                 "national_population":national,"coverage_by_measure":measure_coverage,"analytical":permitted and any(x is not None and x>0 for x in v)}
    return output

def aggregate(rows):
    groups=defaultdict(list)
    for region,row in rows.items():
        for k in (region[:4],region[:2],"00"):groups[k].append(row)
    return {k:[complete(col) for col in zip(*rs)] for k,rs in groups.items()}

def group_summary(rows,cols):
    # Column-specific diagnostics keep the non-equivalent sector comparison visible.
    return [{"column":list(c),**stats(row[i] for row in rows)} for i,c in enumerate(cols)]

def reconcile(packs,years):
    report={"format":"bas-reconciliation-v1","policy":POLICY,
            "reference_outside":"sum published students, pensioners, sick and other; not a separately published total",
            "sector_030":"not guaranteed definition-equivalent between reference and small-area tables",
            "years":{}}
    for y in years:
        av=availability_for(packs,y); yr={"availability":av,"themes":{},"identity_diagnostics":{}}
        aligned_sets={}
        for kind in SOURCES:
            cols=columns(kind); aligned_sets[kind]={}
            for level in LEVELS:
                p=packs[kind,level,y]
                aligned_sets[kind][level]={r:aligned(p,kind,level,r,av) for r in p.rows}
            a=aligned_sets[kind];ref=a["reference"]
            d=aggregate(a["deso"]);g=aggregate(a["regso"]);m=aggregate({k:v for k,v in ref.items() if len(k)==4})
            assert set(d)==set(g)==set(m)==set(ref)
            comparisons=("deso_minus_regso","deso_minus_reference","regso_minus_reference","municipal_sum_minus_reference")
            entries={}
            for r in sorted(ref):
                entries[r]={"deso":d[r],"regso":g[r],"reference":ref[r],"municipal_sum":m[r],
                            **{name:[diff(x,z) for x,z in zip(left,right)] for name,left,right in zip(comparisons,(d[r],d[r],g[r],m[r]),(g[r],ref[r],ref[r],ref[r]))}}
            groups={"municipality":[k for k in ref if len(k)==4],"county":[k for k in ref if len(k)==2 and k!="00"],"national":["00"]}
            assert [len(v) for v in groups.values()]==[290,21,1]
            summary={scope:{name:group_summary([entries[r][name] for r in rr],cols) for name in comparisons} for scope,rr in groups.items()}
            yr["themes"][kind]={"columns":[list(c) for c in cols],"regions":entries,"summary":summary}
        for level in LEVELS:
            ix={kind:{col:i for i,col in enumerate(columns(kind))} for kind in SOURCES}
            s,i,t=(aligned_sets[k][level] for k in ("status","industry","sector"));assert set(s)==set(i)==set(t)
            v=defaultdict(list)
            for r in s:
                for sex in SEX:
                    for age in AGES:
                        emp,une,lab,out,pop=(s[r][ix["status"][sex,age,role]] for role in STATUS_ROLES)
                        v["labour_minus_employed_unemployed"].append(diff(lab,complete([emp,une])))
                        v["population_minus_labour_outside"].append(diff(pop,complete([lab,out])))
                    emp=s[r][ix["status"][sex,"15-74","employed"]]; industry=i[r][ix["industry"][sex,SNI[0]]]; sector=t[r][ix["sector"][sex,SECTOR[0]]]
                    v["employed_minus_industry_total"].append(diff(emp,industry))
                    v["employed_minus_sector_total"].append(diff(emp,sector))
                    v["industry_total_minus_components"].append(diff(industry,complete(i[r][ix["industry"][sex,c]] for c in SNI[1:])))
                    v["sector_total_minus_components"].append(diff(sector,complete(t[r][ix["sector"][sex,c]] for c in SECTOR[1:])))
                for kind,rows in (("status",s),("industry",i),("sector",t)):
                    for col in columns(kind):
                        if col[0]=="1+2":
                            v[kind+"_total_sex_minus_men_women"].append(diff(rows[r][ix[kind][col]],complete(rows[r][ix[kind][(sex,*col[1:])]] for sex in SEX[1:])))
            yr["identity_diagnostics"][level]={k:stats(vals) for k,vals in v.items()}
        report["years"][y]=yr
        print("BAS RECONCILIATION",y,json.dumps({"availability":av,"identities":yr["identity_diagnostics"]},ensure_ascii=False),flush=True)
    return report

def rate_check(packs, years, meta, reconciliation):
    table="TAB3200"
    roles={"000002NN":"unemployment_rate","000002NK":"participation_rate","000002NS":"employment_rate"}
    axes={"Kon":SEX,"Alder":AGES,"ContentsCode":list(roles),"Fodelseregion":["tot"]}
    assert all(set(v)<=set(codes(meta["dimension"][k])) for k,v in axes.items())
    out={y:{"columns":[list(c) for c in itertools.product(SEX,AGES,roles)],"regions":{}} for y in years}
    cols=list(itertools.product(SEX,AGES,roles)); idx={c:i for i,c in enumerate(cols)}
    mapping=area_map(meta,"reference",years[0]);seen=set();deltas=defaultdict(list)
    for sel in selections(mapping,axes,years):
        for rec,value,flag,digest in records(table,sel):
            y=rec["Tid"];r=rec["Region"];sex=rec["Kon"];age=rec["Alder"];cc=rec["ContentsCode"];col=idx[sex,age,cc]
            assert (y,r,col) not in seen;seen.add((y,r,col))
            assert value is None or (type(value) in (float,int) and math.isfinite(value))
            p=packs["status","reference",y]
            v=lambda c:p.value(r,Kon=sex,Alder=age,ContentsCode=c,Fodelseregion="tot")
            emp,une,lab,pop=(v(c) for c in (REF_STATUS[0],REF_STATUS[1],REF_STATUS[2],REF_STATUS[-1]))
            computed=(pct(une,lab) if cc=="000002NN" else pct(lab,pop) if cc=="000002NK" else pct(emp,pop))
            if not reconciliation["years"][y]["availability"]["reference"][age]["analytical"]:computed=None
            a=out[y]["regions"].setdefault(r,[[None,None,None,None] for _ in cols])
            delta=diff(computed,value)
            a[col]=[value,computed,delta,flag]
            deltas[y].append(delta)
    assert len(seen)==len(mapping)*len(years)*len(cols)
    for y in years:out[y]["summary"]=stats(deltas[y])
    return {"format":"bas-reference-rates-v1","policy":"Official rates from TAB3200 vs ratios of published counts, percentage points; diagnostic only. Array = published, calculated, difference, SCB status. No ratio for unavailable ages or zero denominator.","roles":roles,"years":out}

def check_rate_report(rate_report,packs,years,reconciliation):
    roles=rate_report["roles"]
    assert roles=={"000002NN":"unemployment_rate","000002NK":"participation_rate","000002NS":"employment_rate"}
    assert set(rate_report["years"])==set(years)
    cols=list(itertools.product(SEX,AGES,roles))
    for y in years:
        report=rate_report["years"][y];p=packs["status","reference",y]
        assert report["columns"]==[list(c) for c in cols] and set(report["regions"])==set(p.rows)
        deltas=[]
        for r,rows in report["regions"].items():
            assert len(rows)==len(cols)
            for (sex,age,cc),(official,calculated,delta,flag) in zip(cols,rows):
                assert official is None or type(official) in (int,float) and math.isfinite(official)
                v=lambda c:p.value(r,Kon=sex,Alder=age,ContentsCode=c,Fodelseregion="tot")
                emp,une,lab,pop=(v(c) for c in (REF_STATUS[0],REF_STATUS[1],REF_STATUS[2],REF_STATUS[-1]))
                expected=pct(une,lab) if cc=="000002NN" else pct(lab,pop) if cc=="000002NK" else pct(emp,pop)
                if not reconciliation["years"][y]["availability"]["reference"][age]["analytical"]:expected=None
                assert calculated==expected and delta==diff(expected,official)
                deltas.append(delta)
        # Reordering floats can introduce negligible summation error.
        actual=stats(deltas);saved=report["summary"]
        for k in actual:
            assert actual[k]==saved[k] or (k=="mean_abs" and math.isclose(actual[k],saved[k],abs_tol=1e-10))

def run(root,offline):
    manifest=read(root/"bas-manifest.json");assert manifest["sample_only"] is False
    years=manifest["years"]
    packs={(kind,level,y):Pack(root/(key(kind,level,y)+".json")) for kind in SOURCES for level in LEVELS for y in years}
    expected=set(manifest["packages"])
    digest=hash_file(root/"bas-manifest.json")
    reconciliation=reconcile(packs,years)
    audit_path=root/"bas-audit.json";rec_path=root/"bas-reconciliation.json";rate_path=root/"bas-reference-rates.json"
    if offline:
        report=read(audit_path)
        assert report["manifest_sha256"]==digest
        assert read(rec_path)==reconciliation,"Reconciliation changed"
        assert hash_file(rate_path)==report["rates_sha256"]
    else:
        metadata={t:request(t,"metadata")[0] for t in manifest["sources"]}
        current=audit_current(packs,years,metadata,manifest)
        archive=archive_check(packs,years)
        rates=rate_check(packs,years,metadata["TAB3200"],reconciliation)
        write(rec_path,reconciliation);write(rate_path,rates)
        report={"format":"bas-audit-v1","manifest_sha256":digest,"method":POLICY,
                "packages":current,"archive":archive,"rates_sha256":hash_file(rate_path)}
        write(audit_path,report)
    check_rate_report(read(rate_path),packs,years,reconciliation)
    assert set(report["archive"])==set(ARCHIVE.values())
    assert set(report["packages"])==expected
    for (kind,level,y),p in packs.items():
        k=key(kind,level,y);a=report["packages"][k];chosen=sample_codes(p.rows,level)
        assert a["package_sha256"]==manifest["packages"][k]["sha256"]==hash_file(root/(k+".json"))
        assert a["selected_codes"]==chosen and a["tested"]==len(chosen)*len(p.index) and a["mismatches"]==0 and a["query_sha256"]
        assert a["null"]==sum(v is None for r in chosen for v in p.rows[r])
        assert a["zero"]==sum(v==0 for r in chosen for v in p.rows[r])
        assert a["flagged"]==sum(len(p.flags.get(r,{})) for r in chosen)
    print("BAS NUMERIC AUDIT COMPLETE",json.dumps({"mode":"offline" if offline else "live","packages":len(expected),"tested_cells":sum(a["tested"] for a in report["packages"].values()),"mismatches":0,"years":years}),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("root",type=Path);p.add_argument("--offline",action="store_true")
    args=p.parse_args();run(args.root,args.offline)
