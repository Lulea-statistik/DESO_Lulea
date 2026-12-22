"""Release gate: entire national table, all years/sexes/modes and alternate age/measure selections."""
import csv
import json
import math
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
from test_correlation_table import verify, rendered, sorted_values
from test_bas_correlations import income, standard, demo, housing, education, bas

OUT=Path("browser-results")
OUT.mkdir(exist_ok=True)
YEARS=sorted(set(income["years"]).intersection(standard["years"],housing["years"],education["years"],bas["years"],*(s["years"] for s in demo["sources"].values())))
BASE_MEASURE="Medelvärde för samtliga, tkr"
BASE_AGE="totalt ålder"
BASE_BAS="20-64"

def select(page, id, value):
    element=page.locator("#"+id)
    if element.input_value()!=value:
        element.select_option(value)
        expect(page.locator("#tableExport")).to_be_enabled(timeout=120000)

def main():
    report=[];national=[]
    with sync_playwright() as p:
        browser=p.chromium.launch()
        page=browser.new_page(viewport={"width":1440,"height":1000})
        requests=[];errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.on("request",lambda r:requests.append(r.url))
        page.goto("http://127.0.0.1:8765/korrelationstabell.html")
        expect(page.locator("#tableExport")).to_be_enabled(timeout=120000)
        assert page.locator("#year option").evaluate_all("(a)=>a.map(e=>e.value)")==YEARS[::-1]
        assert page.locator("#sex option").evaluate_all("(a)=>a.map(e=>e.value)")==income["sexes"]
        assert page.locator("#corrMeasure option").evaluate_all("(a)=>a.map(e=>e.value)")==income["measures"]
        assert page.locator("#corrAge option").evaluate_all("(a)=>a.map(e=>e.value)")==standard["ages"]

        def check(year,sex,measure,age,mode,bas_age,kind):
            ref,rows=verify(page,year,sex,measure,age,mode,bas_age)
            assert all(len(row["pairs"])==2 for row in rows)
            # Check visible rounding, counts, and non-clickable undefined cells, not just data attributes.
            visible=page.locator("#corrRankTable tbody tr").evaluate_all("""trs=>trs.map(tr=>[tr.dataset.variable,[...tr.querySelectorAll('td[data-target]')].map(td=>({text:td.textContent.trim(),count:td.nextElementSibling.textContent.trim(),buttons:td.querySelectorAll('button').length}))])""")
            for name,pairs in visible:
                for v,(r,n) in zip(pairs,ref[name][1:]):
                    assert int(v["count"].replace(" ","").replace("\u00a0","").replace("\u202f",""))==n
                    if r is None:
                        assert v["text"]=="–" and v["buttons"]==0
                    else:
                        assert v["buttons"]==1
                        assert abs(float(v["text"].replace(",",".").replace("−","-"))-r)<=0.0005000001
            sorted_values(rows,0,"abs")
            pairs=[(a,b) for _,a,b in ref.values()]
            err=max((abs(a["r"]-target[0]) for row in rows for a,target in zip(row["pairs"],ref[row["name"]][1:]) if target[0] is not None),default=0)
            sizes=[n for pair in pairs for _,n in pair]
            undefined=sum(r is None for pair in pairs for r,n in pair)
            cache=page.evaluate("()=>[...cache.keys()].filter(annualStatisticPath).length")
            assert cache<=9
            record={"kind":kind,"year":year,"sex":sex,"measure":measure,"age":age,"mode":mode,"bas_age":bas_age,"indicators":len(ref),"pairs":2*len(ref),"undefined":undefined,"min_n":min(sizes),"max_n":max(sizes),"max_abs_error":err,"annual_cache_entries":cache}
            report.append(record)
            print("CORRELATION TABLE AUDIT",json.dumps(record,ensure_ascii=False),flush=True)
            if kind=="core" and sex=="totalt" and mode=="share":
                for name,(group,l,w) in ref.items():
                    national.append({"year":year,"group":group,"indicator":name,"low_r":l[0],"low_n":l[1],"wage_r":w[0],"wage_n":w[1]})
            return ref

        # Every common year, three sexes, and both indicator representations.
        for year in YEARS:
            select(page,"year",year)
            select(page,"corrBasAge",BASE_BAS)
            for sex in income["sexes"]:
                select(page,"sex",sex)
                for mode in ("share","count"):
                    before=len(requests)
                    select(page,"tableMeasure",mode)
                    check(year,sex,BASE_MEASURE,BASE_AGE,mode,BASE_BAS,"core")
                    assert not [u for u in requests[before:] if "/data/" in u], "Warm measure switch fetched statistics"

        # Cover each selectable income measure and every age option separately.
        year=YEARS[-1]
        select(page,"year",year);select(page,"sex","totalt");select(page,"tableMeasure","share")
        for measure in income["measures"]:
            if measure==BASE_MEASURE:continue
            select(page,"corrMeasure",measure)
            check(year,"totalt",measure,BASE_AGE,"share",BASE_BAS,"income-measure")
        select(page,"corrMeasure",BASE_MEASURE)
        for age in standard["ages"]:
            if age==BASE_AGE:continue
            select(page,"corrAge",age)
            check(year,"totalt",BASE_MEASURE,age,"share",BASE_BAS,"standard-age")
        select(page,"corrAge",BASE_AGE)
        bas_ages=page.locator("#corrBasAge option").evaluate_all("(a)=>a.map(e=>e.value)")
        for age in bas_ages:
            if age==BASE_BAS:continue
            select(page,"corrBasAge",age)
            check(year,"totalt",BASE_MEASURE,BASE_AGE,"share",age,"bas-age")

        # Synthetic corner cases only for the numeric primitive; not part of the national results.
        edge=page.evaluate("""()=>[
          pairCorrelation(new Map([['a',0],['b',1],['c',2]]),new Map([['a',0],['b',2],['c',4],['d',100]])),
          pairCorrelation(new Map([['a',1],['b',1],['c',1]]),new Map([['a',0],['b',1],['c',3]])),
          pairCorrelation(new Map([['a',1],['b',2]]),new Map([['a',3],['c',4]]))
        ]""")
        assert edge==[{"n":3,"r":1},{"n":3,"r":None},{"n":1,"r":None}],edge
        assert not errors,errors
        assert not any("/geo/" in u or "plotly" in u.lower() or "quartiles-" in u or "bas-rates-" in u or "-reference-" in u for u in requests)
        browser.close()
    with (OUT/"national-correlation-table-annual.csv").open("w",encoding="utf-8-sig",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=["year","group","indicator","low_r","low_n","wage_r","wage_n"])
        writer.writeheader();writer.writerows(national)
    summary={"years":YEARS,"configurations":len(report),"core_configurations":sum(r["kind"]=="core" for r in report),"checked_cells":sum(r["pairs"] for r in report),"undefined_cells":sum(r["undefined"] for r in report),"max_abs_error":max(r["max_abs_error"] for r in report),"annual_export_rows":len(national),"max_annual_cache_entries":max(r["annual_cache_entries"] for r in report),"method":"Independent Python calculation from verified raw SCB packages; equal-weight paired DeSO; numerical and displayed-value checks. Extra measure/age options tested one at a time, not full Cartesian product."}
    (OUT/"correlation-table-final.json").write_text(json.dumps({"summary":summary,"checks":report},ensure_ascii=False,indent=2),encoding="utf-8")
    print("CORRELATION TABLE FINAL",json.dumps(summary,ensure_ascii=False),flush=True)

if __name__=="__main__":
    main()
