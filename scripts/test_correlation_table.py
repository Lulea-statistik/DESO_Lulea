"""Independent national pairwise verification for every displayed table row."""
import csv
import json
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
from test_bas_correlations import (income, standard, demo, housing, education, bas,
    mixed_cols, housing_cols, education_cols, bas_cols, corr, equal)

def columns(year, sex, measure, age, mode, bas_age):
    values = mixed_cols(year, sex, measure, age, lambda k: True, mode)
    low = values["Låg ekonomisk standard"]
    wage = values["löneinkomst"]
    demographic = {k:v for k,v in values.items() if k.split(": ")[0] in (
        "Ålder och folkmängd", "Svensk/utländsk bakgrund", "Födelseregion", "Civilstånd", "Hushållstyp")}
    all_groups = [
        ("Demografi", demographic),
        ("Bostadsbestånd", housing_cols(year, mode, lambda k: True)),
        ("Utbildningsnivå", education_cols(year, mode, lambda k: True)),
        ("Arbetsmarknad", bas_cols(year, mode, sex, bas_age, lambda k: True)),
    ]
    return low,wage,{name:(group,col) for group, cols in all_groups for name,col in cols.items()}

def expected(year, sex, measure, age, mode, bas_age):
    low,wage,indicators=columns(year,sex,measure,age,mode,bas_age)
    return {name:(group,corr(low,col),corr(wage,col)) for name,(group,col) in indicators.items()}

def rendered(page):
    return page.locator("#corrRankTable tbody tr").evaluate_all("""rows=>rows.map(tr=>({
        name:tr.dataset.variable,group:tr.dataset.group,
        pairs:[...tr.querySelectorAll('td[data-target]')].map(td=>({r:td.dataset.r===''?null:Number(td.dataset.r),n:Number(td.dataset.n)}))
    }))""")

def verify(page, year, sex, measure, age, mode, bas_age):
    reference=expected(year,sex,measure,age,mode,bas_age)
    expect(page.locator("#tableExport")).to_be_enabled(timeout=120000)
    expect(page.locator("#status")).to_contain_text(year+" · DeSO")
    actual=rendered(page)
    assert len(actual)==len(reference), (len(actual),len(reference))
    assert set(r["name"] for r in actual)==set(reference)
    for row in actual:
        group,*pairs=reference[row["name"]]
        assert row["group"]==group
        for a,(r,n) in zip(row["pairs"],pairs):
            equal(a["r"],r)
            assert a["n"]==n,(row["name"],a["n"],n)
    return reference,actual

def sorted_values(rows, index, mode):
    vals=[r["pairs"][index]["r"] for r in rows]
    valid=[v for v in vals if v is not None]
    assert vals==valid+[None]*(len(vals)-len(valid))
    assert valid==sorted(valid,key=abs if mode=="abs" else lambda x:x,reverse=mode!="asc")

