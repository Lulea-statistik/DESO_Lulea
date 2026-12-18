"""Check actual BAS time traces against original annual SCB counts and published rates."""
import json, math, statistics
from pathlib import Path
from functools import lru_cache
from playwright.sync_api import sync_playwright, expect
ROOT=Path("site/data")
@lru_cache(maxsize=24)
def read(name):return json.loads((ROOT/name).read_text(encoding="utf-8"))
years=read("bas-manifest.json")["years"]
groups=read("reference-groups.json")
small={"employed":"0000089X","unemployed":"0000089W","labour_force":"0000089V","outside":"0000089Z","population":"0000089Y"}
ref={"employed":"000002NT","unemployed":"000002NM","labour_force":"000002NL","population":"000002NU"}
rates={"employed":"000002NS","unemployed":"000002NN","labour_force":"000002NK"}
labels={"employed":"Sysselsättningsgrad","unemployed":"Arbetslöshet","labour_force":"Arbetskraftsdeltagande","outside":"Andel utanför arbetskraften","population":"Befolkning totalt","Q":"Vård och omsorg","550":"Offentlig förvaltning","030":"Näringslivet"}
counts={"employed":"Sysselsatta","unemployed":"Arbetslösa","labour_force":"Arbetskraften","outside":"Utanför arbetskraften"}
metrics={"median":"Median per DeSO","mean":"Medelvärde per DeSO","sum":"Summa av publicerade DeSO-värden","basWeighted":"Andel av summerat BAS-underlag"}
def cell(pack,row,selection):
    pos=0
    for axis in pack["axis_order"]:
        vals=pack["axes"][axis];key=selection.get(axis,vals[0] if len(vals)==1 else None)
        if key not in vals:return None
        pos=pos*len(vals)+vals.index(key)
    return row[pos]
def get(pack,row,kind,role,age,sex,share,year,reference=False):
    if age in ("16-66","20-66") and int(year)<2026:return None,None,None
    base={"Kon":sex,"Alder":age}
    def at(**kw):return cell(pack,row,{**base,**kw})
    if kind=="status":
        def count(r):
            if reference and r=="outside":
                vals=[at(ContentsCode=c) for c in ("000002NR","000002NP","000002NQ","000002NO")]
                return sum(vals) if all(v is not None for v in vals) else None
            return at(ContentsCode=(ref if reference else small)[r])
        n=count(role);d=count("labour_force" if role=="unemployed" else "population")
    else:
        dim,total=("SNI2007","A-U+US") if kind=="industry" else ("ArbetsSektor","010")
        n=at(**{dim:role});d=at(**{dim:total})
    return (100*n/d if n is not None and d is not None and d>0 else None) if share else n,n,d
def close(a,b):
    if b is None:assert a is None,(a,b)
    else:assert a is not None and math.isclose(a,b,abs_tol=1e-8,rel_tol=1e-10),(a,b)
def quantile(values,p):
    x=sorted(values);i=(len(x)-1)*p;j=math.floor(i)
    return x[j]+(x[min(j+1,len(x)-1)]-x[j])*(i-j)
def verify_data(main,official,municipality,name,kind,role,age,sex,share,mode,scope):
    def included(k):
        if scope=="all":return True
        if scope=="local":return k.startswith(municipality)
        if scope=="county":return k.startswith(municipality[:2])
        return groups[scope].get(k[:4],{}).get("id")==groups[scope][municipality]["id"]
    sexcode={"totalt":"1+2","män":"1","kvinnor":"2"}[sex]
    for local in (True,False):
        selected=[t for t in main if (t["name"]==name)==local]
        if not local and scope=="local":
            assert not selected;continue
        assert len(selected)==2,(local,selected)
        assert all(max(t["x"])<=2023 or min(t["x"])>=2024 for t in selected)
        assert all(t["connectgaps"] is False for t in selected)
        actual={str(y):(v,d) for t in selected for y,v,d in zip(t["x"],t["y"],t["customdata"])}
        assert set(actual)==set(years)
        for year in years:
            pack=read(f"bas-{kind}-deso-{year}.json")
            rows=[r for k,r in pack["rows"].items() if k.startswith(municipality)==local and included(k)]
            valid=[v for r in rows if (v:=get(pack,r,kind,role,age,sexcode,share,year))[0] is not None]
            vals=[v[0] for v in valid]
            expected=(statistics.median(vals) if mode=="median" else statistics.mean(vals) if mode=="mean" else sum(vals) if mode=="sum" else 100*sum(v[1] for v in valid)/sum(v[2] for v in valid)) if vals else None
            value,data=actual[year];close(value,expected)
            assert data[0]==len(vals),(year,role,age,data,len(vals))
            if mode=="median":
                assert data[3]==len(rows)
                if vals:close(data[1],quantile(vals,.25));close(data[2],quantile(vals,.75))
            else:
                assert data[1]==len(rows)
                if mode=="basWeighted":assert data[2]==sum(v[2] for v in valid)
    assert len(official)==3
    for code in (municipality,municipality[:2],"00"):
        series=[t for t in official if t["legendgroup"]==code]
        assert len(series)==1 and series[0]["connectgaps"] is False
        actual={str(y):(v,d) for y,v,d in zip(series[0]["x"],series[0]["y"],series[0]["customdata"])}
        assert set(actual)==set(years)
        for year in years:
            pack=read(f"bas-{kind}-reference-{year}.json")
            v,n,d=get(pack,pack["rows"][code],kind,role,age,sexcode,share,year,True)
            if kind=="status" and share and role in rates:
                r=read(f"bas-rates-{year}.json")
                v=r["regions"][code][r["columns"].index([sexcode,age,rates[role]])][0] if age not in ("16-66","20-66") or int(year)>=2026 else None
            value,data=actual[year];close(value,v)
            if v is not None:assert data[:2]==[n,d],(year,code,data,n,d)
    print("BAS time verified",name,scope,kind,role,age,sex,share,mode,flush=True)
