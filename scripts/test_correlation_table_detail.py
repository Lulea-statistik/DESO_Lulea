"""National scatter points, sample identity, regression and lazy loading."""
import json
import statistics
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from test_correlation_table import columns, rendered, verify
from test_bas_correlations import equal

def verify_detail(page, name, key, variable, target, year):
    codes=sorted(variable.keys() & target.keys())
    x=[variable[k] for k in codes]
    y=[target[k] for k in codes]
    r=statistics.correlation(x,y)
    slope,intercept=statistics.linear_regression(x,y)
    # Locate by exact data attribute without relying on category ordering.
    row=page.locator("#corrRankTable tbody tr").filter(has=page.get_by_role("button",name="Visa spridningsdiagram: "+name+" och "+("låg ekonomisk standard" if key=="low" else "löneinkomst"),exact=True))
    row.locator("td[data-target='"+key+"'] button").click()
    dialog=page.locator("#corrDetail")
    plot=page.locator("#corrDetailPlot")
    expect(dialog).to_be_visible()
    expect(plot).to_have_attribute("data-ready","true",timeout=120000)
    expect(plot).to_have_attribute("data-variable",name)
    expect(plot).to_have_attribute("data-target",key)
    expect(plot).to_have_attribute("data-year",year)
    traces=plot.evaluate("el=>el.data.map(t=>({mode:t.mode,x:Array.from(t.x),y:Array.from(t.y),name:t.name,customdata:t.customdata}))")
    actual={}
    for trace in traces:
        if trace["mode"]!="markers":continue
        for xv,yv,cd in zip(trace["x"],trace["y"],trace["customdata"]):
            code=cd[0]
            assert code not in actual
            assert code.startswith("2580")==trace["name"].startswith("Luleå")
            actual[code]=(xv,yv)
    assert set(actual)==set(codes)
    for code,(xv,yv) in actual.items():
        equal(xv,variable[code]);equal(yv,target[code])
    line=[t for t in traces if t["mode"]=="lines"]
    assert len(line)==1
    assert line[0]["x"]==[min(x),max(x)]
    for xv,yv in zip(line[0]["x"],line[0]["y"]):equal(yv,intercept+slope*xv)
    stats=dialog.locator("[data-stat]").evaluate_all("els=>Object.fromEntries(els.map(e=>[e.dataset.stat,Number(e.dataset.value)]))")
    assert stats["Antal DeSO"]==len(codes)
    equal(stats["Pearson r"],r);equal(stats["R²"],r*r);equal(stats["Lutning"],slope)
    page.locator("#corrDetailClose").click()
    expect(dialog).not_to_be_visible()
    return len(codes)

def main():
    with sync_playwright() as p:
        browser=p.chromium.launch(args=["--enable-unsafe-swiftshader"])
        page=browser.new_page(viewport={"width":1440,"height":1000})
        errors=[];requests=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.on("request",lambda r:requests.append(r.url))
        page.goto("http://127.0.0.1:8765/korrelationstabell.html")
        expect(page.locator("#tableExport")).to_be_enabled(timeout=120000)
        assert not any("plotly" in u.lower() or "/geo/" in u for u in requests)
        year=page.locator("#year").input_value();measure=page.locator("#corrMeasure").input_value();age=page.locator("#corrAge").input_value()
        low,wage,vars=columns(year,"totalt",measure,age,"share","20-64")
        before=len(requests);count=0;points=0
        rows=rendered(page)
        for group in ("Demografi","Bostadsbestånd","Utbildningsnivå","Arbetsmarknad"):
            for i,(key,target) in enumerate((("low",low),("wage",wage))):
                row=next(r for r in rows if r["group"]==group and r["pairs"][i]["r"] is not None)
                name=row["name"]
                points+=verify_detail(page,name,key,vars[name][1],target,year);count+=1
        assert not [u for u in requests[before:] if "/data/" in u and not "/names-" in u]
        assert len([u for u in requests[before:] if "plotly" in u.lower()])==1
        # New filters produce a new pair, not stale cached points.
        early=page.locator("#year option").evaluate_all("(a)=>a.at(-1).value")
        page.locator("#year").select_option(early)
        page.locator("#sex").select_option("kvinnor")
        page.locator("#tableMeasure").select_option("count")
        expect(page.locator("#status")).to_contain_text("kvinnor",timeout=120000)
        verify(page,early,"kvinnor",measure,age,"count","20-64")
        low,wage,vars=columns(early,"kvinnor",measure,age,"count","20-64")
        row=next(r for r in rendered(page) if r["group"]=="Demografi" and r["pairs"][1]["r"] is not None)
        points+=verify_detail(page,row["name"],"wage",vars[row["name"]][1],wage,early);count+=1
        # Undefined cells are not actionable; escape closes the native dialog.
        assert page.locator('#corrRankTable td[data-r=""] button').count()==0
        page.get_by_role("button",name="Visa spridningsdiagram: "+row["name"]+" och löneinkomst",exact=True).click()
        expect(page.locator("#corrDetail")).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.locator("#corrDetail")).not_to_be_visible()
        assert not errors,errors
        assert not any("/geo/" in u for u in requests)
        browser.close()
    report={"verified_plots":count,"verified_point_pairs":points,"method":"Independent Python statistics and exact regional join; no data downloads on drill-down except names and plotting library."}
    Path("browser-results").mkdir(exist_ok=True)
    (Path("browser-results")/"correlation-table-detail.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    print("CORRELATION TABLE DETAIL",json.dumps(report),flush=True)

if __name__=="__main__":
    main()
