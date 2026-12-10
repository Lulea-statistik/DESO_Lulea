import json,math,statistics,time
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
ROOT=Path("site")
OUT=Path("browser-results");OUT.mkdir(exist_ok=True)
def read(path):return json.loads((ROOT/path).read_text())
income=read("data/manifest.json");standard=read("data/standard-manifest.json");quartiles=read("data/quartiles-manifest.json")
geo=read("geo/manifest.json")
def close(a,b):
    if b is None:assert a is None,(a,b)
    else:assert a is not None and math.isclose(a,b,abs_tol=1e-8,rel_tol=1e-8),(a,b)
def plot(page,id):
    page.locator("#"+id).scroll_into_view_if_needed()
    page.wait_for_function("(id)=>document.getElementById(id)?.data?.length>0",arg=id,timeout=90000)
    return page.evaluate("(id)=>document.getElementById(id).data",id)
def col(rows,i):
    return {k:v[i] for k,v in rows.items() if v[i] is not None}
def check_distribution(page,values,selected):
    hist=plot(page,"histPlot")
    for t in hist:
        local=t["name"].startswith("Luleå")
        data=[v for k,v in values.items() if k.startswith(selected)==local]
        centers=t["x"];width=t["width"]
        expected=[0]*len(centers)
        lo=centers[0]-width/2
        for v in data:
            i=min(len(centers)-1,max(0,math.floor((v-lo)/width+1e-10)))
            expected[i]+=1
        for a,b in zip(t["y"],expected):close(a,100*b/len(data))
        close(sum(t["y"]),100)
    ranking=plot(page,"rankPlot")
    descending=page.locator("#rankOrder").input_value()!="asc"
    ordered=sorted(values,key=values.get,reverse=descending)
    ranks={};prev=None
    for i,k in enumerate(ordered,1):
        if i==1 or values[k]!=prev:rank=i
        ranks[k]=rank;prev=values[k]
    seen=set()
    for t in ranking:
        for row,x,y in zip(t["customdata"],t["x"],t["y"]):
            k=row[2];assert k not in seen;seen.add(k)
            assert x==ranks[k];close(y,values[k])
    assert seen==set(values)
    return len(seen)
def check_map(page,values,scope,year,selected):
    version="2025" if int(year)>=2024 else "2018"
    counties=geo[version]["counties"] if scope=="all" else [selected[:2]]
    expected=set();size=0
    for county in counties:
        path=ROOT/f"geo/deso-{version}-{county}.json"
        size+=path.stat().st_size
        for f in json.loads(path.read_text())["features"]:
            code=f["properties"]["desokod"]
            if scope!="local" or code.startswith(selected):expected.add(code)
    page.locator('details.legacy-analysis').filter(has=page.locator("#mapRun")).evaluate("(el)=>el.open=true")
    page.locator("#mapScope").select_option(scope)
    if scope=="all":
        page.evaluate("""()=>{window.geoActive=0;window.geoPeak=0;const original=loadCounty;window.originalLoadCounty=original;loadCounty=async(...args)=>{window.geoActive++;window.geoPeak=Math.max(window.geoPeak,window.geoActive);try{return await original(...args)}finally{window.geoActive--}}}""")
    start=time.monotonic()
    page.locator('details.legacy-analysis').filter(has=page.locator("#mapRun")).evaluate("(el)=>el.open=true")
    page.locator("#mapRun").click()
    expect(page.locator("#mapInfo")).to_contain_text("DeSO "+version,timeout=180000)
    actual=page.evaluate("""()=>mapLayer.getLayers().map(l=>({code:l.feature.properties.desokod,color:l.options.fillColor,tooltip:l.getTooltip().getContent().textContent}))""")
    elapsed=time.monotonic()-start
    if scope=="all":
        peak=page.evaluate("()=>{loadCounty=window.originalLoadCounty;return window.geoPeak}")
        assert 2<=peak<=6,peak
        print("National map concurrent county workers",peak,flush=True)
    assert len(actual)==len(expected)
    assert {a["code"] for a in actual}==expected
    valid=[values[k] for k in expected if k in values]
    lo,hi=min(valid),max(valid)
    colors=["#eff3ff","#bdd7e7","#6baed6","#3182bd","#08519c"]
    for row in actual:
        k=row["code"];v=values.get(k)
        wanted="#b7bdc5" if v is None else colors[2 if lo==hi else min(4,max(0,math.floor((v-lo)/((hi-lo)/5))))]
        assert row["color"]==wanted,(k,v,row["color"],wanted)
        assert k in row["tooltip"]
        if v is None:assert "Saknat värde" in row["tooltip"]
    expect(page.locator("#mapPlot canvas")).to_have_count(1)
    return {"scope":scope,"year":year,"features":len(actual),"valid":len(valid),"source_geojson_bytes":size,"elapsed_seconds":round(elapsed,3)}
