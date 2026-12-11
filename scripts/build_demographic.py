import gzip, hashlib, json, re, sys, time, urllib.parse, urllib.request, urllib.error, shutil
from pathlib import Path
from itertools import product
from collections import Counter
ROOT=Path(sys.argv[1])
ROOT.mkdir(parents=True,exist_ok=True)
BASE="https://statistikdatabasen.scb.se/api/v2/tables/"
TABLES={"age":("TAB6574","Alder",18),"background":("TAB6571","UtlBakgrund",3),"birth_region":("TAB6572","Fodelseregion",4),"civil_status":("TAB6570","Civilstand",5),"household":("TAB6568","Hushallstyp",6)}
SEXES=["totalt","män","kvinnor"]
def get(url,selection=None):
    for attempt in range(5):
        try:
            body=None if selection is None else json.dumps({"selection":[{"variableCode":k,"valueCodes":v} for k,v in selection.items()]}).encode("utf-8")
            headers={"User-Agent":"DeSO public statistics data builder","Accept":"application/json"}
            if body is not None:headers["Content-Type"]="application/json"
            with urllib.request.urlopen(urllib.request.Request(url,data=body,headers=headers),timeout=180) as response:
                raw=response.read()
            time.sleep(.65)
            return json.loads(raw),len(raw)
        except urllib.error.HTTPError as e:
            print("SCB HTTP error",e.code,url,e.read(1200).decode("utf-8",errors="replace"),flush=True)
            if e.code not in (408,429,500,502,503,504) or attempt==4:raise
            time.sleep(5*(attempt+1))
        except Exception:
            if attempt==4:raise
            time.sleep(5*(attempt+1))
def codes(d):
    idx=d["category"]["index"]
    return sorted(idx,key=idx.get) if isinstance(idx,dict) else idx