def main():
    years=sorted(set(income["years"]).intersection(standard["years"],housing["years"],education["years"],bas["years"],*(s["years"] for s in demo["sources"].values())))
    year=years[-1];measure="Medelvärde för samtliga, tkr";age="totalt ålder"
    with sync_playwright() as p:
        browser=p.chromium.launch()
        page=browser.new_page(viewport={"width":1440,"height":1000},accept_downloads=True)
        errors=[];requests=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.on("request",lambda r:requests.append(r.url))
        page.goto("http://127.0.0.1:8765/korrelationstabell.html")
        expect(page.locator("#year")).to_have_value(year,timeout=120000)
        assert page.locator("#year option").evaluate_all("(a)=>a.map(e=>e.value)")==years[::-1]
        expect(page.locator("#sex")).to_have_value("totalt")
        expect(page.locator("#corrMeasure")).to_have_value(measure)
        expect(page.locator("#corrAge")).to_have_value(age)
        expect(page.locator("#corrBasAge")).to_have_value("20-64")
        ref,rows=verify(page,year,"totalt",measure,age,"share","20-64")
        sorted_values(rows,0,"abs")
        before=len(requests)
        for key,index,mode in [("low-desc",0,"desc"),("low-asc",0,"asc"),("wage-abs",1,"abs"),("wage-desc",1,"desc"),("wage-asc",1,"asc")]:
            page.locator("#tableSort").select_option(key)
            sorted_values(rendered(page),index,mode)
        # Every sortable table heading toggles in both directions and synchronizes the dropdown.
        page.locator("#tableSort").select_option("low-abs")
        for key,first,second,asc_first in [
            ("group","group-asc","group-desc",True),
            ("name","name","name-desc",True),
            ("low","low-desc","low-asc",False),
            ("low-n","low-n-desc","low-n-asc",False),
            ("wage","wage-desc","wage-asc",False),
            ("wage-n","wage-n-desc","wage-n-asc",False),
        ]:
            button=page.locator("[data-sort-head='"+key+"']")
            for option,ascending in ((first,asc_first),(second,not asc_first)):
                button.click()
                expect(page.locator("#tableSort")).to_have_value(option)
                expect(page.locator("[data-sort-column='"+key+"']")).to_have_attribute("aria-sort","ascending" if ascending else "descending")
                assert page.locator("#corrRankTable th[aria-sort]").count()==1
                rows=rendered(page)
                assert {r["name"] for r in rows}==set(ref)
                if key in ("group","name"):
                    # Swedish collation, including Å/Ä/Ö.
                    values=[r[key] for r in rows]
                    assert page.evaluate("([values,asc])=>values.every((v,i)=>!i||(asc?1:-1)*values[i-1].localeCompare(v,'sv')<=0)",[values,ascending])
                elif key.endswith("-n"):
                    index=0 if key.startswith("low") else 1
                    values=[r["pairs"][index]["n"] for r in rows]
                    assert values==sorted(values,reverse=not ascending)
                else:
                    sorted_values(rows,0 if key=="low" else 1,"asc" if ascending else "desc")
        page.locator("#tableSort").select_option("low-abs")
        expect(page.locator("[data-sort-column='low']")).to_have_attribute("aria-sort","other")
        # Header sort changes only row ordering, not source values, and works within a group.
        page.locator("#tableGroup").select_option("Bostadsbestånd")
        assert {r["name"] for r in rendered(page)}=={name for name,v in ref.items() if v[0]=="Bostadsbestånd"}
        page.locator("[data-sort-head='name']").click()
        assert len(rendered(page))==sum(v[0]=="Bostadsbestånd" for v in ref.values())
        page.locator("#tableSearch").fill("ingen-match-123")
        assert not rendered(page)
        with page.expect_download() as downloaded:
            page.locator("#tableExport").click()
        with open(downloaded.value.path(),encoding="utf-8-sig",newline="") as f:
            data=list(csv.DictReader(f,delimiter=";"))
        assert len(data)==len(ref)
        for row in data:
            group,low,wage=ref[row["Variabel"]]
            assert row["Statistikområde"]==group and row["År"]==year
            for target,(r,n) in [("Låg ekonomisk standard",low),("Löneinkomst",wage)]:
                raw=row[target+" – Pearson r"]
                equal(float(raw.replace(",",".")) if raw else None,r)
                assert int(row[target+" – antal DeSO"])==n
        page.locator("#tableSearch").fill("")
        page.locator("#tableGroup").select_option("all")
        assert not [u for u in requests[before:] if "/data/" in u]
        page.locator("#tableMeasure").select_option("count")
        ref_count,_=verify(page,year,"totalt",measure,age,"count","20-64")
        assert len(ref_count)>len(ref)
        # One early year and alternate sex/age; wait for fully current result.
        early=years[0]
        page.locator("#year").select_option(early)
        page.locator("#sex").select_option("kvinnor")
        page.locator("#corrBasAge").select_option("15-74")
        page.locator("#tableMeasure").select_option("share")
        expect(page.locator("#status")).to_contain_text("kvinnor",timeout=120000)
        ref_early,_=verify(page,early,"kvinnor",measure,age,"share","15-74")
        assert not errors,errors
        assert not any("/geo/" in u or "plotly" in u.lower() or "quartiles-" in u for u in requests)
        browser.close()
    report={"latest_year":year,"earliest_year":early,"share_indicators":len(ref),"count_indicators":len(ref_count),"early_indicators":len(ref_early),"verified_pairs":2*(len(ref)+len(ref_count)+len(ref_early)),"csv_rows":len(data)}
    Path("browser-results").mkdir(exist_ok=True)
    Path("browser-results/correlation-table.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    print("NATIONAL CORRELATION TABLE",json.dumps(report),flush=True)

if __name__=="__main__":
    main()
