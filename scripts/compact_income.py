import csv,json,sys
from pathlib import Path
from decimal import Decimal
root=Path(sys.argv[1])
m=json.loads((root/"manifest.json").read_text())
components=m["components"];measures=m["measures"]
old_bytes=new_bytes=0
for year in m["years"]:
    total=0
    for sex in m["sexes"]:
        path=root/f"{year}-{sex}.csv"
        packed={}
        n=0
        with path.open(encoding="utf-8",newline="") as f:
            for r in csv.DictReader(f):
                idx=components.index(r["component"])*len(measures)+measures.index(r["measure"])
                row=packed.setdefault(r["region"],[None]*(len(components)*len(measures)))
                assert row[idx] is None
                v=Decimal(r["value"])
                number=int(v) if v==v.to_integral_value() else float(v)
                assert Decimal(str(number))==v
                row[idx]=number
                n+=1
        dest=path.with_suffix(".json")
        dest.write_text(json.dumps(packed,separators=(",",":"),allow_nan=False),encoding="utf-8")
        check=json.loads(dest.read_text(),parse_float=Decimal)
        assert set(check)==set(packed)
        with path.open(encoding="utf-8",newline="") as f:
            for r in csv.DictReader(f):
                idx=components.index(r["component"])*len(measures)+measures.index(r["measure"])
                assert Decimal(str(check[r["region"]][idx]))==Decimal(r["value"])
        assert sum(v is not None for row in check.values() for v in row)==n
        old_bytes+=path.stat().st_size;new_bytes+=dest.stat().st_size
        total+=n
        path.unlink()
    assert total==m["audit"][year]["valid"]
m["income_format"]="indexed-json-v1"
(root/"manifest.json").write_text(json.dumps(m,ensure_ascii=False),encoding="utf-8")
print("Income CSV bytes:",old_bytes,"JSON bytes:",new_bytes,"reduction:",1-new_bytes/old_bytes,flush=True)
