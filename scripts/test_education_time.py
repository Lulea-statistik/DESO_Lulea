"""Numerically verify all years, both breaks and official education reference series."""
import json, math, statistics
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
ROOT=Path("site/data")
def read(name):return json.loads((ROOT/name).read_text(encoding="utf-8"))
manifest=read("education-manifest.json")
years=manifest["years"]
groups=read("reference-groups.json")
packs={y:read(f"education-deso-{y}.json") for y in years}
refs={y:read(f"education-reference-{y}.json") for y in years}
roles={y:next(s["category_roles"] for s in manifest["sources"].values() if y in s["years"]) for y in years}
labels={"total":"Totalt antal personer","pre_secondary":"Förgymnasial utbildning","secondary":"Gymnasial utbildning","post_secondary_short":"Eftergymnasial utbildning, kortare än 3 år","post_secondary_long":"Eftergymnasial utbildning, 3 år eller mer","unknown":"Uppgift om utbildningsnivå saknas","post_secondary":"Eftergymnasial utbildning totalt"}
metrics={"median":"Median per DeSO","mean":"Medelvärde per DeSO","educationWeighted":"Andel av summerat antal personer","sum":"Summa av publicerade DeSO-värden"}
def get(row,year,role,share):
    total=sum(row) if all(v is not None for v in row) else None
    if role=="total": n=total
    elif role=="post_secondary":
        a,b=[row[roles[year].index(r)] for r in ("post_secondary_short","post_secondary_long")]
        n=a+b if a is not None and b is not None else None
    else:n=row[roles[year].index(role)]
    return ((100*n/total if n is not None and total else None) if share else n,n,total)
def close(a,b):
    if b is None:assert a is None,(a,b)
    else:assert a is not None and math.isclose(a,b,abs_tol=1e-8,rel_tol=1e-10),(a,b)
def quantile(values,p):
    x=sorted(values);i=(len(x)-1)*p;j=math.floor(i)
    return x[j]+(x[min(j+1,len(x)-1)]-x[j])*(i-j)
def verify(page,municipality,name,role,share,mode,scope):
    measure="Andel (%)" if share else "Antal personer"
    title=f"{labels[role]} · {measure}"
    expect(page.locator("#timeTitle")).to_have_text(f"{metrics[mode]} – {title} i {name}, {years[0]}–{years[-1]}",timeout=120000)
    expect(page.locator("#timeRun")).to_be_enabled(timeout=120000)
    expect(page.locator("#timeInfo")).to_contain_text(f"{len(years)} år · {name}")
    expect(page.locator("#educationReferenceSection")).to_be_visible()
    traces=page.evaluate("()=>document.getElementById('timePlot').data")
    main=[t for t in traces if t.get("mode")=="lines+markers"]
    def included(k):
        if scope=="all":return True
        if scope=="local":return k.startswith(municipality)
        if scope=="county":return k.startswith(municipality[:2])
        return groups[scope].get(k[:4],{}).get("id")==groups[scope][municipality]["id"]
    for local in (True,False):
        selected=[t for t in main if (t["name"]==name)==local]
        if not local and scope=="local":
            assert not selected
            continue
        assert len(selected)==3,(local,selected)
        assert all(max(t["x"])<=2022 or t["x"]==[2023] or min(t["x"])>=2024 for t in selected)
        actual={str(y):(v,d) for t in selected for y,v,d in zip(t["x"],t["y"],t["customdata"])}
        assert set(actual)==set(years)
        for year in years:
            all_rows=[r for k,r in packs[year].items() if k.startswith(municipality)==local and included(k)]
            valid=[v for r in all_rows if (v:=get(r,year,role,share))[0] is not None]
            vals=[v[0] for v in valid]
            expected=(statistics.median(vals) if mode=="median" else statistics.mean(vals) if mode=="mean" else sum(vals) if mode=="sum" else 100*sum(v[1] for v in valid)/sum(v[2] for v in valid)) if vals else None
            value,data=actual[year]
            close(value,expected)
            assert data[0]==len(vals)
            if mode=="median" and vals:
                close(data[1],quantile(vals,.25));close(data[2],quantile(vals,.75))
            if mode=="educationWeighted":
                assert data[1]==len(all_rows) and data[2]==sum(v[2] for v in valid)
    assert page.evaluate("()=>document.getElementById('timePlot').layout.shapes.map(s=>s.x0).sort()")==[2022.5,2023.5]
    official=page.evaluate("()=>document.getElementById('educationReferencePlot').data")
    assert len(official)==6
    for code in (municipality,municipality[:2],"00"):
        series=[t for t in official if t["legendgroup"]==code]
        assert len(series)==2 and all(max(t["x"])<=2022 or min(t["x"])>=2023 for t in series)
        actual={str(y):(v,d) for t in series for y,v,d in zip(t["x"],t["y"],t["customdata"])}
        assert set(actual)==set(years)
        for year in years:
            v,n,total=get(refs[year][code],year,role,share)
            value,data=actual[year];close(value,v)
            if share and v is not None:assert data==[n,total]
    print("Education time verified",name,scope,role,measure,mode,flush=True)

