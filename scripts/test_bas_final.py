"""Release gate: maximum national mixed matrix, actual browser values and warm cache."""
import json
import time
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from test_bas_correlations import (bas_cols,mixed_cols,housing_cols,education_cols,corr,equal,
                                   wait_bas,traces,assert_triangle,income,standard,quartiles,
                                   housing,education,demo,years)
OUT=Path("browser-results")
OUT.mkdir(exist_ok=True)
common=set(years)&set(income["years"])&set(standard["years"])&set(quartiles["years"])&set(housing["years"])&set(education["years"])
for source in demo["sources"].values():common&=set(source["years"])
year=max(common)
with sync_playwright() as p:
    browser=p.chromium.launch(args=["--enable-unsafe-swiftshader"])
    page=browser.new_page(viewport={"width":1440,"height":1000})
    errors=[];requests=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.on("request",lambda r:requests.append(r.url))
    start=time.perf_counter()
    page.goto("http://127.0.0.1:8765/korrelationer.html?source=basCombined")
    expect(page.locator("#corrDataset")).to_have_value("basCombined",timeout=120000)
    assert set(page.locator("#year option").evaluate_all("(els)=>els.map(e=>e.value)"))==common
    page.locator("#year").select_option(year)
    wait_bas(page,"basCombined",year,"totalt","share","20-64","all",False,89)
    for control,n in (("corrDemoMeasure",91),("corrHousingMeasure",92),("corrEducationMeasure",93),("corrBasMeasure",96)):
        page.locator("#"+control).select_option("count")
        wait_bas(page,"basCombined",year,"totalt","count" if control=="corrBasMeasure" else "share","20-64","all",False,n)
    cold=time.perf_counter()-start
    measure=page.locator("#corrMeasure").input_value();age=page.locator("#corrAge").input_value()
    pred=lambda k:True
    cols=mixed_cols(year,"totalt",measure,age,pred,"count")|housing_cols(year,"count",pred)|education_cols(year,"count",pred)|bas_cols(year,"count","totalt","20-64",pred)
    assert len(cols)==96
    ts=traces(page,"corrPlot");assert_triangle(ts);labels=ts[0]["x"]
    assert set(labels)==set(cols)
    expected={}
    for i,x in enumerate(labels):
        for j in range(i+1):
            expected[i,j]=corr(cols[x],cols[labels[j]])
    def verify(ts,absolute):
        assert_triangle(ts)
        max_error=0
        for (i,j),(r,n) in expected.items():
            value=ts[0]["z"][i][j]
            target=abs(r) if absolute and r is not None else r
            equal(value,target);assert ts[0]["customdata"][i][j]==n
            if target is not None:max_error=max(max_error,abs(value-target))
        return max_error
    signed_error=verify(ts,False)
    before=len(requests);start=time.perf_counter()
    page.locator("#corrMode").select_option("absolute")
    wait_bas(page,"basCombined",year,"totalt","count","20-64","all",True,96)
    warm=time.perf_counter()-start
    absolute_error=verify(traces(page,"corrPlot"),True)
    annual=[u for u in requests[before:] if "/data/" in u and u.endswith((".bin",".json"))]
    assert not annual,annual
    entries=page.evaluate("()=>[...cache.keys()].filter(annualStatisticPath).length")
    assert entries<=10
    assert all(u.endswith(".bin") for u in requests if any("/data/bas-"+k+"-deso-" in u for k in ("status","industry","sector")))
    assert not any("/geo/" in u or "/data/bas-rates-" in u or "leaflet" in u for u in requests)
    assert not errors,errors
    report={"year":year,"variables":len(labels),"signed_cells":len(expected),"absolute_cells":len(expected),"undefined_cells":sum(r is None for r,n in expected.values()),"max_signed_error":signed_error,"max_absolute_error":absolute_error,"warm_annual_requests":len(annual),"annual_cache_entries":entries,"cold_plus_count_filter_seconds":round(cold,3),"warm_seconds":round(warm,3),"note":"Timings diagnostic; numerical, compression, cache, triangular masks and request assertions are release gates."}
    (OUT/"bas-national-maximum-matrix.json").write_text(json.dumps(report,indent=2))
    print("BAS NATIONAL MAXIMUM MATRIX",json.dumps(report),flush=True)
    browser.close()
