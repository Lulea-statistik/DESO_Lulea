import json,re,time
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
ROOT=Path("site")
OUT=Path("browser-results");OUT.mkdir(exist_ok=True)
BASE="http://127.0.0.1:8765/"
results=[]
with sync_playwright() as p:
    browser=p.chromium.launch(args=["--enable-unsafe-swiftshader"])
    for filename in ("index.html","ekonomisk-standard.html"):
        context=browser.new_context(viewport={"width":1440,"height":1000},accept_downloads=True)
        page=context.new_page()
        page.set_default_timeout(60000)
        errors=[];failed=[];requests=[]
        page.on("request",lambda r:requests.append(r.url))
        page.on("pageerror",lambda e: errors.append(str(e)))
        page.on("response",lambda r: failed.append(f"{r.status} {r.url}") if r.status>=400 else None)
        start=time.monotonic()
        def plot(id):
            page.locator("#"+id).scroll_into_view_if_needed()
            page.wait_for_function("(id)=>document.getElementById(id)?.data?.length>0",arg=id,timeout=90000)
        def select(id,value):
            page.locator("#"+id).select_option(value)
        def ready():
            expect(page.locator("#status")).to_contain_text("områden med båda värdena",timeout=90000)
            expect(page.locator("#export")).to_be_enabled()
        def map_ready(version,count):
            expect(page.locator("#mapInfo")).to_contain_text("DeSO "+version,timeout=90000)
            expect(page.locator("#mapInfo")).to_contain_text(f"{count} DeSO")
            expect(page.locator("#mapPlot canvas")).to_have_count(1)
            expect(page.locator("#mapLegend")).to_contain_text("Saknat värde")
        try:
            page.goto(BASE+filename,wait_until="domcontentloaded",timeout=90000)
            ready()
            expect(page.locator("#year")).to_have_value("2024")
            expect(page.locator("#focus")).to_have_value("2580")
            for id in ("plot","histPlot","rankPlot","boxPlot","corrPlot"):
                plot(id)
            if filename.startswith("ekonomisk"):
                plot("agePlot")
            assert not any("leaflet" in u or "papaparse" in u for u in requests),requests
            for chart in ("plot","rankPlot"):
                result=page.evaluate("""(id)=>{
                    const gd=document.getElementById(id);
                    const local=gd.data[1];
                    const x=local.x[0],y=local.y[0];
                    const matches=gd.data.filter(t=>t.mode==='markers').flatMap(t=>t.x.flatMap((v,i)=>v===x&&t.y[i]===y?[t.customdata[i][2]]:[]));
                    gd.emit('plotly_hover',{points:[{x,y}]});
                    const panel=document.getElementById(id+'Areas');
                    return {expected:matches.sort(),actual:[...panel.querySelectorAll('tbody tr')].map(tr=>tr.cells[2].textContent).sort(),first:panel.querySelector('tbody tr')?.cells[2].textContent,open:panel.open,hover:local.hovertext[0]};
                }""",chart)
                assert result["expected"]==result["actual"],result
                assert result["open"] and result["first"].startswith("2580"),result
                assert "(RegSO)" in result["hover"],result
                if len(result["expected"])>1:assert "DeSO på samma punkt" in result["hover"],result
                page.locator("#"+chart+"Areas summary").click()

            expect(page.locator("#valuesTable tbody tr").first).to_be_visible()
            page.locator("#regression").check()
            page.wait_for_function("()=>document.getElementById('plot').data.some(t=>t.mode==='lines')")
            select("tableScope","all")
            expect(page.locator("#valuesTable tbody tr")).to_have_count(100)
            page.locator("#valuesTable th button").nth(3).click()
            page.locator("#nextPage").click()
            expect(page.locator("#tableStatus")).to_contain_text("101")
            with page.expect_download() as download:
                page.locator("#export").click()
            assert download.value.suggested_filename.endswith(".csv")
            assert any("papaparse" in u for u in requests),requests
            assert not any("leaflet" in u for u in requests),requests
            select("rankOrder","asc")
            page.wait_for_function("()=>document.getElementById('rankPlot').layout.xaxis.title.text.includes('lägst')")
            page.locator('details.legacy-analysis').filter(has=page.locator("#mapRun")).evaluate("(el)=>el.open=true")
            page.locator("#mapRun").click()
            map_ready("2025",48)
            assert any("leaflet" in u for u in requests),requests
            page.locator("#mapPlot").screenshot(path=str(OUT/(filename+".map.png")))
            select("year","2023")
            ready()
            page.locator('details.legacy-analysis').filter(has=page.locator("#mapRun")).evaluate("(el)=>el.open=true")
            page.locator("#mapRun").click()
            map_ready("2018",46)
            page.locator("#focusSearch").fill("Boden")
            page.locator("#focusList").get_by_role("option",name="Boden (2582)",exact=True).click()
            ready()
            expect(page.locator("#regStats")).to_contain_text("Boden")
            select("comparison","local")
            ready()
            page.wait_for_function("()=>document.getElementById('plot').data[0].x.length===0")
            if filename=="index.html":
                select("ys","standard")
                ready()
                page.wait_for_function("()=>document.getElementById('plot').layout.yaxis.title.text.includes('ekonomisk standard')")
            page.locator('details.legacy-analysis').filter(has=page.locator("#timeRun")).evaluate("(el)=>el.open=true")
            page.locator("#timeRun").click()
            expect(page.locator("#timeInfo")).to_contain_text("Median och kvartilintervall",timeout=120000)
            plot("timePlot")
            page.wait_for_function("()=>document.getElementById('timePlot').layout.shapes.some(s=>s.x0===2023.5)")
            assert not errors,errors
            assert not failed,failed
            results.append({"page":filename,"status":"passed","elapsed_seconds":round(time.monotonic()-start,2)})
            print(results[-1],flush=True)
        except Exception as e:
            page.screenshot(path=str(OUT/(filename+".failure.png")),full_page=True,timeout=30000)
            results.append({"page":filename,"status":"failed","error":str(e),"page_errors":errors,"http_errors":failed,"status_text":page.locator("#status").inner_text(),"map_status":page.locator("#mapInfo").inner_text()})
            print(results[-1],flush=True)
        finally:
            context.close()
    browser.close()
(OUT/"report.json").write_text(json.dumps(results,ensure_ascii=False,indent=2))
assert len(results)==2 and all(r["status"]=="passed" for r in results),results
