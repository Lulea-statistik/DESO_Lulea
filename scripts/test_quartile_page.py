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
    page.locator("#quartileOrder").select_option("3")
    check("2024","2580",3)
    page.locator("#year").select_option("2023")
    assert check("2023","2580",3)==46
    page.locator("#focus").select_option("2582")
    check("2023","2582",3)
    page.wait_for_function("()=>document.getElementById('nationalPlot').data?.length===2",timeout=90000)
    traces=page.evaluate("()=>document.getElementById('nationalPlot').data")
    for i,t in zip((4,5),traces):
        assert t["x"]==m["years"]
        assert t["y"]==[m["national_reference"][y][i] for y in m["years"]]
    assert not errors,errors
    page.screenshot(path="browser-results/quartile-page.png")
    browser.close()
print("TAB6684 dedicated page passed: raw quartile shares, sorting, year, municipality and national series",flush=True)
