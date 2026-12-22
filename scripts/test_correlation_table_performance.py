"""Diagnostic timings and transfer counts for cold and warm national table interactions."""
import json
import statistics
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

OUT=Path("browser-results")
OUT.mkdir(exist_ok=True)
PROFILES={"local":None,"constrained":{"offline":False,"latency":100,"downloadThroughput":10_000_000/8,"uploadThroughput":2_000_000/8}}
TARGETS={"cold_table":3,"sort":0.5,"warm_count":1,"cold_detail":5,"warm_detail":2,"year_change":3}
SAMPLES=[]
READY="()=>!document.getElementById('tableExport').disabled&&document.getElementById('corrRankTable').tBodies[0].rows.length>0"
DETAIL="()=>document.getElementById('corrDetailPlot').dataset.ready==='true'"

def main():
    with sync_playwright() as p:
        browser=p.chromium.launch(args=["--enable-unsafe-swiftshader"])
        for profile,network in PROFILES.items():
            for trial in range(1,3):
                context=browser.new_context(viewport={"width":1440,"height":1000},service_workers="block")
                page=context.new_page()
                session=context.new_cdp_session(page)
                session.send("Network.enable")
                session.send("Network.setCacheDisabled",{"cacheDisabled":True})
                if network:session.send("Network.emulateNetworkConditions",network)
                urls=[];transfers=[];errors=[]
                page.on("request",lambda r:urls.append(r.url))
                page.on("pageerror",lambda e:errors.append(str(e)))
                session.on("Network.loadingFinished",lambda e:transfers.append(e.get("encodedDataLength",0)))
                def measure(metric,action,ready):
                    start=time.perf_counter();before=len(urls);previous=sum(transfers)
                    action();page.wait_for_function(ready,timeout=90000)
                    page.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
                    sec=time.perf_counter()-start;new=urls[before:]
                    result={"profile":profile,"trial":trial,"metric":metric,"seconds":round(sec,3),"target_seconds":TARGETS[metric],"requests":len(new),"encoded_bytes":int(sum(transfers)-previous),"annual_requests":sum("/data/" in u and u.endswith(".bin") for u in new),"geometry_requests":sum("/geo/" in u for u in new),"plotly_requests":sum("plotly" in u.lower() for u in new),"annual_cache_entries":page.evaluate("()=>[...cache.keys()].filter(annualStatisticPath).length")}
                    SAMPLES.append(result)
                    print("CORRELATION TABLE PERFORMANCE",json.dumps(result),flush=True)
                def choose(key):
                    page.locator("#corrRankTable td[data-target='"+key+"'] button").first.click()
                try:
                    measure("cold_table",lambda:page.goto("http://127.0.0.1:8765/korrelationstabell.html",wait_until="domcontentloaded",timeout=90000),READY)
                    measure("sort",lambda:page.locator("#tableSort").select_option("wage-abs"),READY)
                    measure("warm_count",lambda:page.locator("#tableMeasure").select_option("count"),READY)
                    measure("cold_detail",lambda:choose("low"),DETAIL)
                    page.locator("#corrDetailClose").click()
                    measure("warm_detail",lambda:choose("wage"),DETAIL)
                    page.locator("#corrDetailClose").click()
                    early=page.locator("#year option").evaluate_all("(a)=>a.at(-1).value")
                    measure("year_change",lambda:page.locator("#year").select_option(early),READY)
                    assert not errors,errors
                except Exception as exc:
                    SAMPLES.append({"profile":profile,"trial":trial,"error":str(exc)[:500]})
                    print("CORRELATION TABLE PERFORMANCE ERROR",profile,trial,str(exc)[:500],flush=True)
                finally:
                    context.close()
                    (OUT/"correlation-table-performance-samples.json").write_text(json.dumps(SAMPLES,ensure_ascii=False,indent=2),encoding="utf-8")
        browser.close()
    grouped={}
    for s in SAMPLES:
        if "seconds" in s:grouped.setdefault((s["profile"],s["metric"]),[]).append(s)
    summary=[]
    for (profile,metric),rows in sorted(grouped.items()):
        sec=[r["seconds"] for r in rows]
        summary.append({"profile":profile,"metric":metric,"n":len(rows),"median_seconds":round(statistics.median(sec),3),"max_seconds":max(sec),"target_seconds":TARGETS[metric],"median_meets_target":statistics.median(sec)<=TARGETS[metric],"median_encoded_bytes":int(statistics.median(r["encoded_bytes"] for r in rows)),"max_annual_requests":max(r["annual_requests"] for r in rows),"max_geometry_requests":max(r["geometry_requests"] for r in rows),"max_plotly_requests":max(r["plotly_requests"] for r in rows),"max_annual_cache_entries":max(r["annual_cache_entries"] for r in rows)})
    report={"method":"Two fresh contexts per network profile; browser cache disabled; 100 ms / 10 Mbit/s constrained. Timings include two animation frames. Timing targets diagnostic rather than release gates.","summary":summary,"errors":[r for r in SAMPLES if "error" in r]}
    (OUT/"correlation-table-performance-summary.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print("CORRELATION TABLE PERFORMANCE SUMMARY",json.dumps(report,ensure_ascii=False),flush=True)
    if report["errors"]:raise SystemExit("Some correlation table measurements failed")

if __name__=="__main__":
    main()
