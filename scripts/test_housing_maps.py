"""Verify the housing source on the map against annual SCB packages."""
import json
import math
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

ROOT = Path("site/data")
COLORS = ["#eff3ff","#bdd7e7","#6baed6","#3182bd","#08519c"]
def read(name):
    return json.loads((ROOT / name).read_text())
manifest = read("housing-manifest.json")
def check(page, year, category, measure, scope, municipality="2580"):
    version = "2025" if int(year) >= 2024 else "2018"
    expect(page.locator("#mapTitle")).to_have_text(f"Geografisk fördelning – {category} · {measure} ({year})",timeout=120000)
    expect(page.locator("#mapInfo")).to_contain_text("DeSO "+version)
    expect(page.locator("#mapRun")).to_be_enabled(timeout=120000)
    rows=read(f"housing-deso-{year}.json")
    cats=next(s["categories"] for s in manifest["sources"].values() if year in s["years"])
    selected={k:r for k,r in rows.items() if scope=="all" or k.startswith(municipality if scope=="local" else municipality[:2])}
    def value(r):
        total=sum(r) if len(r)==4 and all(v is not None for v in r) else None
        v=total if category=="Totalt antal bostäder" else r[cats.index(category)]
        if v is None or (measure=="Andel (%)" and not total):
            return None
        return 100*v/total if measure=="Andel (%)" else v
    expected={k:value(r) for k,r in selected.items()}
    observed=page.evaluate("""()=>mapLayer.getLayers().map(l=>({code:l.feature.properties.desokod,color:l.options.fillColor,tooltip:l.getTooltip().getContent().lastElementChild.textContent}))""")
    assert set(r["code"] for r in observed)==set(expected)
    valid=[v for v in expected.values() if v is not None]
    lo,hi=min(valid),max(valid)
    # Playwright's cross-language transport may encode Python 0.0 as JS -0.
    # Housing counts and shares are nonnegative; canonicalize signed zero only.
    labels=page.evaluate("(v)=>v.map(x=>x===null?'Saknat värde':(x===0?0:x).toLocaleString('sv-SE',{maximumFractionDigits:2}))",[expected[r["code"]] for r in observed])
    for row,label in zip(observed,labels):
        v=expected[row["code"]]
        color="#b7bdc5" if v is None else COLORS[2] if hi==lo else COLORS[max(0,min(4,math.floor((v-lo)/((hi-lo)/5))))]
        assert row["color"]==color,(row,v)
        assert row["tooltip"]==f"{category} · {measure}: {label}",(row,label)
    assert page.locator("#mapLegend").inner_text().endswith("Saknat värde")
    print("Housing map verified",year,scope,category,measure,len(observed),flush=True)

with sync_playwright() as p:
    browser=p.chromium.launch(args=["--enable-unsafe-swiftshader"])
    page=browser.new_page(viewport={"width":1440,"height":1000})
    errors=[];requests=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.on("request",lambda r:requests.append(r.url))
    page.goto("http://127.0.0.1:8765/kartor.html")
    expect(page.locator("#mapInfo")).to_contain_text("48 DeSO",timeout=120000)
    assert not any("/data/housing-deso-" in u for u in requests),requests
    page.locator("#xs").select_option("housing")
    assert set(page.locator("#year option").evaluate_all("(els)=>els.map(e=>e.value)"))==set(manifest["years"])
    expect(page.locator("#sex")).to_be_disabled()
    expect(page.locator("#xa")).to_be_disabled()
    year=manifest["years"][-1]
    page.locator("#year").select_option(year)
    page.locator("#xc").select_option("hyresrätt")
    page.locator("#xm").select_option("Andel (%)")
    check(page,year,"hyresrätt","Andel (%)","local")
    assert any(u.endswith(f"/data/housing-deso-{year}.bin") for u in requests)
    assert not any(u.endswith(f"/data/housing-deso-{year}.json") for u in requests)
    page.evaluate("()=>{window.housingMapLayer=mapLayer;window.housingMapZoom=mapInstance.getZoom()}")
    n=len([u for u in requests if "/geo/" in u and u.endswith(".bin")])
    page.locator("#xc").select_option("bostadsrätt")
    check(page,year,"bostadsrätt","Andel (%)","local")
    assert page.evaluate("()=>mapLayer===window.housingMapLayer&&mapInstance.getZoom()===window.housingMapZoom")
    assert len([u for u in requests if "/geo/" in u and u.endswith(".bin")])==n
    page.locator("#xc").select_option("Totalt antal bostäder")
    expect(page.locator("#xm")).to_be_disabled()
    expect(page.locator("#xm")).to_have_value("Antal bostäder")
    check(page,year,"Totalt antal bostäder","Antal bostäder","local")
    page.locator("#year").select_option("2023")
    check(page,"2023","Totalt antal bostäder","Antal bostäder","local")
    assert page.evaluate("()=>mapLayer.getLayers().length")==46
    page.locator("#mapScope").select_option("county")
    expect(page.locator("#mapInfo")).to_contain_text("Fullständig geometri",timeout=120000)
    expect(page.locator("#mapRun")).to_be_enabled(timeout=120000)
    check(page,"2023","Totalt antal bostäder","Antal bostäder","county")
    page.locator("#year").select_option(year)
    page.locator("#mapScope").select_option("all")
    expect(page.locator("#mapInfo")).to_contain_text("Översiktsgeometri",timeout=120000)
    check(page,year,"Totalt antal bostäder","Antal bostäder","all")
    assert page.evaluate("()=>mapLayer.getLayers().length")==6160
    assert not any("plotly" in u for u in requests)
    assert not errors,errors
    browser.close()
print("Housing map coverage, exact tooltip values, color bins, geographic versions and geometry reuse verified",flush=True)
