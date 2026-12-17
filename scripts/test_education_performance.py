"""Diagnostic cold and warm timings for all four education entry points."""
import json, statistics, time
from pathlib import Path
from playwright.sync_api import sync_playwright
OUT=Path("browser-results")
OUT.mkdir(exist_ok=True)
BASE="http://127.0.0.1:8765/"
profiles={"local":None,"constrained":{"offline":False,"latency":100,"downloadThroughput":10_000_000/8,"uploadThroughput":2_000_000/8}}
targets={"scatter":2,"profile":2,"map":2,"nationalMap":5,"time":3,"matrix6":3,"matrix67":5,"matrix71":5,"warm":1}
samples=[]
with sync_playwright() as p:
    browser=p.chromium.launch(args=["--enable-unsafe-swiftshader"])
    for profile,network in profiles.items():
        for trial in range(2):
            for filename in ("utbildningsniva.html","kartor.html","tidsutveckling.html","korrelationer.html"):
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
                    action();page.wait_for_function(ready,timeout=90000)
                    page.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
                    sec=time.perf_counter()-start;urls=requests[before:]
                    result={"profile":profile,"trial":trial+1,"page":filename,"metric":metric,"seconds":round(sec,3),"target_seconds":targets[metric],"requests":len(urls),"encoded_bytes":int(sum(transfers)-bytes_before),"annual_requests":sum("/data/" in u and u.endswith(".bin") for u in urls),"education_requests":sum("/data/education-deso-" in u or "/data/education-reference-" in u for u in urls),"geometry_requests":sum("/geo/" in u and u.endswith(".bin") for u in urls),"annual_cache_entries":page.evaluate("()=>[...cache.keys()].filter(annualStatisticPath).length"),"time_column_cache_entries":page.evaluate("()=>timeColumns.size")}
                    samples.append(result)
                    print("EDUCATION PERFORMANCE",json.dumps(result),flush=True)
                def navigate():
                    page.goto(BASE+filename+("" if filename=="utbildningsniva.html" else "?source=education"),wait_until="domcontentloaded",timeout=90000)
                def matrix(n,z=-1):
                    return f"()=>document.getElementById('corrPlot').data?.[0]?.x.length==={n}&&document.getElementById('corrPlot').data[0].zmin==={z}"
                try:
                    if filename=="utbildningsniva.html":
                        measure("scatter",navigate,"()=>document.getElementById('status').textContent.includes('områden med båda värdena')&&!document.getElementById('axisLock').disabled")
                        measure("warm",lambda:page.locator("#regression").check(),"()=>!scatterUpdating&&document.getElementById('plot').data?.some(t=>t.mode==='lines')")
                        measure("profile",lambda:page.locator("#educationProfile").scroll_into_view_if_needed(),"()=>document.getElementById('educationProfileInfo').textContent.includes('DeSO med kompletta värden')&&document.getElementById('educationCounts').data?.length===5&&document.getElementById('educationReferences').data?.length===3")
                    elif filename=="kartor.html":
                        measure("map",navigate,"()=>document.getElementById('mapTitle').textContent.includes('Eftergymnasial utbildning totalt')&&!document.getElementById('mapRun').disabled")
                        measure("nationalMap",lambda:page.locator("#mapScope").select_option("all"),"()=>document.getElementById('mapInfo').textContent.includes('Översiktsgeometri')&&!document.getElementById('mapRun').disabled")
                        measure("warm",lambda:page.locator("#xc").select_option("post_secondary_long"),"()=>document.getElementById('mapTitle').textContent.includes('3 år eller mer')&&!document.getElementById('mapRun').disabled")
                    elif filename=="tidsutveckling.html":
                        measure("time",navigate,"()=>document.getElementById('timeInfo').textContent.includes('Median och kvartilintervall')&&!document.getElementById('timeRun').disabled&&document.getElementById('educationReferencePlot').data?.length===6")
                        measure("warm",lambda:page.locator("#timeAggregation").select_option("educationWeighted"),"()=>document.getElementById('timeInfo').textContent.startsWith('Andel av summerat antal personer')&&!document.getElementById('timeRun').disabled")
                    else:
                        measure("matrix6",navigate,matrix(6))
                        measure("matrix67",lambda:page.locator("#corrDataset").select_option("educationCombined"),matrix(67))
                        def maximum():
                            page.locator("#corrDemoMeasure").select_option("count")
                            page.wait_for_function(matrix(69),timeout=90000)
                            page.locator("#corrHousingMeasure").select_option("count")
                            page.wait_for_function(matrix(70),timeout=90000)
                            page.locator("#corrEducationMeasure").select_option("count")
                        measure("matrix71",maximum,matrix(71))
                        measure("warm",lambda:page.locator("#corrMode").select_option("absolute"),matrix(71,0))
                    assert not errors,errors
                except Exception as exc:
                    samples.append({"profile":profile,"trial":trial+1,"page":filename,"error":str(exc)[:500]})
                    print("EDUCATION PERFORMANCE ERROR",profile,filename,str(exc)[:500],flush=True)
                finally:
                    ctx.close()
                    (OUT/"education-performance-samples.json").write_text(json.dumps(samples,ensure_ascii=False,indent=2))
    browser.close()
groups={}
for row in samples:
    if "seconds" in row:groups.setdefault((row["profile"],row["page"],row["metric"]),[]).append(row)
summary=[]
for (p,f,m),rows in sorted(groups.items()):
    sec=[r["seconds"] for r in rows]
    summary.append({"profile":p,"page":f,"metric":m,"n":len(rows),"median_seconds":round(statistics.median(sec),3),"max_seconds":max(sec),"target_seconds":targets[m],"median_meets_target":statistics.median(sec)<=targets[m],"median_encoded_bytes":int(statistics.median(r["encoded_bytes"] for r in rows)),"max_annual_requests":max(r["annual_requests"] for r in rows),"max_education_requests":max(r["education_requests"] for r in rows),"max_geometry_requests":max(r["geometry_requests"] for r in rows),"max_annual_cache_entries":max(r["annual_cache_entries"] for r in rows),"max_time_column_cache_entries":max(r["time_column_cache_entries"] for r in rows)})
report={"method":"Two fresh contexts per network profile; browser cache disabled. Cold direct education links, progressive profile, national overview, combined matrix (67) then 71 via three count filters, and warm changes. Times include rendering; network bytes from CDP. Timing goals are diagnostic, not release gates.","summary":summary,"errors":[r for r in samples if "error" in r]}
(OUT/"education-performance-summary.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
print("EDUCATION PERFORMANCE SUMMARY",json.dumps(report,ensure_ascii=False),flush=True)
if report["errors"]:raise SystemExit("Some diagnostic measurements failed; see report")