def verify(page,municipality,name,kind,role,age,sex,share,mode,scope):
    title=f"{labels[role] if share else counts.get(role,labels[role])} · {'Andel (%)' if share else 'Antal personer'} · {age.replace('-','–')} år · {sex}"
    expect(page.locator("#timeTitle")).to_have_text(f"{metrics[mode]} – {title} i {name}, {years[0]}–{years[-1]}",timeout=120000)
    expect(page.locator("#timeRun")).to_be_enabled(timeout=120000)
    expect(page.locator("#timeInfo")).to_contain_text(f"{len(years)} år · {name}")
    expect(page.locator("#basReferenceSection")).to_be_visible()
    expect(page.locator("#educationReferenceSection")).to_be_hidden()
    assert page.evaluate("()=>document.getElementById('timePlot').layout.shapes.map(s=>s.x0)")==[2023.5]
    main=page.evaluate("()=>document.getElementById('timePlot').data.filter(t=>t.mode==='lines+markers')")
    official=page.evaluate("()=>document.getElementById('basReferencePlot').data")
    verify_data(main,official,municipality,name,kind,role,age,sex,share,mode,scope)

if __name__=="__main__":
    with sync_playwright() as p:
        browser=p.chromium.launch(args=["--enable-unsafe-swiftshader"])
        page=browser.new_page(viewport={"width":1440,"height":1000})
        errors=[];requests=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.on("request",lambda r:requests.append(r.url))
        page.goto("http://127.0.0.1:8765/tidsutveckling.html")
        expect(page.locator("#timeInfo")).to_contain_text("Median och kvartilintervall",timeout=120000)
        expect(page.locator("#basReferenceSection")).to_be_hidden()
        annual=lambda:[u for u in requests if "/data/bas-" in u and u.endswith((".bin",".json")) and any(y in u for y in years)]
        assert not annual()
        page.goto("http://127.0.0.1:8765/tidsutveckling.html?source=bas")
        expect(page.locator("#xs")).to_have_value("bas-status",timeout=120000)
        expect(page.locator("#xa")).to_have_value("20-64")
        expect(page.locator("#xc")).to_have_value("employed")
        expect(page.locator("#xm")).to_have_value("Andel (%)")
        expect(page.locator("#year")).to_be_hidden()
        expect(page.locator("#sex")).to_be_enabled()
        verify(page,"2580","Luleå","status","employed","20-64","totalt",True,"median","all")
        n=len(annual())
        for mode in ("mean","basWeighted"):
            page.locator("#timeAggregation").select_option(mode)
            verify(page,"2580","Luleå","status","employed","20-64","totalt",True,mode,"all")
        for scope in ("county","fa","skr","local"):
            page.locator("#comparison").select_option(scope)
            verify(page,"2580","Luleå","status","employed","20-64","totalt",True,"basWeighted",scope)
        assert len(annual())==n
        page.locator("#xc").select_option("unemployed")
        page.locator("#xa").select_option("20-65")
        page.locator("#sex").select_option("kvinnor")
        verify(page,"2580","Luleå","status","unemployed","20-65","kvinnor",True,"basWeighted","local")
        assert "20-66" not in page.locator("#xa option").evaluate_all("(els)=>els.map(e=>e.value)")
        page.locator("#focusSearch").fill("Boden")
        page.locator("#focusList").get_by_role("option",name="Boden",exact=True).click()
        verify(page,"2582","Boden","status","unemployed","20-65","kvinnor",True,"basWeighted","local")
        page.locator("#xa").select_option("20-64")
        for role in ("labour_force","outside"):
            page.locator("#xc").select_option(role)
            verify(page,"2582","Boden","status",role,"20-64","kvinnor",True,"basWeighted","local")
        page.locator("#xc").select_option("population")
        expect(page.locator("#xm")).to_have_value("Antal personer")
        page.locator("#timeAggregation").select_option("sum")
        verify(page,"2582","Boden","status","population","20-64","kvinnor",False,"sum","local")
        page.locator("#xs").select_option("bas-industry")
        expect(page.locator("#xa")).to_be_disabled()
        page.locator("#xc").select_option("Q")
        page.locator("#xm").select_option("Andel (%)")
        page.locator("#timeAggregation").select_option("basWeighted")
        verify(page,"2582","Boden","industry","Q","15-74","kvinnor",True,"basWeighted","local")
        page.locator("#xs").select_option("bas-sector")
        page.locator("#xc").select_option("550")
        verify(page,"2582","Boden","sector","550","15-74","kvinnor",True,"basWeighted","local")
        page.locator("#xc").select_option("030")
        verify(page,"2582","Boden","sector","030","15-74","kvinnor",True,"basWeighted","local")
        expect(page.locator("#basReferenceMethod")).to_contain_text("kan skilja sig")
        assert all(u.endswith(".bin") for u in annual())
        page.locator("#xs").select_option("education")
        expect(page.locator("#basReferenceSection")).to_be_hidden()
        expect(page.locator("#timeRun")).to_be_enabled(timeout=120000)
        expect(page.locator("#educationReferenceSection")).to_be_visible()
        assert not errors,errors
        browser.close()
    print("BAS time: source values, weighted denominators, official rates, gaps, geographic break and cache verified",flush=True)
