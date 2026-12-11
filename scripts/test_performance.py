"""Measure user-visible readiness, not just DOMContentLoaded; diagnostic only."""
import json, time, statistics
from pathlib import Path
from playwright.sync_api import sync_playwright
BASE="http://127.0.0.1:8765/"
OUT=Path("browser-results"); OUT.mkdir(exist_ok=True)
samples=[]
profiles={"local":None,"broadband":{"offline":False,"latency":40,"downloadThroughput":50_000_000/8,"uploadThroughput":10_000_000/8},"constrained":{"offline":False,"latency":100,"downloadThroughput":10_000_000/8,"uploadThroughput":2_000_000/8}}
targets={"initial":2,"first_scatter":2,"remaining_charts":2,"map_local":2,"map_change":.5,"scatter_change":.5,"time_14":2,"map_national":5,"correlation_initial":3,"correlation_combined":5}
with sync_playwright() as p:
    browser=p.chromium.launch(args=["--enable-unsafe-swiftshader"])
    for profile,network in profiles.items():
        for trial in range(3):
            for filename in ("index.html","ekonomisk-standard.html","inkomstfordelning.html","kartor.html","tidsutveckling.html","demografi.html","korrelationer.html"):
                ctx=browser.new_context(viewport={"width":1440,"height":1000},service_workers="block")
                page=ctx.new_page()
                cdp=ctx.new_cdp_session(page)
                cdp.send("Network.enable")
                cdp.send("Network.setCacheDisabled",{"cacheDisabled":True})
                if network:cdp.send("Network.emulateNetworkConditions",network)
                requests=[];errors=[];transfers=[]
                cdp.on("Network.loadingFinished",lambda e:transfers.append(e.get("encodedDataLength",0)))
                page.on("request",lambda r:requests.append(r.url))
                page.on("pageerror",lambda e:errors.append(str(e)))
                def measure(name,action,ready):
                    start=time.perf_counter();before=len(requests);bytes_before=sum(transfers)
                    action()
                    page.wait_for_function(ready,timeout=240000)
                    page.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
                    sec=time.perf_counter()-start
                    row={"profile":profile,"trial":trial+1,"page":filename,"metric":name,"seconds":round(sec,3),"requests":len(requests)-before,"target_seconds":targets[name],"encoded_bytes":int(sum(transfers)-bytes_before),"annual_cache_entries":page.evaluate("()=>[...cache.keys()].filter(annualStatisticPath).length"),"js_heap_bytes":page.evaluate("()=>performance.memory?.usedJSHeapSize??null")}
                    samples.append(row);print(json.dumps(row),flush=True)
                def navigate():page.goto(BASE+filename,wait_until="domcontentloaded",timeout=120000)
                try:
                    if filename=="kartor.html":
                        measure("map_local",navigate,"()=>document.getElementById('mapInfo').textContent.includes('48 DeSO') && !document.getElementById('mapRun').disabled")
                        # Preload selected statistical data to distinguish warm filter interaction from cold network transfer.
                        page.evaluate("()=>load('data/quartiles-2024.json')")
                        measure("map_change",lambda:page.locator("#xs").select_option("quartiles"),"()=>document.getElementById('mapTitle').textContent.includes('Medianvärde') && !document.getElementById('mapRun').disabled")
                        if trial==0:
                            measure("map_national",lambda:page.locator("#mapScope").select_option("all"),"()=>mapLayer?.getLayers().length===6160 && !document.getElementById('mapRun').disabled")
                    elif filename=="tidsutveckling.html":
                        measure("time_14",navigate,"()=>document.getElementById('timeInfo').textContent.includes('Median och kvartilintervall') && !document.getElementById('timeRun').disabled")
                    elif filename=="korrelationer.html":
                        measure("correlation_initial",navigate,"()=>document.getElementById('corrPlot').data?.[0]?.x.length===26")
                        measure("correlation_combined",lambda:page.locator("#corrDataset").select_option("combined"),"()=>document.getElementById('corrPlot').data?.[0]?.x.length===57")
                    else:
                        measure("first_scatter",navigate,"()=>document.getElementById('status').textContent.includes('områden med båda värdena') && !document.getElementById('axisLock').disabled")
                        assert not page.evaluate("()=>activatedGroups.has('correlation')"),"Offscreen correlation activated too early"
                        measure("remaining_charts",lambda:page.evaluate("()=>Promise.all(Object.keys(progressiveGroups).filter(k=>progressiveGroups[k].some(id=>document.getElementById(id))).map(activateChartGroup))"),"()=>['distribution','extra',...(demoPage?['demography']:['correlation'])].every(k=>chartStates.get(k)?.done) && (!quartilePage||['quartile','deep'].every(k=>chartStates.get(k)?.done))")
                        measure("scatter_change",lambda:page.locator("#regression").check(),"()=>!scatterUpdating && document.getElementById('plot').data?.some(t=>t.mode==='lines')")
                    assert not errors,errors
                except Exception as exc:
                    samples.append({"profile":profile,"trial":trial+1,"page":filename,"error":str(exc)[:500]})
                    print("Performance measurement failed",profile,filename,str(exc)[:500],flush=True)
                finally:
                    ctx.close()
                    (OUT/"performance-samples.json").write_text(json.dumps(samples,ensure_ascii=False,indent=2))
    browser.close()
groups={}
for row in samples:
    if "seconds" in row:groups.setdefault((row["profile"],row["page"],row["metric"]),[]).append(row["seconds"])
summary=[]
for (profile,page,metric),values in sorted(groups.items()):
    median=statistics.median(values)
    summary.append({"profile":profile,"page":page,"metric":metric,"n":len(values),"median_seconds":round(median,3),"max_seconds":max(values),"target_seconds":targets[metric],"median_meets_target":median<targets[metric]})
(OUT/"performance-summary.json").write_text(json.dumps({"profiles":profiles,"summary":summary,"errors":[r for r in samples if "error" in r]},ensure_ascii=False,indent=2))
print("PERFORMANCE SUMMARY",json.dumps(summary),flush=True)
