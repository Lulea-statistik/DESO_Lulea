"""Verify housing time aggregation, coverage, geographic break and column caching."""
import json
import math
import statistics
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
ROOT=Path("site/data")
def read(name):return json.loads((ROOT/name).read_text())
manifest=read("housing-manifest.json")
years=manifest["years"]
packs={year:read(f"housing-deso-{year}.json") for year in years}
cats={year:next(s["categories"] for s in manifest["sources"].values() if year in s["years"]) for year in years}
def quantile(values,p):
    a=sorted(values)
    i=(len(a)-1)*p
    j=math.floor(i)
    return a[j]+(a[min(j+1,len(a)-1)]-a[j])*(i-j)
def verify(page,municipality,name,category,measure,mode,scope):
    metric={"median":"Median per DeSO","mean":"Medelvärde per DeSO","sum":"Summa av publicerade DeSO-värden","housingWeighted":"Andel av summerat bostadsbestånd"}[mode]
    expect(page.locator("#timeTitle")).to_have_text(f"{metric} – {category} · {measure} i {name}, {years[0]}–{years[-1]}",timeout=120000)
    expect(page.locator("#timeRun")).to_be_enabled(timeout=120000)
    expect(page.locator("#timeInfo")).to_contain_text(f"{len(years)} år · {name}")
    traces=page.evaluate("()=>document.getElementById('timePlot').data")
    for local in (True,False):
        label=name if local else ("Övriga Sverige" if scope=="all" else "Övriga länet")
        group=[t for t in traces if t.get("name")==label and t.get("mode")=="lines+markers"]
        assert len(group)==2,(label,group)
        assert all(max(t["x"])<=2023 or min(t["x"])>=2024 for t in group)
        actual={str(y):(v,d) for t in group for y,v,d in zip(t["x"],t["y"],t["customdata"])}
        assert set(actual)==set(years)
        for year in years:
            selected=[r for k,r in packs[year].items() if k.startswith(municipality)==local and (scope=="all" or k.startswith(municipality[:2]))]
            entries=[]
            for row in selected:
                total=sum(row) if all(v is not None for v in row) else None
                v=total if category=="Totalt antal bostäder" else row[cats[year].index(category)]
                if v is None or measure=="Andel (%)" and not total:continue
                entries.append((100*v/total if measure=="Andel (%)" else v,v,total))
            vals=[r[0] for r in entries]
            expected=(statistics.median(vals) if mode=="median" else statistics.mean(vals) if mode=="mean" else sum(vals) if mode=="sum" else 100*sum(r[1] for r in entries)/sum(r[2] for r in entries)) if vals else None
            value,data=actual[year]
            if expected is None:assert value is None
            else:assert math.isclose(value,expected,rel_tol=1e-10,abs_tol=1e-10),(year,mode,value,expected)
            assert data[0]==len(vals)
            if mode=="median" and vals:
                for i,p in [(1,.25),(2,.75)]:assert math.isclose(data[i],quantile(vals,p),abs_tol=1e-9)
            if mode=="housingWeighted":
                assert data[1]==len(selected)
                assert data[2]==sum(r[2] for r in entries)
    print("Housing time verified",name,scope,category,measure,mode,flush=True)

with sync_playwright() as p:
    browser=p.chromium.launch(args=["--enable-unsafe-swiftshader"])
    page=browser.new_page(viewport={"width":1440,"height":1000})
    errors=[];requests=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.on("request",lambda r:requests.append(r.url))
    page.goto("http://127.0.0.1:8765/tidsutveckling.html")
    expect(page.locator("#timeInfo")).to_contain_text("Median och kvartilintervall",timeout=120000)
    page.locator("#xs").select_option("housing")
    expect(page.locator("#sex")).to_be_disabled()
    expect(page.locator("#xa")).to_be_disabled()
    expect(page.locator("#year")).to_be_hidden()
    assert set(page.locator("#year option").evaluate_all("(els)=>els.map(e=>e.value)"))==set(years)
    page.locator("#xc").select_option("hyresrätt")
    page.locator("#xm").select_option("Andel (%)")
    page.locator("#timeAggregation").select_option("median")
    verify(page,"2580","Luleå","hyresrätt","Andel (%)","median","all")
    page.locator("#timeAggregation").select_option("mean")
    verify(page,"2580","Luleå","hyresrätt","Andel (%)","mean","all")
    page.locator("#timeAggregation").select_option("housingWeighted")
    verify(page,"2580","Luleå","hyresrätt","Andel (%)","housingWeighted","all")
    annual=lambda:len([u for u in requests if "/data/housing-deso-" in u])
    n=annual()
    page.locator("#comparison").select_option("county")
    verify(page,"2580","Luleå","hyresrätt","Andel (%)","housingWeighted","county")
    page.locator("#focusSearch").fill("Boden")
    page.locator("#focusList").get_by_role("option",name="Boden",exact=True).click()
    verify(page,"2582","Boden","hyresrätt","Andel (%)","housingWeighted","county")
    assert annual()==n
    page.locator("#xc").select_option("Totalt antal bostäder")
    expect(page.locator("#xm")).to_be_disabled()
    expect(page.locator("#xm")).to_have_value("Antal bostäder")
    expect(page.locator("#timeAggregation")).to_have_value("median")
    page.locator("#timeAggregation").select_option("sum")
    verify(page,"2582","Boden","Totalt antal bostäder","Antal bostäder","sum","county")
    page.locator("#focusSearch").fill("Luleå")
    page.locator("#focusList").get_by_role("option",name="Luleå",exact=True).click()
    verify(page,"2580","Luleå","Totalt antal bostäder","Antal bostäder","sum","county")
    assert all(u.endswith(".bin") for u in requests if "/data/housing-deso-" in u)
    assert not any("leaflet" in u for u in requests)
    assert not errors,errors
    browser.close()
print("Housing time values, aggregate shares, sums, geographic break and cache verified",flush=True)
