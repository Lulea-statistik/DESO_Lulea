"""Check rendered Leaflet values and geographic coverage against verified SCB education packages."""
import json
import math
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

ROOT=Path("site/data")
COLORS=["#eff3ff","#bdd7e7","#6baed6","#3182bd","#08519c"]
LABELS={
    "total":"Totalt antal personer",
    "pre_secondary":"Förgymnasial utbildning",
    "secondary":"Gymnasial utbildning",
    "post_secondary_short":"Eftergymnasial utbildning, kortare än 3 år",
    "post_secondary_long":"Eftergymnasial utbildning, 3 år eller mer",
    "unknown":"Uppgift om utbildningsnivå saknas",
    "post_secondary":"Eftergymnasial utbildning totalt",
}
def read(name):
    return json.loads((ROOT/name).read_text(encoding="utf-8"))
manifest=read("education-manifest.json")
groups=read("reference-groups.json")

def source(year):
    return next((table,s) for table,s in manifest["sources"].items() if year in s["years"])

def value(row,role,share,roles):
    total=sum(row) if all(v is not None for v in row) else None
    if role=="total":
        n=total
    elif role=="post_secondary":
        a,b=[row[roles.index(r)] for r in ("post_secondary_short","post_secondary_long")]
        n=a+b if a is not None and b is not None else None
    else:
        n=row[roles.index(role)]
    return (100*n/total if n is not None and total else None) if share else n

def check(page,year,role,measure,scope,municipality="2580"):
    table,src=source(year)
    version=src["deso_version"]
    title=f"{LABELS[role]} · {measure} · {src['age_by_year'][year]} år"
    expect(page.locator("#mapTitle")).to_have_text(f"Geografisk fördelning – {title} ({year})",timeout=120000)
    expect(page.locator("#mapRun")).to_be_enabled(timeout=180000)
    expect(page.locator("#mapInfo")).to_contain_text("DeSO "+version)
    expect(page.locator("#mapEducationInfo")).to_contain_text(table)
    expect(page.locator("#mapEducationInfo")).to_contain_text(src["age_by_year"][year])
    assert page.locator("#mapEducationInfo").is_visible()
    rows=read(f"education-deso-{year}.json")
    names=read(f"names-{version}.json")
    assert set(rows)==set(names)
    def includes(code):
        if scope=="all": return True
        if scope=="local": return code.startswith(municipality)
        if scope=="county": return code.startswith(municipality[:2])
        return groups[scope].get(code[:4],{}).get("id")==groups[scope][municipality]["id"]
    expected={k:value(r,role,measure=="Andel (%)",src["category_roles"]) for k,r in rows.items() if includes(k)}
    observed=page.evaluate("""()=>mapLayer.getLayers().map(l=>({code:l.feature.properties.desokod,color:l.options.fillColor,tooltip:l.getTooltip().getContent().lastElementChild.textContent}))""")
    assert len(observed)==len(expected) and {r["code"] for r in observed}==set(expected)
    # Verify both the actual rendered tooltip and its fill class.
    valid=[v for v in expected.values() if v is not None]
    lo,hi=min(valid),max(valid)
    labels=page.evaluate("(v)=>v.map(x=>x===null?'Saknat värde':(x===0?0:x).toLocaleString('sv-SE',{maximumFractionDigits:2}))",[expected[r["code"]] for r in observed])
    for row,label in zip(observed,labels):
        v=expected[row["code"]]
        color="#b7bdc5" if v is None else COLORS[2] if hi==lo else COLORS[max(0,min(4,math.floor((v-lo)/((hi-lo)/5))))]
        assert row["color"]==color,(row,v)
        assert row["tooltip"]==f"{title}: {label}",(row,label)
    assert page.locator("#mapLegend").inner_text().endswith("Saknat värde")
    print("Education map verified",year,scope,role,measure,len(observed),flush=True)