with sync_playwright() as p:
    browser=p.chromium.launch(args=["--enable-unsafe-swiftshader"])
    page=browser.new_page(viewport={"width":1440,"height":1000})
    errors=[];requests=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.on("request",lambda r:requests.append(r.url))
    page.goto("http://127.0.0.1:8765/tidsutveckling.html")
    expect(page.locator("#timeInfo")).to_contain_text("Median och kvartilintervall",timeout=120000)
    expect(page.locator("#educationReferenceSection")).to_be_hidden()
    assert not any("/data/education-deso-" in u or "/data/education-reference-" in u for u in requests)
    page.locator("#xs").select_option("education")
    expect(page.locator("#sex")).to_be_disabled()
    expect(page.locator("#xa")).to_be_disabled()
    expect(page.locator("#year")).to_be_hidden()
    expect(page.locator("#xc")).to_have_value("post_secondary")
    expect(page.locator("#xm")).to_have_value("Andel (%)")
    assert set(page.locator("#year option").evaluate_all("(els)=>els.map(e=>e.value)"))==set(years)
    verify(page,"2580","Luleå","post_secondary",True,"median","all")
    annual=lambda:len([u for u in requests if "/data/education-deso-" in u or "/data/education-reference-" in u])
    n=annual()
    page.locator("#timeAggregation").select_option("mean")
    verify(page,"2580","Luleå","post_secondary",True,"mean","all")
    page.locator("#timeAggregation").select_option("educationWeighted")
    verify(page,"2580","Luleå","post_secondary",True,"educationWeighted","all")
    for scope in ("county","fa","skr","local"):
        page.locator("#comparison").select_option(scope)
        verify(page,"2580","Luleå","post_secondary",True,"educationWeighted",scope)
    page.locator("#focusSearch").fill("Boden")
    page.locator("#focusList").get_by_role("option",name="Boden",exact=True).click()
    verify(page,"2582","Boden","post_secondary",True,"educationWeighted","local")
    assert annual()==n
    page.locator("#comparison").select_option("county")
    for role in labels:
        if role in ("total","post_secondary"):continue
        page.locator("#xc").select_option(role)
        verify(page,"2582","Boden",role,True,"educationWeighted","county")
    page.locator("#xc").select_option("total")
    expect(page.locator("#xm")).to_be_disabled()
    expect(page.locator("#xm")).to_have_value("Antal personer")
    expect(page.locator("#timeAggregation")).to_have_value("median")
    page.locator("#timeAggregation").select_option("sum")
    verify(page,"2582","Boden","total",False,"sum","county")
    page.locator("#xc").select_option("post_secondary_long")
    verify(page,"2582","Boden","post_secondary_long",False,"sum","county")
    assert all(u.endswith(".bin") for u in requests if "/data/education-deso-" in u or "/data/education-reference-" in u)
    assert not any("leaflet" in u for u in requests)
    page.locator("#xs").select_option("housing")
    expect(page.locator("#educationReferenceSection")).to_be_hidden()
    expect(page.locator("#timeRun")).to_be_enabled(timeout=120000)
    assert not errors,errors
    page.goto("http://127.0.0.1:8765/tidsutveckling.html?source=education")
    expect(page.locator("#xs")).to_have_value("education",timeout=120000)
    verify(page,"2580","Luleå","post_secondary",True,"median","all")
    assert not errors,errors
    browser.close()
print("Education time data, official references, method breaks and caching verified",flush=True)
