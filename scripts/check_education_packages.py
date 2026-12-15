"""Verify every education package after building or restoring a snapshot."""
import gzip
import hashlib
import json
import re
import sys
from pathlib import Path
from build_education import ROLES, category_role

root=Path(sys.argv[1])
def read(name):return json.loads((root/name).read_text(encoding="utf-8"))
m=read("education-manifest.json")
years=m["years"]
assert m["format"]=="education-level-v1"
assert years==list(map(str,range(2015,int(years[-1])+1))) and int(years[-1])>=2025
assert set(m["sources"])=={"TAB5956","TAB6534"}
assert m["category_roles"]==list(ROLES)
assert set(m["packages"])=={f"education-{level}-{y}" for y in years for level in ("deso","regso","reference")}|{"education-regso-names-2020","education-regso-names-2025"}
packs={}
raw_bytes=packed_bytes=0
for key,info in m["packages"].items():
    raw=(root/(key+".json")).read_bytes()
    packed=(root/(key+".bin")).read_bytes()
    assert gzip.decompress(packed)==raw
    assert hashlib.sha256(raw).hexdigest()==info["sha256"]
    assert len(raw)==info["raw_bytes"] and len(packed)==info["gzip_bytes"]
    packs[key]=json.loads(raw)
    assert len(packs[key])==info["areas"]
    raw_bytes+=len(raw);packed_bytes+=len(packed)
counts=[]
for year in years:
    table,source=next((k,s) for k,s in m["sources"].items() if year in s["years"])
    dv,rv=("2018","2020") if int(year)<=2023 else ("2025","2025")
    age="25–64" if int(year)<=2022 else "25–65"
    assert (source["deso_version"],source["regso_version"])==(dv,rv)
    assert source["age_by_year"][year]==age
    assert list(map(category_role,source["categories"]))==list(ROLES)
    assert len(set(source["category_codes"]))==5
    deso=read(f"names-{dv}.json")
    regso=read(f"housing-regso-names-{rv}.json")
    assert set(packs[f"education-regso-names-{rv}"])==set(regso)
    references=source["reference_labels"]
    assert {k for k in references if re.fullmatch(r"[0-9]{4}",k)}=={k[:4] for k in deso}
    for level,lookup,version in (("deso",deso,dv),("regso",regso,rv),("reference",references,None)):
        key=f"education-{level}-{year}"
        rows=packs[key];info=m["packages"][key]
        assert set(rows)==set(lookup)
        assert info["source"]==table and info["geography_version"]==version and info["age_group"]==age
        assert all(len(row)==5 and all(v is None or type(v) is int and v>=0 for v in row) for row in rows.values())
        valid=[sum(row[i] is not None for row in rows.values()) for i in range(5)]
        assert valid==info["valid_by_category"]
        assert [len(rows)-n for n in valid]==info["null_by_category"]
        assert info["source_rows"]==len(rows)*5 and info["expected_areas"]==len(rows)
        assert info["lulea_valid_by_category"]==[sum(v[i] is not None for k,v in rows.items() if k.startswith("2580")) for i in range(5)]
        counts.append({"year":year,"age_group":age,"level":level,"areas":len(rows),"valid":sum(valid),"missing":5*len(rows)-sum(valid),"zero":sum(v==0 for row in rows.values() for v in row),"complete_areas":sum(None not in row for row in rows.values())})
for table,source in m["sources"].items():
    assert sum(b["cells"] for b in source["api_batches"])==sum(len(packs[f"education-{level}-{y}"])*5 for y in source["years"] for level in ("deso","regso","reference"))
report={"years":years,"packages":len(packs),"cells":sum(x["valid"]+x["missing"] for x in counts),"valid":sum(x["valid"] for x in counts),"missing":sum(x["missing"] for x in counts),"raw_bytes":raw_bytes,"gzip_bytes":packed_bytes,"coverage":counts}
out=Path("browser-results")
out.mkdir(exist_ok=True)
(out/"education-package-integrity.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
print("EDUCATION PACKAGE INTEGRITY",json.dumps({k:v for k,v in report.items() if k!="coverage"},ensure_ascii=False),flush=True)
