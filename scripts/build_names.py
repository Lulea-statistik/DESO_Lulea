import io, json, re, sys, time, urllib.request, urllib.error, http.client
from pathlib import Path
from openpyxl import load_workbook
root=Path(sys.argv[1])
base="https://www.scb.se/contentassets/923c3627a8a042a5b9215e8ff3bde0a3/"
def download(url):
    for attempt in range(1,6):
        try:
            request=urllib.request.Request(url,headers={"User-Agent":"DESO-Lulea-data-build/1.0"})
            with urllib.request.urlopen(request,timeout=90) as response:
                return response.read()
        except (urllib.error.URLError, http.client.HTTPException, OSError) as exc:
            if isinstance(exc,urllib.error.HTTPError) and exc.code not in (408,429,500,502,503,504):
                raise
            if attempt==5:
                raise
            delay=2**attempt
            print(f"SCB download attempt {attempt}/5 failed: {exc}; retry in {delay}s",flush=True)
            time.sleep(delay)
for version, file in [(2018,"koppling-deso2018-regso2020_2026-03-25.xlsx"),(2025,"koppling-deso2025-regso2025_2026-03-25.xlsx")]:
    book=load_workbook(io.BytesIO(download(base+file)),read_only=True,data_only=True)
    candidates=[]
    for sheet in book:
        rows=list(sheet.values)
        for i,row in enumerate(rows[:30]):
            h=[re.sub(r"[^a-zåäö0-9]","",str(v or "").lower()) for v in row]
            d=[j for j,v in enumerate(h) if v in (f"deso{version}","desokod",f"desokod{version}")]
            n=[j for j,v in enumerate(h) if v in ("regso2020","regso2025","regsonamn","regsonamn2020","regsonamn2025")]
            k=[j for j,v in enumerate(h) if ("kommun" in v or v.startswith("kom")) and any(t in v for t in ("namn","benämning","name"))]
            if len(d)==len(n)==len(k)==1:
                candidates.append((rows[i+1:],d[0],n[0],k[0]))
            print(version,sheet.title,i,row,flush=True) if i<5 else None
    assert len(candidates)==1, "Cannot identify unique SCB columns"
    rows,d,n,k=candidates[0]
    lookup={}
    for row in rows:
        code=str(row[d] or "").strip()
        if not re.fullmatch(r"[0-9]{4}[ABC][0-9]{4}",code): continue
        name,municipality=str(row[n] or "").strip(),str(row[k] or "").strip()
        assert name and municipality,code
        entry=[name,municipality]
        assert code not in lookup or lookup[code]==entry,code
        lookup[code]=entry
    assert len(lookup)==(5984 if version==2018 else 6160),(version,len(lookup))
    assert all(v[1]=="Luleå" for c,v in lookup.items() if c.startswith("2580"))
    assert all(v[1]=="Boden" for c,v in lookup.items() if c.startswith("2582"))
    (root/f"names-{version}.json").write_text(json.dumps(lookup,ensure_ascii=False),encoding="utf-8")
    print(version,len(lookup),flush=True)