results=[]
with sync_playwright() as p:
    browser=p.chromium.launch(args=["--enable-unsafe-swiftshader"])
    for filename in ("index.html","ekonomisk-standard.html","inkomstfordelning.html"):
        context=browser.new_context(viewport={"width":1440,"height":1000})
        page=context.new_page();page.set_default_timeout(90000)
        errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
        start=time.monotonic()
        page.goto("http://127.0.0.1:8765/"+filename,wait_until="domcontentloaded")
        expect(page.locator("#status")).to_contain_text("områden med båda värdena")
        initial=round(time.monotonic()-start,3)
        year=page.locator("#year").input_value();sex=page.locator("#sex").input_value()
        selected=page.locator("#focus").input_value()
        std=read(f"data/standard-{year}.json")
        if filename=="index.html":
            rows=read(f"data/{year}-{sex}.json")
            i=income["components"].index(page.locator("#xc").input_value())*len(income["measures"])+income["measures"].index(page.locator("#xm").input_value())
        elif filename=="inkomstfordelning.html":
            rows=read(f"data/quartiles-{year}.json")
            i=quartiles["measures"].index(page.locator("#xc").input_value())
        else:
            rows=std
            i=standard["ages"].index(page.locator("#xa").input_value())*len(standard["measures"])+standard["measures"].index(page.locator("#xc").input_value())
        values=col(rows,i)
        n=check_distribution(page,values,selected)
        box=plot(page,"boxPlot")
        assert sorted(box[0]["y"])==sorted(values.values())
        assert sorted(box[1]["y"])==sorted(v for k,v in values.items() if k.startswith(selected))
        if filename=="ekonomisk-standard.html":
            age=plot(page,"agePlot")
            for t in age:
                local=t["name"]=="Luleå"
                for j,y in enumerate(t["y"]):
                    v=[v for k,v in col(std,j*len(standard["measures"])).items() if k.startswith(selected)==local]
                    close(y,statistics.mean(v) if v else None)
                    assert t["customdata"][j]==len(v)
        maps=[check_map(page,values,"local",year,selected),check_map(page,values,"county",year,selected)]
        # Nationwide rendering is measured once, since both pages use the same map code.
        if filename=="index.html":
            maps.append(check_map(page,values,"all",year,selected))
            page.locator("#mapPlot").screenshot(path=str(OUT/"national-map.png"))
        if filename=="inkomstfordelning.html":
            page.locator("#xc").select_option(quartiles["measures"][3])
            expect(page.locator("#axisLock")).to_be_enabled()
            page.wait_for_function("()=>document.getElementById('plot').layout?.xaxis?.title?.text?.includes('Kvartil 4')")
            maps.append(check_map(page,col(rows,3),"all",year,selected))
            assert maps[-1]["features"]==6160 and maps[-1]["valid"]==6158
        assert not errors,errors
        results.append({"page":filename,"initial_scatter_seconds":initial,"ranking_areas":n,"histogram":"passed","boxplot_inputs":"passed","maps":maps})
        print(results[-1],flush=True)
        context.close()
    browser.close()
(OUT/"final-quality-report.json").write_text(json.dumps(results,ensure_ascii=False,indent=2))
assert len(results)==3