with sync_playwright() as p:
    browser=p.chromium.launch(args=["--enable-unsafe-swiftshader"])
    page=browser.new_page(viewport={"width":1440,"height":1000})
    errors=[];requests=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.on("request",lambda r:requests.append(r.url))
    page.goto("http://127.0.0.1:8765/kartor.html")
    expect(page.locator("#mapInfo")).to_contain_text("48 DeSO",timeout=120000)
    assert not any("/data/education-deso-" in u for u in requests)
    page.locator("#xs").select_option("education")
    expect(page.locator("#sex")).to_be_disabled()
    expect(page.locator("#xa")).to_be_disabled()
    assert set(page.locator("#year option").evaluate_all("(els)=>els.map(e=>e.value)"))==set(manifest["years"])
    assert set(page.locator("#xc option").evaluate_all("(els)=>els.map(e=>e.value)"))==set(LABELS)
    latest=manifest["years"][-1]
    page.locator("#year").select_option(latest)
    expect(page.locator("#xc")).to_have_value("post_secondary")
    expect(page.locator("#xm")).to_have_value("Andel (%)")
    check(page,latest,"post_secondary","Andel (%)","local")
    assert any(u.endswith(f"/data/education-deso-{latest}.bin") for u in requests)
    assert not any(u.endswith(f"/data/education-deso-{latest}.json") for u in requests)
    page.evaluate("()=>{window.educationLayer=mapLayer;window.educationZoom=mapInstance.getZoom()}")
    n_geo=len([u for u in requests if "/geo/" in u and u.endswith(".bin")])
    n_data=len([u for u in requests if "/data/education-deso-" in u])
    for role in LABELS:
        if role=="total": continue
        page.locator("#xc").select_option(role)
        page.locator("#xm").select_option("Andel (%)")
        check(page,latest,role,"Andel (%)","local")
        page.locator("#xm").select_option("Antal personer")
        check(page,latest,role,"Antal personer","local")
    page.locator("#xc").select_option("total")
    expect(page.locator("#xm")).to_be_disabled()
    expect(page.locator("#xm")).to_have_value("Antal personer")
    check(page,latest,"total","Antal personer","local")
    assert page.evaluate("()=>mapLayer===window.educationLayer&&mapInstance.getZoom()===window.educationZoom")
    assert len([u for u in requests if "/geo/" in u and u.endswith(".bin")])==n_geo
    assert len([u for u in requests if "/data/education-deso-" in u])==n_data
    # Method breaks on either side of 2023 and 2024.
    for year in ("2022","2023","2024"):
        page.locator("#year").select_option(year)
        check(page,year,"total","Antal personer","local")
    page.locator("#year").select_option(latest)
    page.locator("#mapScope").select_option("county")
    check(page,latest,"total","Antal personer","county")
    page.locator("#mapScope").select_option("fa")
    check(page,latest,"total","Antal personer","fa")
    expect(page.locator("#mapInfo")).to_contain_text("Översiktsgeometri")
    # Zoom-driven original detail must not introduce members outside FA25.
    page.wait_for_function("()=>viewportDetail!==null&&!mapInstance._animatingZoom",timeout=30000)
    page.evaluate("()=>{mapInstance.stop();mapInstance.setView([65.6,22.1],5,{animate:false});}")
    expect(page.locator("#mapDetailInfo")).to_contain_text("Zooma in",timeout=30000)
    assert page.evaluate("()=>mapInstance.getZoom()")==5
    page.evaluate("()=>{mapInstance.setView([65.6,22.1],10,{animate:false});}")
    assert page.evaluate("()=>mapInstance.getZoom()")==10
    print("FA viewport zoom:",page.evaluate("()=>({zoom:mapInstance.getZoom(),counties:viewportDetail.counties,token:viewportDetail.token,mapSeq})"),flush=True)
    expect(page.locator("#mapDetailInfo")).to_contain_text("Fullständig originalgeometri",timeout=120000)
    assert page.evaluate("()=>!mapInstance.hasLayer(mapLayer)&&mapInstance.hasLayer(viewportDetail.layer)")
    detail=page.evaluate("()=>viewportDetail.layer.getLayers().map(l=>({code:l.feature.properties.desokod,feature:l.feature,color:l.options.fillColor}))")
    counties={r["code"][:2] for r in detail}
    assert "25" in counties
    expected={}
    for county in counties:
        fc=json.loads(Path(f"site/geo/deso-2025-{county}.json").read_text())
        for f in fc["features"]:
            k=f["properties"]["desokod"]
            if groups["fa"].get(k[:4],{}).get("id")==groups["fa"]["2580"]["id"]:
                expected[k]=f
    assert len(detail)==len(expected) and {r["code"] for r in detail}==set(expected)
    overview_colors=page.evaluate("()=>Object.fromEntries(mapLayer.getLayers().map(l=>[l.feature.properties.desokod,l.options.fillColor]))")
    for r in detail:
        assert r["feature"]==expected[r["code"]]
        assert r["color"]==overview_colors[r["code"]]
    print("FA viewport detail: filtered original polygons and matching colors verified",flush=True)
    page.locator("#mapFullDetail").check()
    # Title is the same when quality mode alone changes; await completed status.
    expect(page.locator("#mapInfo")).to_contain_text("Fullständig geometri",timeout=180000)
    check(page,latest,"total","Antal personer","fa")
    page.locator("#mapFullDetail").uncheck()
    expect(page.locator("#mapInfo")).to_contain_text("Översiktsgeometri",timeout=180000)
    page.locator("#mapScope").select_option("skr")
    check(page,latest,"total","Antal personer","skr")
    page.locator("#mapScope").select_option("all")
    check(page,latest,"total","Antal personer","all")
    assert page.evaluate("()=>mapLayer.getLayers().length")==6160
    page.locator("#mapScope").select_option("local")
    page.locator("#focusSearch").fill("Boden")
    page.get_by_role("option",name="Boden",exact=True).click()
    check(page,latest,"total","Antal personer","local","2582")
    page.locator("#xs").select_option("standard")
    expect(page.locator("#mapEducationInfo")).to_be_hidden()
    expect(page.locator("#mapRun")).to_be_enabled(timeout=120000)
    assert not any("plotly" in u for u in requests)
    assert not errors,errors
    page.goto("http://127.0.0.1:8765/kartor.html?source=education")
    expect(page.locator("#xs")).to_have_value("education",timeout=120000)
    expect(page.locator("#xc")).to_have_value("post_secondary")
    check(page,latest,"post_secondary","Andel (%)","local")
    assert not errors,errors
    browser.close()
print("Education map numerical, geographic and cache checks passed",flush=True)
