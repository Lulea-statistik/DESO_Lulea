"""Numerically verify BAS Leaflet maps against annual source packages and verified geometry."""
import json
import math
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
ROOT=Path("site/data")
GEO=Path("site/geo")
COLORS=["#eff3ff","#bdd7e7","#6baed6","#3182bd","#08519c"]
STATUS={"employed":"0000089X","unemployed":"0000089W","labour_force":"0000089V","outside":"0000089Z","population":"0000089Y"}
LABELS={"employed":"Sysselsättningsgrad","unemployed":"Arbetslöshet","labour_force":"Arbetskraftsdeltagande","outside":"Andel utanför arbetskraften","population":"Befolkning totalt","Q":"Vård och omsorg","550":"Offentlig förvaltning","030":"Näringslivet"}
COUNTS={"employed":"Sysselsatta","unemployed":"Arbetslösa","labour_force":"Arbetskraften","outside":"Utanför arbetskraften"}
def read(name):return json.loads((ROOT/name).read_text(encoding="utf-8"))
m=read("bas-manifest.json");groups=read("reference-groups.json")
geo=json.loads((GEO/"manifest.json").read_text(encoding="utf-8"))
def cell(p,row,sel):
    i=0
    for d in p["axis_order"]:
        a=p["axes"][d];v=sel.get(d,a[0] if len(a)==1 else None)
        if v not in a:return None
        i=i*len(a)+a.index(v)
    return row[i]
def value(p,row,kind,role,age,sex,share):
    if kind=="status":
        n=cell(p,row,{"Kon":sex,"Alder":age,"ContentsCode":STATUS[role]})
        d=cell(p,row,{"Kon":sex,"Alder":age,"ContentsCode":STATUS["labour_force" if role=="unemployed" else "population"]})
    else:
        dim="SNI2007" if kind=="industry" else "ArbetsSektor";total="A-U+US" if kind=="industry" else "010"
        n=cell(p,row,{"Kon":sex,dim:role});d=cell(p,row,{"Kon":sex,dim:total})
    return None if n is None or share and (d is None or d<=0) else 100*n/d if share else n
def includes(code,scope,mun):
    if scope=="all":return True
    if scope=="local":return code.startswith(mun)
    if scope=="county":return code.startswith(mun[:2])
    return groups[scope].get(code[:4],{}).get("id")==groups[scope][mun]["id"]
def check(page,y,kind,role,age,sex,share,scope="local",mun="2580",original=False):
    key=f"bas-{kind}-deso-{y}";p=read(key+".json");meta=m["packages"][key];version="2025" if int(y)>=2024 else "2018"
    assert meta["geography_version"]==version and geo[version]["source_epsg"]==3006 and geo[version]["geojson_epsg"]==4326
    label=LABELS[role] if share else COUNTS.get(role,LABELS[role])
    title=f"{label} · {'%' if share else 'Antal personer'} · {age.replace('-','–')} år · {sex}"
    expect(page.locator("#mapTitle")).to_have_text(f"Geografisk fördelning – {title} ({y})",timeout=120000)
    expect(page.locator("#mapRun")).to_be_enabled(timeout=180000)
    expect(page.locator("#mapInfo")).to_contain_text("DeSO "+version)
    expect(page.locator("#mapInfo")).to_contain_text(meta["source"])
    expect(page.locator("#mapBasInfo")).to_contain_text(meta["source"])
    expected={k:value(p,r,kind,role,age,{"totalt":"1+2","män":"1","kvinnor":"2"}[sex],share) for k,r in p["rows"].items() if includes(k,scope,mun)}
    got=page.evaluate("""()=>mapLayer.getLayers().map(l=>({code:l.feature.properties.desokod,color:l.options.fillColor,tooltip:l.getTooltip().getContent().lastElementChild.textContent}))""")
    assert len(got)==len(expected) and {r["code"] for r in got}==set(expected)
    valid=[v for v in expected.values() if v is not None];lo=min(valid,default=0);hi=max(valid,default=0)
    labels=page.evaluate("(v)=>v.map(x=>x===null?'Saknat värde':(x===0?0:x).toLocaleString('sv-SE',{maximumFractionDigits:2}))",[expected[r["code"]] for r in got])
    for row,text in zip(got,labels):
        v=expected[row["code"]]
        color="#b7bdc5" if v is None else COLORS[2] if hi==lo else COLORS[max(0,min(4,math.floor((v-lo)/((hi-lo)/5))))]
        assert row["color"]==color,(row,v)
        assert row["tooltip"]==f"{title}: {text}",(row,text)
    assert page.locator("#mapLegend").inner_text().endswith("Saknat värde")
    if original:
        features=page.evaluate("()=>mapLayer.getLayers().map(l=>l.feature)")
        ref=json.loads((GEO/f"deso-{version}-{mun[:2]}.json").read_text(encoding="utf-8"))
        exact={f["properties"]["desokod"]:f for f in ref["features"] if includes(f["properties"]["desokod"],scope,mun)}
        assert {f["properties"]["desokod"]:f for f in features}==exact
    print("BAS map verified",y,kind,role,sex,age,scope,len(got),"valid",len(valid),flush=True)

