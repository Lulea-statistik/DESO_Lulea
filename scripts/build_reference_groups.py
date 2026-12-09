import json,sys
from pathlib import Path
from openpyxl import load_workbook
out=Path(sys.argv[3])
names=json.loads((out/"names-2025.json").read_text())
expected={k[:4] for k in names}
assert len(expected)==290
fa={};skr={}
def add(target,code,group,name):
    code=str(code).strip().zfill(4)
    assert code in expected and code not in target,(code,group)
    target[code]={"id":str(group).strip(),"name":str(name).strip()}
for group,name,municipality,code in load_workbook(sys.argv[1],read_only=True,data_only=True)["FA25"].iter_rows(min_row=2,values_only=True):
    add(fa,code,group,name)
for row in load_workbook(sys.argv[2],read_only=True,data_only=True)["Bilaga1 Lista alla kommuner"].iter_rows(values_only=True):
    group,code,municipality,main,name,*_=row
    if str(code).strip().isdigit():add(skr,code,group,name)
for label,table in (("fa",fa),("skr",skr)):
    assert set(table)==expected,(label,expected-set(table))
    groups={}
    for v in table.values():
        assert groups.setdefault(v["id"],v["name"])==v["name"]
    print(label,len(table),"municipalities",len(groups),"groups",flush=True)
assert {k for k,v in fa.items() if v["id"]==fa["2580"]["id"]}=={"2514","2560","2580","2581","2582"}
assert skr["2580"]["id"]=="B3" and skr["2582"]["id"]=="B5"
assert len({v["id"] for v in skr.values()})==9
(out/"reference-groups.json").write_text(json.dumps({"fa":fa,"skr":skr,"versions":{"fa":"FA25","skr":"SKR 2023"}},ensure_ascii=False),encoding="utf-8")
