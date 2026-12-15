"""Diagnostic browser timing for the four housing entry points, cold and warm."""
import json
import statistics
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

OUT=Path("browser-results")
OUT.mkdir(exist_ok=True)
BASE="http://127.0.0.1:8765/"
profiles={"local":None,"constrained":{"offline":False,"latency":100,"downloadThroughput":10_000_000/8,"uploadThroughput":2_000_000/8}}
samples=[]
targets={"scatter":2,"map":2,"time":3,"matrix64":5,"warm":1}
with sync_playwright() as p:
    browser=p.chromium.launch(args=["--enable-unsafe-swiftshader"])
    for profile,network in profiles.items():
        for trial in range(2):
            for filename in ("bostadsbestand.html","kartor.html","tidsutveckling.html","korrelationer.html"):
                ctx=browser.new_context(viewport={"width":1440,"height":1000},service_workers="block")
                page=ctx.new_page()
                cdp=ctx.new_cdp_session(page)
                cdp.send("Network.enable")
                cdp.send("Network.setCacheDisabled",{"cacheDisabled":True})
                if network:cdp.send("Network.emulateNetworkConditions",network)
                requests=[];transfers=[];errors=[]
                page.on("request",lambda r:requests.append(r.url))
                page.on("pageerror",lambda e:errors.append(str(e)))
                cdp.on("Network.loadingFinished",lambda e:transfers.append(e.get("encodedDataLength",0)))
                def measure(metric,action,ready):
                    start=time.perf_counter();before=len(requests);bytes_before=sum(transfers)
                    action()
                    page.wait_for_function(ready,timeout=90000)
                    page.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
                    sec=time.perf_counter()-start
                    urls=requests[before:]
                    result={"profile":profile,"trial":trial+1,"page":filename,"metric":metric,"seconds":round(sec,3),"target_seconds":targets[metric],"requests":len(urls),"encoded_bytes":int(sum(transfers)-bytes_before),"annual_requests":sum("/data/" in u and u.endswith(".bin") for u in urls),"housing_requests":sum("/data/housing-deso-" in u for u in urls),"geometry_requests":sum("/geo/" in u and u.endswith(".bin") for u in urls),"annual_cache_entries":page.evaluate("()=>[...cache.keys()].filter(annualStatisticPath).length")}
                    samples.append(result)
                    print("HOUSING PERFORMANCE",json.dumps(result),flush=True)
                def navigate():page.goto(BASE+filename,wait_until="domcontentloaded",timeout=90000)
                try:
                    if filename=="bostadsbestand.html":
                        measure("scatter",navigate,"()=>document.getElementById('status').textContent.includes('områden med båda värdena')&&!document.getElementById('axisLock').disabled")
                        measure("warm",lambda:page.locator("#regression").check(),"()=>!scatterUpdating&&document.getElementById('plot').data?.some(t=>t.mode==='lines')")
                    elif filename=="kartor.html":
                        navigate()
                        page.wait_for_function("()=>document.getElementById('mapInfo').textContent.includes('48 DeSO')&&!document.getElementById('mapRun').disabled",timeout=90000)
                        measure("map",lambda:page.locator("#xs").select_option("housing"),"()=>document.getElementById('mapTitle').textContent.includes('Totalt antal bostäder')&&!document.getElementById('mapRun').disabled")
                        measure("warm",lambda:page.locator("#xc").select_option("hyresrätt"),"()=>document.getElementById('mapTitle').textContent.includes('hyresrätt')&&!document.getElementById('mapRun').disabled")
                    elif filename=="tidsutveckling.html":
                        navigate()
                        page.wait_for_function("()=>document.getElementById('timeInfo').textContent.includes('Median och kvartilintervall')&&!document.getElementById('timeRun').disabled",timeout=90000)
                        measure("time",lambda:page.locator("#xs").select_option("housing"),"()=>document.getElementById('timeTitle').textContent.includes('Totalt antal bostäder')&&document.getElementById('timeInfo').textContent.includes('år')&&!document.getElementById('timeRun').disabled")
                        measure("warm",lambda:page.locator("#timeAggregation").select_option("sum"),"()=>document.getElementById('timeInfo').textContent.startsWith('Summa av publicerade')&&!document.getElementById('timeRun').disabled")
                    else:
                        navigate()
                        page.wait_for_function("()=>document.getElementById('corrPlot').data?.[0]?.x.length===26",timeout=90000)
                        page.locator("#corrDataset").select_option("housingCombined")
                        page.wait_for_function("()=>document.getElementById('corrPlot').data?.[0]?.x.length===61",timeout=90000)
                        page.locator("#corrDemoMeasure").select_option("count")
                        page.wait_for_function("()=>document.getElementById('corrPlot').data?.[0]?.x.length===63",timeout=90000)
                        measure("matrix64",lambda:page.locator("#corrHousingMeasure").select_option("count"),"()=>document.getElementById('corrPlot').data?.[0]?.x.length===64")
                        measure("warm",lambda:page.locator("#corrMode").select_option("absolute"),"()=>document.getElementById('corrPlot').data?.[0]?.x.length===64&&document.getElementById('corrPlot').data[0].zmin===0")
                    assert not errors,errors
                except Exception as exc:
                    samples.append({"profile":profile,"trial":trial+1,"page":filename,"error":str(exc)[:500]})
                    print("HOUSING PERFORMANCE ERROR",profile,filename,str(exc)[:500],flush=True)
                finally:
                    ctx.close()
                    (OUT/"housing-performance-samples.json").write_text(json.dumps(samples,ensure_ascii=False,indent=2))
    browser.close()
groups={}
for row in samples:
    if "seconds" in row:groups.setdefault((row["profile"],row["page"],row["metric"]),[]).append(row["seconds"])
summary=[{"profile":p,"page":f,"metric":m,"n":len(v),"median_seconds":round(statistics.median(v),3),"max_seconds":max(v),"target_seconds":targets[m],"median_meets_target":statistics.median(v)<=targets[m]} for (p,f,m),v in sorted(groups.items())]
report={"method":"Two trials per profile; cold housing scatter, housing-source switch after initial map/time, warmed maximum matrix and warm filters. Timing goals are diagnostic, not release gates.","summary":summary,"errors":[r for r in samples if "error" in r]}
(OUT/"housing-performance-summary.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
print("HOUSING PERFORMANCE SUMMARY",json.dumps(report,ensure_ascii=False),flush=True)