with sync_playwright() as p:
    browser=p.chromium.launch(args=["--enable-unsafe-swiftshader"])
    page=browser.new_page(viewport={"width":1440,"height":1000});errors=[];requests=[]
    page.on("pageerror",lambda e:errors.append(str(e)));page.on("request",lambda r:requests.append(r.url))
    page.goto("http://127.0.0.1:8765/kartor.html")
    expect(page.locator("#mapInfo")).to_contain_text("48 DeSO",timeout=120000)
    assert not any("/data/bas-status-deso-" in u for u in requests)
    page.goto("http://127.0.0.1:8765/kartor.html?source=bas")
    y=m["years"][-1]
    expect(page.locator("#xs")).to_have_value("bas-status",timeout=120000)
    expect(page.locator("#year")).to_have_value(y)
    expect(page.locator("#xa")).to_have_value("20-64")
    expect(page.locator("#xc")).to_have_value("employed")
    expect(page.locator("#xm")).to_have_value("Andel (%)")
    expect(page.locator("#sex")).to_be_enabled()
    check(page,y,"status","employed","20-64","totalt",True,original=True)
    assert any(u.endswith(f"/data/bas-status-deso-{y}.bin") for u in requests)
    assert not any(u.endswith(f"/data/bas-status-deso-{y}.json") for u in requests)
    page.evaluate("()=>{window.basLayer=mapLayer;window.basZoom=mapInstance.getZoom()}")
    n_geo=len([u for u in requests if "/geo/" in u and u.endswith(".bin")]);n_data=len([u for u in requests if "/data/bas-status-deso-" in u])
    for role in ("unemployed","labour_force","outside"):
        page.locator("#xc").select_option(role)
        check(page,y,"status",role,"20-64","totalt",True)
    page.locator("#sex").select_option("kvinnor")
    page.locator("#xc").select_option("unemployed")
    check(page,y,"status","unemployed","20-64","kvinnor",True)
    page.locator("#xm").select_option("Antal personer")
    check(page,y,"status","unemployed","20-64","kvinnor",False)
    assert page.evaluate("()=>mapLayer===window.basLayer&&mapInstance.getZoom()===window.basZoom")
    assert len([u for u in requests if "/geo/" in u and u.endswith(".bin")])==n_geo
    assert len([u for u in requests if "/data/bas-status-deso-" in u])==n_data
    page.locator("#year").select_option("2023")
    check(page,"2023","status","unemployed","20-64","kvinnor",False,original=True)
    assert "20-65" not in page.locator("#xa option").evaluate_all("(els)=>els.map(e=>e.value)")
    page.locator("#year").select_option("2024")
    check(page,"2024","status","unemployed","20-64","kvinnor",False,original=True)
    page.locator("#year").select_option(y)
    page.locator("#xs").select_option("bas-industry")
    expect(page.locator("#xa")).to_have_value("15-74")
    expect(page.locator("#xa")).to_be_disabled()
    page.locator("#xc").select_option("Q")
    page.locator("#xm").select_option("Andel (%)")
    check(page,y,"industry","Q","15-74","kvinnor",True)
    page.locator("#xs").select_option("bas-sector")
    page.locator("#xc").select_option("550")
    page.locator("#xm").select_option("Andel (%)")
    check(page,y,"sector","550","15-74","kvinnor",True)
    # Verify viewport detail before the much larger national overview, as in the
    # education map test. Do not retain nationwide canvas layers during zoom tests.
    for scope in ("county","fa"):
        page.locator("#mapScope").select_option(scope)
        check(page,y,"sector","550","15-74","kvinnor",True,scope)
    expect(page.locator("#mapInfo")).to_contain_text("Översiktsgeometri")
    page.wait_for_function("()=>viewportDetail!==null&&!mapInstance._animatingZoom",timeout=30000)
    page.evaluate("()=>{mapInstance.stop();mapInstance.setView([65.6,22.1],5,{animate:false})}")
    expect(page.locator("#mapDetailInfo")).to_contain_text("Zooma in",timeout=30000)
    assert page.evaluate("()=>mapInstance.getZoom()")==5
    # setView returns the Leaflet map itself; do not serialize that object to Python.
    page.evaluate("()=>{mapInstance.setView([65.6,22.1],10,{animate:false});}")
    assert page.evaluate("()=>mapInstance.getZoom()")==10
    expect(page.locator("#mapDetailInfo")).to_contain_text("Fullständig originalgeometri",timeout=120000)
    assert page.evaluate("()=>!mapInstance.hasLayer(mapLayer)&&mapInstance.hasLayer(viewportDetail.layer)")
    detail=page.evaluate("()=>viewportDetail.layer.getLayers().map(l=>({feature:l.feature,color:l.options.fillColor}))")
    counties={r["feature"]["properties"]["desokod"][:2] for r in detail};assert "25" in counties
    expected={}
    for c in counties:
        fc=json.loads((GEO/f"deso-2025-{c}.json").read_text(encoding="utf-8"))
        expected.update({f["properties"]["desokod"]:f for f in fc["features"] if includes(f["properties"]["desokod"],"fa","2580")})
    colors=page.evaluate("()=>Object.fromEntries(mapLayer.getLayers().map(l=>[l.feature.properties.desokod,l.options.fillColor]))")
    assert len(detail)==len(expected)
    for row in detail:
        k=row["feature"]["properties"]["desokod"];assert row["feature"]==expected[k] and row["color"]==colors[k]
    page.locator("#mapFullDetail").check()
    expect(page.locator("#mapInfo")).to_contain_text("Fullständig geometri",timeout=180000)
    check(page,y,"sector","550","15-74","kvinnor",True,"fa")
    page.locator("#mapFullDetail").uncheck()
    expect(page.locator("#mapInfo")).to_contain_text("Översiktsgeometri",timeout=180000)
    for scope in ("skr","all"):
        page.locator("#mapScope").select_option(scope)
        check(page,y,"sector","550","15-74","kvinnor",True,scope)
    expect(page.locator("#mapInfo")).to_contain_text("Översiktsgeometri")
    assert page.evaluate("()=>mapLayer.getLayers().length")==6160
    page.locator("#mapScope").select_option("local")
    page.locator("#focusSearch").fill("Boden");page.get_by_role("option",name="Boden",exact=True).click()
    check(page,y,"sector","550","15-74","kvinnor",True,"local","2582",original=True)
    page.locator("#xs").select_option("standard")
    expect(page.locator("#mapBasInfo")).to_be_hidden()
    expect(page.locator("#mapRun")).to_be_enabled(timeout=120000)
    assert not any("plotly" in u for u in requests)
    assert not errors,errors
    browser.close()
print("BAS maps: source values, rendered colors and tooltips, geographic coverage, CRS, cache and original detail verified",flush=True)