def dump(path,obj):
    data=json.dumps(obj,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()
    path.write_bytes(data)
    compressed=gzip.compress(data,compresslevel=9,mtime=0)
    path.with_suffix(".bin").write_bytes(compressed)
    assert gzip.decompress(compressed)==data
    return {"raw_bytes":len(data),"gzip_bytes":len(compressed),"sha256":hashlib.sha256(data).hexdigest()}
names={v:set(json.loads((ROOT/f"names-{v}.json").read_text())) for v in ("2018","2025")}
assert len(names["2018"])==5984 and len(names["2025"])==6160
metadata={}
for topic,(table,cat,expected) in TABLES.items():
    meta,_=get(BASE+table+"/metadata?lang=sv")
    dims=meta["dimension"];ids=meta["id"]
    assert set(ids)=={"Region",cat,"ContentsCode","Tid"}|({"Kon"} if topic!="household" else set()),(table,ids)
    assert len(codes(dims["ContentsCode"]))==1
    cats=codes(dims[cat]);labels=[dims[cat]["category"]["label"][c] for c in cats]
    assert len(cats)==expected,(table,labels)
    total=[i for i,l in enumerate(labels) if l.strip().casefold().startswith("totalt")]
    assert len(total)==1,(table,labels)
    years=sorted(codes(dims["Tid"]))
    versions={v:sorted(c for c in codes(dims["Region"]) if re.fullmatch(r"[0-9]{4}[ABC][0-9]{4}"+("_DeSO2025" if v=="2025" else ""),c)) for v in names}
    for v,rs in versions.items():
        assert {c[:9] for c in rs}==names[v],(table,v,len(rs),len(names[v]))
    sexmap={dims["Kon"]["category"]["label"][c].strip().lower():c for c in codes(dims["Kon"])} if topic!="household" else {"totalt":None}
    assert set(sexmap)==(set(SEXES) if topic!="household" else {"totalt"})
    metadata[topic]={"table":table,"cat":cat,"cats":cats,"labels":labels,"total":total[0],"years":years,"versions":versions,"sexmap":sexmap,"content":codes(dims["ContentsCode"]),"ids":ids}
    print(topic,years,labels,flush=True)
def fetch_version(topic,version):
    m=metadata[topic];regions=m["versions"][version]
    years=[y for y in m["years"] if ("2018" if int(y)<=2023 else "2025")==version]
    sexes=list(m["sexmap"]);packs={(y,g):{} for y in years for g in sexes}
    downloaded=0
    # Group years and sexes, staying below 150,000 cells and bounded POST selections.
    reverse={v:k for k,v in m["sexmap"].items()}
    for offset in range(0,len(regions),250):
        batch=regions[offset:offset+250]
        year_chunk=max(1,120000//(len(batch)*len(m["cats"])*len(sexes)))
        for yoff in range(0,len(years),year_chunk):
            ys=years[yoff:yoff+year_chunk]
            query={"Region":batch,m["cat"]:m["cats"],"ContentsCode":m["content"],"Tid":ys}
            if topic!="household":query["Kon"]=list(reverse)
            params={"lang":"sv","outputFormat":"json-stat2"}
            cells=1
            for values_requested in query.values():cells*=len(values_requested)
            assert cells<=120000
            print("Request",topic,version,offset,ys,cells,"cells",flush=True)
            data,size=get(BASE+m["table"]+"/data?"+urllib.parse.urlencode(params),query);downloaded+=size
            order=data["id"];dims=data["dimension"];values=data["value"]
            assert set(order)==set(query)
            for k in order:assert set(codes(dims[k]))==set(query[k]),(topic,version,k)
            for i,comb in enumerate(product(*(codes(dims[k]) for k in order))):
                record=dict(zip(order,comb));code=record["Region"][:9]
                value=values.get(str(i)) if isinstance(values,dict) else values[i]
                assert value is None or (type(value) in (int,float) and value>=0 and int(value)==value),(topic,record,value)
                idx=m["cats"].index(record[m["cat"]])
                key=(record["Tid"],reverse[record["Kon"]] if topic!="household" else "totalt")
                row=packs[key].setdefault(code,[None]*len(m["cats"]))
                row[idx]=None if value is None else int(value)
            print(topic,version,offset,len(regions),ys,flush=True)
    for key,rows in packs.items():
        assert set(rows)==names[version],(topic,key,len(rows))
        # Staging files are outside published directory.
        (STAGE/(topic+"-"+key[0]+"-"+key[1]+".json")).write_text(json.dumps(rows,ensure_ascii=False,separators=(",",":")))
    return downloaded
STAGE=ROOT.parent/"demographic-staging";STAGE.mkdir(exist_ok=True)
transfer={}
for topic in TABLES:
    transfer[topic]=sum(fetch_version(topic,v) for v in ("2018","2025"))
def fetch(topic,year,sex):
    return json.loads((STAGE/(topic+"-"+year+"-"+sex+".json")).read_text()),0
# Build packages by year/sex, storing three source-total overrides only when
# different from age total, including explicit null; absent override means exact equality.
manifest={"format":"demographic-v1","years":sorted(set().union(*(set(m["years"]) for m in metadata.values()))),"sexes":SEXES,"sources":{},"packages":{},"total_comparison":{},"geography":{"through_2023":"2018","from_2024":"2025"},"api_download_bytes":transfer,"policy":"Published counts retained exactly. Shares computed on demand from source-specific published total; null or zero denominator yields null. No reconstruction of CKM totals."}
for topic,m in metadata.items():
    manifest["sources"][topic]={"table":m["table"],"categories":m["labels"],"total_index":m["total"],"years":m["years"],"sexes":list(m["sexmap"])}
for year in manifest["years"]:
    for sex in SEXES:
        available=[t for t,m in metadata.items() if year in m["years"] and sex in m["sexmap"] and t!="household"]
        if not available:continue
        assert "age" in available
        source={};transferred=0
        for t in available:
            source[t],size=fetch(t,year,sex);transferred+=size
        packed={};overrides={};comparisons={}
        for t in available:
            if t=="age":continue
            comparisons[t]=Counter()
        for code,age_row in sorted(source["age"].items()):
            row={"age":age_row}
            total=age_row[metadata["age"]["total"]]
            for t in available:
                if t=="age":continue
                original=source[t][code];ti=metadata[t]["total"];actual=original[ti]
                row[t]=original[:ti]+original[ti+1:]
                comparisons[t]["equal" if actual==total else "different"]+=1
                if actual!=total:overrides.setdefault(code,{})[t]=actual
                restored=row[t][:ti]+[overrides.get(code,{}).get(t,total)]+row[t][ti:]
                assert restored==original
            packed[code]=row
        key=f"demographic-{year}-{sex}"
        obj={"rows":packed,"total_overrides":overrides}
        manifest["packages"][key]={**dump(ROOT/(key+".json"),obj),"download_bytes":transferred,"areas":len(packed)}
        manifest["total_comparison"][key]={t:dict(c) for t,c in comparisons.items()}
        print(key,manifest["packages"][key],manifest["total_comparison"][key],flush=True)
    if year in metadata["household"]["years"]:
        rows,size=fetch("household",year,"totalt")
        key=f"household-{year}"
        manifest["packages"][key]={**dump(ROOT/(key+".json"),rows),"download_bytes":size,"areas":len(rows)}
        print(key,manifest["packages"][key],flush=True)
(ROOT/"demographic-manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
shutil.rmtree(STAGE)
print("Demographic build complete",len(manifest["packages"]), "packages",flush=True)
