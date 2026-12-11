import json
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
root=Path("site/data")
m=json.loads((root/"quartiles-manifest.json").read_text())
with sync_playwright() as p:
    browser=p.chromium.launch(args=["--enable-unsafe-swiftshader"])
    page=browser.new_page(viewport={"width":1440,"height":1000})
    errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
    page.goto("http://127.0.0.1:8765/inkomstfordelning.html",wait_until="domcontentloaded")
    expect(page.locator("#status")).to_contain_text("områden med båda värdena",timeout=90000)
    for a in ("x","y"):expect(page.locator("#"+a+"s")).to_have_value("quartiles")
    expect(page.locator("#xc")).to_have_value(m["measures"][4])
    expect(page.locator("#yc")).to_have_value(m["measures"][5])
    def check(year,municipality,order):
        page.locator("#quartilePlot").scroll_into_view_if_needed()
        expect(page.locator("#quartileTitle")).to_contain_text("("+year+")",timeout=90000)
        page.wait_for_function("()=>document.getElementById('quartilePlot').data?.length===4",timeout=90000)
        rows=json.loads((root/f"quartiles-{year}.json").read_text())
        complete={k:v for k,v in rows.items() if k.startswith(municipality) and all(x is not None for x in v[:4])}
        codes=sorted(complete,key=lambda k:(-(complete[k][order] if complete[k][order] is not None else float("-inf")),k))
        page.wait_for_function("(codes)=>JSON.stringify(document.getElementById('quartilePlot').data?.[0]?.y)===JSON.stringify(codes)",arg=codes,timeout=90000)
        traces=page.evaluate("()=>document.getElementById('quartilePlot').data")
        for i,t in enumerate(traces):
            assert t["y"]==codes
            assert t["x"]==[complete[k][i] for k in codes]
        return len(codes)
    n=check("2024","2580",0);assert n==48
    page.evaluate("()=>Promise.all(Object.keys(progressiveGroups).map(activateChartGroup))")
    page.wait_for_function("()=>['distribution','extra','correlation','quartile','deep'].every(k=>chartStates.get(k)?.done)",timeout=90000)
    assert not page.evaluate("()=>activatedGroups.has('demography')"),"Absent demographic profile must not activate on quartile page"
    page.evaluate("""()=>{window.chartCalls=[];const original=Plotly.react;Plotly.react=function(id,...args){window.chartCalls.push(typeof id==='string'?id:id.id);return original.call(this,id,...args)}}""")
    page.locator("#regression").check()
    page.wait_for_function("()=>document.getElementById('plot').data?.some(t=>t.mode==='lines') && !scatterUpdating",timeout=90000)
    page.wait_for_function("()=>['distribution','extra','correlation','quartile','deep'].every(k=>chartStates.get(k)?.done)",timeout=90000)
    assert page.evaluate("()=>window.chartCalls")==["plot"]
    page.evaluate("()=>window.chartCalls=[]")
    page.locator("#xc").select_option(m["measures"][0])
    page.wait_for_function("()=>!scatterUpdating && document.getElementById('plot').layout.xaxis.title.text.includes('Kvartil 1')",timeout=90000)
    page.wait_for_function("()=>['distribution','extra','correlation','quartile','deep'].every(k=>chartStates.get(k)?.done)",timeout=90000)
    calls=page.evaluate("()=>window.chartCalls")
    assert "plot" in calls and not set(calls)&{"corrPlot","quartilePlot","nationalPlot","weightedPlot","quartileRatioPlot","incomeRatioPlot","quadrantPlot"},calls
    page.locator("#xc").select_option(m["measures"][4])
    page.wait_for_function("()=>!scatterUpdating && document.getElementById('plot').layout.xaxis.title.text.includes('Medianvärde')",timeout=90000)
    page.wait_for_function("()=>['distribution','extra','correlation','quartile','deep'].every(k=>chartStates.get(k)?.done)",timeout=90000)
    print("Filter dependencies: regression redraws scatter only; axis changes skip independent charts",flush=True)
    expect(page.locator("#axisLock")).not_to_be_checked()
    expect(page.locator("#axisLock")).to_be_enabled()
    assert page.locator(".filters fieldset").count()==4
    def ranges():
        return page.evaluate("()=>[document.getElementById('plot')._fullLayout.xaxis.range,document.getElementById('plot')._fullLayout.yaxis.range]")
    before=ranges()
    page.locator("#axisLock").check()
    page.locator("#year").select_option("2023")
    expect(page.locator("#status")).to_contain_text("2023",timeout=90000)
    expect(page.locator("#axisLock")).to_be_enabled()
    assert ranges()==before
    expect(page.locator("#axisLock")).to_be_checked()
    page.locator("#year").select_option("2024")
    expect(page.locator("#status")).to_contain_text("2024",timeout=90000)
    expect(page.locator("#axisLock")).to_be_enabled()
    assert ranges()==before
    page.locator("#axisLock").uncheck()
    page.wait_for_function("()=>document.getElementById('plot')._fullLayout.xaxis.autorange===true")
    page.locator("#axisLock").check()
    page.locator("#xc").select_option(m["measures"][0])
    expect(page.locator("#axisLock")).not_to_be_checked()
    expect(page.locator("#axisLock")).to_be_enabled()
    page.locator("#xc").select_option(m["measures"][4])
    expect(page.locator("#axisLock")).to_be_enabled()
    print("Axis lock: default off, exact ranges across years, unlock and variable reset passed",flush=True)
    page.locator("#quartileOrder").select_option("3")
    check("2024","2580",3)
    page.locator("#year").select_option("2023")
    assert check("2023","2580",3)==46
    page.locator("#focusSearch").fill("Boden")
    page.locator("#focusList").get_by_role("option",name="Boden",exact=True).click()
    check("2023","2582",3)
    page.wait_for_function("()=>document.getElementById('nationalPlot').data?.length===2",timeout=90000)
    traces=page.evaluate("()=>document.getElementById('nationalPlot').data")
    for i,t in zip((4,5),traces):
        assert t["x"]==m["years"]
        assert t["y"]==[m["national_reference"][y][i] for y in m["years"]]
    # Independent reference checks on the selected municipality and year.
    page.wait_for_function("()=>document.getElementById('quadrantPlot').data?.length===2 && !document.getElementById('deepTimeRun').disabled",timeout=90000)
    rows=json.loads((root/"quartiles-2023.json").read_text())
    local={k:v for k,v in rows.items() if k.startswith("2582")}
    eligible=[v for v in local.values() if all(x is not None for x in v[:4]) and v[6] is not None and v[6]>0]
    total=sum(v[6] for v in eligible)
    import math
    def close(a,b):
        assert math.isclose(a,b,abs_tol=1e-8,rel_tol=1e-8),(a,b)
    traces=page.evaluate("()=>document.getElementById('weightedPlot').data")
    for i,t in enumerate(traces):
        close(t["y"][0],sum(v[i]*v[6] for v in eligible)/total)
        assert t["y"][1]==m["national_reference"]["2023"][i]
    for chart,a,b in (("quartileRatioPlot",3,0),("incomeRatioPlot",5,4)):
        t=page.evaluate("(id)=>document.getElementById(id).data[0]",chart)
        expected={k:v[a]/v[b] for k,v in local.items() if v[a] is not None and v[b] is not None and v[b]>0}
        assert set(t["y"])==set(expected)
        for k,r in zip(t["y"],t["x"]):close(r,expected[k])
    quadrant=page.evaluate("()=>document.getElementById('quadrantPlot').data")
    actual={}
    for trace in quadrant:
        for meta,x,y in zip(trace["customdata"],trace["x"],trace["y"]):
            assert meta[2] not in actual
            actual[meta[2]]=(x,y)
    assert actual=={k:(v[0],v[3]) for k,v in rows.items() if v[0] is not None and v[3] is not None}
    page.locator("#deepTimeRun").click()
    expect(page.locator("#deepTimeInfo")).to_contain_text("14 år",timeout=120000)
    traces=page.evaluate("()=>document.getElementById('dissimilarityPlot').data")
    checked=set()
    for t in traces:
        for year,value in zip(t["x"],t["y"]):
            rows=json.loads((root/f"quartiles-{year}.json").read_text())
            pairs=[(v[0]*v[6],v[3]*v[6]) for k,v in rows.items() if k.startswith("2582") and all(v[i] is not None for i in (0,3,6)) and v[6]>0]
            a=sum(x for x,y in pairs);b=sum(y for x,y in pairs)
            if a and b:close(value,50*sum(abs(x/a-y/b) for x,y in pairs))
            else:assert value is None
            checked.add(str(year))
    assert checked==set(m["years"])
    weighted=page.evaluate("()=>document.getElementById('weightedTimePlot').data")
    checked_pairs=set()
    for trace in weighted:
        if not trace["name"].startswith("Kvartil "):continue
        i=int(trace["name"].split()[-1])-1
        for year,value in zip(trace["x"],trace["y"]):
            yr=json.loads((root/f"quartiles-{year}.json").read_text())
            valid=[v for k,v in yr.items() if k.startswith("2582") and all(x is not None for x in v[:4]) and v[6] is not None and v[6]>0]
            denominator=sum(v[6] for v in valid)
            if denominator:close(value,sum(v[i]*v[6] for v in valid)/denominator)
            else:assert value is None
            checked_pairs.add((str(year),i))
    assert checked_pairs=={(y,i) for y in m["years"] for i in range(4)}
    print("Final deep checks: all quadrant points and 56 weighted annual values passed",flush=True)
    assert not errors,errors
    page.screenshot(path="browser-results/quartile-page.png")
    browser.close()
print("TAB6684 dedicated page passed: raw quartile shares, sorting, year, municipality and national series",flush=True)
