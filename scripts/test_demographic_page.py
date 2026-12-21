import json,math,statistics
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
ROOT=Path("site/data")
def read(name):return json.loads((ROOT/name).read_text())
dm=read("demographic-manifest.json")
def col(topic,category,year,sex,prefix="2580"):
    source=dm["sources"][topic];i=source["categories"].index(category);ti=source["total_index"]
    pack=read(f"household-{year}.json" if topic=="household" else f"demographic-{year}-{sex}.json")
    result={}
    for code,row in (pack if topic=="household" else pack["rows"]).items():
        if not code.startswith(prefix):continue
        if topic=="household":v=row[i]
        elif topic=="age":v=row["age"][i]
        elif i==ti:v=pack["total_overrides"].get(code,{}).get(topic,row["age"][dm["sources"]["age"]["total_index"]])
        else:v=row[topic][i-int(i>ti)]
        if v is not None:result[code]=v
    return result
def close(a,b):
    if b is None:assert a is None,(a,b)
    else:assert a is not None and math.isclose(a,b,abs_tol=1e-9,rel_tol=1e-9),(a,b)
def profile(page,year,sex):
    page.locator("#demoPyramid").scroll_into_view_if_needed()
    expect(page.locator("#demoProfileInfo")).to_contain_text(year+" · Summerade DeSO-värden",timeout=120000)
    traces=page.evaluate("()=>document.getElementById('demoPyramid').data")
    for t,g,sign in zip(traces,("män","kvinnor"),(-1,1)):
        for cat,v,d in zip(t["y"],t["x"],t["customdata"]):
            values=col("age",cat,year,g)
            close(v,sign*sum(values.values()) if values else None)
            assert d==[sum(values.values()) if values else None,len(values)]
    for topic,id in (("household","demoHousehold"),("background","demoBackground"),("birth_region","demoBirth"),("civil_status","demoCivil")):
        if year not in dm["sources"][topic]["years"]:
            expect(page.locator("#"+id)).to_contain_text("Statistik saknas")
            continue
        t=page.evaluate("(id)=>document.getElementById(id).data[0]",id)
        source=dm["sources"][topic];g="totalt" if topic=="household" else sex
        totals=col(topic,source["categories"][source["total_index"]],year,g)
        for cat,v,d in zip(t["y"],t["x"],t["customdata"]):
            counts=col(topic,cat,year,g);keys=[k for k in counts if totals.get(k,0)>0]
            numerator=sum(counts[k] for k in keys);denominator=sum(totals[k] for k in keys)
            close(v,100*numerator/denominator if denominator else None)
            assert d==[numerator,denominator,len(keys)]
with sync_playwright() as p:
    browser=p.chromium.launch(args=["--enable-unsafe-swiftshader"])
    page=browser.new_page(viewport={"width":1440,"height":1000});errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
    page.goto("http://127.0.0.1:8765/demografi.html")
    expect(page.locator("#status")).to_contain_text("områden med båda värdena",timeout=90000)
    expect(page.locator("#year")).to_have_value("2025")
    assert set(page.locator("#year option").evaluate_all("(els)=>els.map(e=>e.value)"))==set(dm["years"])
    for a,topic in (("x","age"),("y","background")):
        expect(page.locator("#"+a+"s")).to_have_value("demography")
        expect(page.locator("#"+a+"Topic")).to_have_value(topic)
        assert set(page.locator("#"+a+"Topic option").evaluate_all("(els)=>els.map(e=>e.value)"))=={"age","background","birth_region","civil_status","household"}
        assert page.locator("#"+a+"s option").evaluate_all("(els)=>els.filter(e=>e.textContent.startsWith(\'Demografi\')).map(e=>e.value)")==["demography"]
    profile(page,"2025","totalt")
    page.locator("#year").select_option("2010")
    profile(page,"2010","totalt")
    page.locator("#ys").select_option("demography")
    page.locator("#yTopic").select_option("household")
    assert "2010" not in page.locator("#year option").evaluate_all("(els)=>els.map(e=>e.value)")
    page.locator("#ys").select_option("income")
    expect(page.locator("#yTopic")).to_be_hidden()
    assert set(page.locator("#year option").evaluate_all("(els)=>els.map(e=>e.value)"))==set(read("manifest.json")["years"])
    expect(page.locator("#status")).to_contain_text("områden med båda värdena",timeout=90000)
    page.locator("#ys").select_option("demography")
    page.locator("#yTopic").select_option("background")
    page.locator("#year").select_option("2025")
    page.locator("#sex").select_option("kvinnor")
    expect(page.locator("#axisLock")).to_be_enabled()
    page.wait_for_function("()=>document.getElementById('demoBackground').layout?.title?.text?.endsWith('kvinnor')",timeout=120000)
    profile(page,"2025","kvinnor")
    assert not errors,errors
    page.close()
    for filename in ("kartor.html","tidsutveckling.html"):
        page=browser.new_page(viewport={"width":1440,"height":1000})
        page.goto("http://127.0.0.1:8765/"+filename)
        expect(page.locator("#xs")).to_have_value("standard")
        expect(page.locator("#xTopic")).to_be_hidden()
        page.locator("#xs").select_option("demography")
        expect(page.locator("#xTopic")).to_be_visible()
        page.locator("#xTopic").select_option("age")
        assert "2025" in page.locator("#year option").evaluate_all("(els)=>els.map(e=>e.value)")
        if filename=="kartor.html":
            page.locator("#year").select_option("2025")
        else:
            expect(page.locator("#year")).to_be_hidden()
            assert set(page.locator("#year option").evaluate_all("(els)=>els.map(e=>e.value)"))==set(dm["years"])
        page.locator("#sex").select_option("kvinnor")
        cat=dm["sources"]["age"]["categories"][dm["sources"]["age"]["total_index"]]
        page.locator("#xc").select_option(cat)
        if filename=="kartor.html":
            expect(page.locator("#mapRun")).to_be_enabled(timeout=120000)
            expect(page.locator("#mapTitle")).to_contain_text("kvinnor")
            expected=col("age",cat,"2025","kvinnor")
            actual=page.evaluate("()=>mapLayer.getLayers().map(l=>({code:l.feature.properties.desokod,color:l.options.fillColor}))")
            assert len(actual)==48
            lo,hi=min(expected.values()),max(expected.values())
            colors=["#eff3ff","#bdd7e7","#6baed6","#3182bd","#08519c"]
            for row in actual:
                v=expected.get(row["code"])
                color="#b7bdc5" if v is None else colors[2] if hi==lo else colors[max(0,min(4,math.floor((v-lo)/((hi-lo)/5))))]
                assert row["color"]==color
        else:
            expect(page.locator("#timeRun")).to_be_enabled(timeout=120000)
            expect(page.locator("#timeInfo")).to_contain_text("16 år")
            traces=page.evaluate("()=>document.getElementById('timePlot').data")
            actual={str(y):v for t in traces if t.get("name")=="Luleå" and t.get("mode")=="lines+markers" for y,v in zip(t["x"],t["y"])}
            assert set(actual)==set(dm["years"])
            for year,v in actual.items():
                values=col("age",cat,year,"kvinnor")
                close(v,statistics.median(values.values()) if values else None)
        page.close()
    browser.close()
print("Demographic profiles, source year intersections and standalone map/time values verified",flush=True)
