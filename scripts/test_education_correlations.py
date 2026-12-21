"""Independent education correlation checks; existing mixed-source extractors match housing tests."""
import json
import math
import statistics
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
ROOT=Path("site/data")
def read(name):return json.loads((ROOT/name).read_text())
housing=read("housing-manifest.json")
income=read("manifest.json")
standard=read("standard-manifest.json")
quartiles=read("quartiles-manifest.json")
demo=read("demographic-manifest.json")
def housing_cols(year,mode,predicate):
    cats=next(s["categories"] for s in housing["sources"].values() if year in s["years"])
    rows=read(f"housing-deso-{year}.json")
    out={}
    for cat in (["Totalt antal bostäder"] if mode=="count" else [])+cats:
        col={}
        for code,row in rows.items():
            if not predicate(code):continue
            total=sum(row) if all(v is not None for v in row) else None
            value=total if cat=="Totalt antal bostäder" else row[cats.index(cat)]
            if value is not None and (mode=="count" or total is not None and total>0):
                col[code]=value if mode=="count" else 100*value/total
        out["Bostadsbestånd: "+cat]=col
    return out
def mixed_cols(year,sex,measure,age,predicate,mode='share'):
    def col(data,i):return {k:r[i] for k,r in data.items() if predicate(k) and r[i] is not None}
    a=read(f"{year}-{sex}.json");b=read(f"standard-{year}.json");c=read(f"quartiles-{year}.json")
    out={name:col(a,i*len(income["measures"])+income["measures"].index(measure)) for i,name in enumerate(income["components"])}
    out.update({name.replace(", procent",""):col(b,standard["ages"].index(age)*3+i) for i,name in enumerate(standard["measures"][:2])})
    out.update({"Inkomstfördelning: "+name:col(c,i) for i,name in enumerate(quartiles["measures"])})
    pop=read(f"demographic-{year}-{sex}.json");house=read(f"household-{year}.json")
    for topic,label in [("age","Ålder och folkmängd"),("background","Svensk/utländsk bakgrund"),("birth_region","Födelseregion"),("civil_status","Civilstånd"),("household","Hushållstyp")]:
        source=demo["sources"][topic];ti=source["total_index"]
        for i,category in enumerate(source["categories"]):
            if i==ti and (mode=='share' or topic not in ('age','household')):continue
            values={}
            for k,row in (house if topic=="household" else pop["rows"]).items():
                if not predicate(k):continue
                if topic=="household":total,v=row[ti],row[i]
                elif topic=="age":total,v=row["age"][ti],row["age"][i]
                else:
                    total=pop["total_overrides"].get(k,{}).get(topic,row["age"][demo["sources"]["age"]["total_index"]])
                    v=total if i==ti else row[topic][i-int(i>ti)]
                if v is not None and (mode=='count' or total is not None and total>0):values[k]=v if mode=='count' else 100*v/total
            out[label+": "+category]=values
    return out
def corr(a,b):
    keys=sorted(a.keys()&b.keys());x=[a[k] for k in keys];y=[b[k] for k in keys]
    return (statistics.correlation(x,y) if len(keys)>=3 and min(x)!=max(x) and min(y)!=max(y) else None,len(keys))
def equal(v,w):
    assert v is None if w is None else v is not None and math.isclose(v,w,rel_tol=1e-9,abs_tol=1e-9),(v,w)
def traces(page,id):
    return page.evaluate("(id)=>document.getElementById(id).data",id)
def assert_triangle(traces):
    a,b=traces
    assert a["opacity"]==b["opacity"]==1 and a["showscale"] and not b["showscale"]
    assert b["colorscale"]==[[0,"#b7bdc5"],[1,"#b7bdc5"]]
    assert b["hoverinfo"]=="skip"
    assert a["x"]==a["y"]==b["x"]==b["y"]
    for i,row in enumerate(a["z"]):
        for j,v in enumerate(row):
            assert b["z"][i][j]==(1 if i==j else None)
            if j>i:assert v is None
def matrix(page,id,cols,absolute=False):
    page.wait_for_function("([id,n,z])=>document.getElementById(id).data?.[0]?.x.length===n && document.getElementById(id).data[0].zmin===z",arg=[id,len(cols),0 if absolute else -1],timeout=120000)
    ts=traces(page,id);assert_triangle(ts);labels=ts[0]["x"]
    assert set(labels)==set(cols)
    for i,x in enumerate(labels):
        for j,y in enumerate(labels):
            if j>i:continue
            a=ts[0]
            r,n=corr(cols[x],cols[y])
            assert a["customdata"][i][j]==n
            equal(a["z"][i][j],abs(r) if absolute and r is not None else r)
    return labels
local=lambda k:k.startswith("2580")
education=read("education-manifest.json")
edu_labels={"total":"Totalt antal personer","pre_secondary":"Förgymnasial utbildning","secondary":"Gymnasial utbildning","post_secondary_short":"Eftergymnasial utbildning, kortare än 3 år","post_secondary_long":"Eftergymnasial utbildning, 3 år eller mer","unknown":"Uppgift om utbildningsnivå saknas","post_secondary":"Eftergymnasial utbildning totalt"}
def education_cols(year,mode,predicate):
    roles=next(s["category_roles"] for s in education["sources"].values() if year in s["years"])
    rows=read(f"education-deso-{year}.json")
    out={}
    for role in (["total"] if mode=="count" else [])+roles+["post_secondary"]:
        col={}
        for code,row in rows.items():
            if not predicate(code):continue
            total=sum(row) if all(v is not None for v in row) else None
            if role=="total":v=total
            elif role=="post_secondary":
                a,b=(row[roles.index(r)] for r in ("post_secondary_short","post_secondary_long"))
                v=a+b if a is not None and b is not None else None
            else:v=row[roles.index(role)]
            if v is not None and (mode=="count" or total is not None and total>0):
                col[code]=v if mode=="count" else 100*v/total
        out["Utbildningsnivå: "+edu_labels[role]]=col
    return out

def wait_matrix(page,dataset,year,n):
    page.wait_for_function("""([d,y,n])=>{const el=document.getElementById('corrPlot');return el.dataset.correlationDataset===d&&el.dataset.year===y&&el.data?.[0]?.x.length===n}""",arg=[dataset,year,n],timeout=180000)

with sync_playwright() as p:
    browser=p.chromium.launch(args=["--enable-unsafe-swiftshader"])
    page=browser.new_page(viewport={"width":1440,"height":1000})
    errors=[];requests=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.on("request",lambda r:requests.append(r.url))
    page.goto("http://127.0.0.1:8765/korrelationer.html")
    expect(page.locator("#corrTitle")).to_contain_text("2024",timeout=120000)
    assert not any("/data/education-deso-" in u for u in requests)
    page.locator("#corrDataset").select_option("education")
    expect(page.locator("#sex")).to_be_disabled()
    for control in ("corrMeasure","corrAge","corrDemoMeasure","corrHousingMeasure"):
        expect(page.locator("#"+control)).to_be_disabled()
    expect(page.locator("#corrEducationMeasure")).to_be_enabled()
    assert set(page.locator("#year option").evaluate_all("(a)=>a.map(e=>e.value)"))==set(education["years"])
    latest=education["years"][-1]
    page.locator("#year").select_option(latest)
    wait_matrix(page,"education",latest,6)
    matrix(page,"corrPlot",education_cols(latest,"share",lambda k:True))
    matrix(page,"corrEducationPlot",education_cols(latest,"share",lambda k:True))
    page.locator("#corrScope").select_option("local")
    page.locator("#corrEducationMeasure").select_option("count")
    page.wait_for_function("()=>document.getElementById('corrPlot').data?.[0]?.x.length===7 && document.getElementById('corrPlot').data[0].customdata[0][0]===48",timeout=120000)
    matrix(page,"corrPlot",education_cols(latest,"count",local))
    page.locator("#corrMode").select_option("absolute")
    matrix(page,"corrEducationPlot",education_cols(latest,"count",local),True)
    page.locator("#corrMode").select_option("signed")
    page.locator("#corrEducationMeasure").select_option("share")
    page.locator("#corrDataset").select_option("educationCombined")
    expect(page.locator("#year")).to_have_value("2024")
    expect(page.locator("#sex")).to_be_enabled()
    expected_years=set(income["years"])&set(standard["years"])&set(quartiles["years"])&set(housing["years"])&set(education["years"])
    for src in demo["sources"].values():expected_years&=set(src["years"])
    assert set(page.locator("#year option").evaluate_all("(a)=>a.map(e=>e.value)"))==expected_years
    sex=page.locator("#sex").input_value();measure=page.locator("#corrMeasure").input_value();age=page.locator("#corrAge").input_value()
    cols=mixed_cols("2024",sex,measure,age,local)|housing_cols("2024","share",local)|education_cols("2024","share",local)
    assert len(cols)==67
    wait_matrix(page,"educationCombined","2024",67)
    labels=matrix(page,"corrPlot",cols)
    x="Utbildningsnivå: Eftergymnasial utbildning totalt";y=standard["measures"][0].replace(", procent","")
    original_x,original_y=x,y
    if labels.index(x)>labels.index(y):x,y=y,x
    page.evaluate("""([x,y])=>{const gd=document.getElementById('corrPlot');const i=gd.data[0].y.indexOf(y),j=gd.data[0].x.indexOf(x);gd.emit('plotly_click',{points:[{x,y,z:gd.data[0].z[i][j],curveNumber:0}]})}""",[x,y])
    expect(page.locator("#corrPairSection")).to_be_visible()
    page.wait_for_function("()=>document.getElementById('corrPairPlot').data?.length>0",timeout=120000)
    actual={d[2]:(a,b) for t in traces(page,"corrPairPlot") for d,a,b in zip(t["customdata"],t["x"],t["y"])}
    assert set(actual)==cols[x].keys()&cols[y].keys()
    for k,(a,b) in actual.items():equal(a,cols[x][k]);equal(b,cols[y][k])
    x,y=original_x,original_y
    page.locator("#corrGeoReference").select_option("county")
    page.locator("#corrGeoEnabled").check()
    page.wait_for_function("()=>document.getElementById('corrGeoDiff').data?.[0]?.x.length===67",timeout=180000)
    other_pred=lambda k:k.startswith("25") and not local(k)
    other=mixed_cols("2024",sex,measure,age,other_pred)|housing_cols("2024","share",other_pred)|education_cols("2024","share",other_pred)
    i,j=labels.index(y),labels.index(x)
    a,na=corr(cols[y],cols[x]);b,nb=corr(other[y],other[x])
    i,j=max(i,j),min(i,j)
    assert_triangle(traces(page,"corrGeoDiff"))
    t=traces(page,"corrGeoDiff")[0]
    equal(t["z"][i][j],None if a is None or b is None else a-b)
    assert t["customdata"][i][j][2:]==[na,nb]
    page.locator("#corrGeoEnabled").uncheck()
    page.locator("#corrHistoryFrom").select_option(min(expected_years))
    page.locator("#corrHistoryTo").select_option(max(expected_years))
    page.locator("#corrHistoryX").select_option(x)
    page.locator("#corrHistoryY").select_option(y)
    page.locator("#corrHistoryRun").click()
    expect(page.locator("#corrHistoryInfo")).to_contain_text("utbildningspopulationen ändrades",timeout=240000)
    expect(page.locator("#corrHistoryRun")).to_be_enabled()
    history=traces(page,"corrHistoryPlot")
    for key in ("local","other"):
        assert {str(y) for t in history if t["legendgroup"]==key for y in t["x"]}==expected_years
    for trace in history:
        predicate=local if trace["legendgroup"]=="local" else other_pred
        assert max(trace["x"])<=2022 or trace["x"]==[2023] or min(trace["x"])>=2024
        for year,r,d in zip(trace["x"],trace["y"],trace["customdata"]):
            yr=str(year);e=education_cols(yr,"share",predicate)[x]
            idx=standard["ages"].index(age)*3
            col={k:row[idx] for k,row in read(f"standard-{yr}.json").items() if predicate(k) and row[idx] is not None}
            expected,n=corr(e,col);equal(r,expected);assert d[1]==n
    assert page.evaluate("()=>document.getElementById('corrHistoryPlot').layout.shapes.map(s=>s.x0).sort()")==[2022.5,2023.5]
    endpoints=[]
    for yr in (min(expected_years),max(expected_years)):
        e=education_cols(yr,"share",local)[x]
        col={k:row[standard["ages"].index(age)*3] for k,row in read(f"standard-{yr}.json").items() if local(k) and row[standard["ages"].index(age)*3] is not None}
        endpoints.append(corr(e,col))
    ts=traces(page,"corrHistoryDiff")
    i,j=ts[0]["y"].index(y),ts[0]["x"].index(x)
    i,j=max(i,j),min(i,j)
    assert_triangle(ts)
    a=ts[0]
    equal(a["z"][i][j],None if any(r is None for r,n in endpoints) else endpoints[1][0]-endpoints[0][0])
    assert a["customdata"][i][j][2:]==[n for r,n in endpoints]
    # National maximum-size matrix: verify every signed and absolute cell independently.
    page.locator("#corrScope").select_option("comparison")
    page.locator("#comparison").select_option("all")
    page.locator("#corrDemoMeasure").select_option("count")
    page.locator("#corrHousingMeasure").select_option("count")
    page.locator("#corrEducationMeasure").select_option("count")
    page.wait_for_function("()=>document.getElementById('corrPlot').data?.[0]?.x.length===71 && document.getElementById('corrPlot').data[0].customdata[0][0]>1000",timeout=180000)
    national=mixed_cols("2024",sex,measure,age,lambda k:True,mode="count")|housing_cols("2024","count",lambda k:True)|education_cols("2024","count",lambda k:True)
    assert len(national)==71
    ts=traces(page,"corrPlot");labels=ts[0]["x"]
    assert set(labels)==set(national)
    expected={}
    for i,x in enumerate(labels):
        for j in range(i+1):
            r,n=corr(national[x],national[labels[j]])
            expected[i,j]=expected[j,i]=(r,n)
    def verify_national(ts,absolute):
        assert_triangle(ts)
        max_error=0
        for i,x in enumerate(labels):
            for j,y in enumerate(labels):
                if j>i:continue
                a=ts[0]
                r,n=expected[i,j]
                target=abs(r) if absolute and r is not None else r
                actual=a["z"][i][j];equal(actual,target)
                assert a["customdata"][i][j]==n
                if target is not None:max_error=max(max_error,abs(actual-target))
        return max_error
    signed_error=verify_national(ts,False)
    n=len(requests)
    page.locator("#corrMode").select_option("absolute")
    page.wait_for_function("()=>document.getElementById('corrPlot').data?.[0]?.zmin===0",timeout=180000)
    assert not [u for u in requests[n:] if "/data/" in u and u.endswith(".bin")]
    absolute_error=verify_national(traces(page,"corrPlot"),True)
    assert page.evaluate("()=>[...cache.keys()].filter(annualStatisticPath).length<=7")
    report={"year":"2024","variables":len(labels),"signed_cells":len(expected),"absolute_cells":len(expected),"undefined_cells":sum(r is None for r,n in expected.values()),"max_signed_error":signed_error,"max_absolute_error":absolute_error,"warm_annual_requests":0}
    out=Path("browser-results");out.mkdir(exist_ok=True)
    (out/"education-national-matrix.json").write_text(json.dumps(report,indent=2))
    print("EDUCATION NATIONAL MAXIMUM MATRIX",json.dumps(report),flush=True)
    assert all(u.endswith(".bin") for u in requests if "/data/education-deso-" in u)
    assert not any("/geo/" in u or "leaflet" in u for u in requests)
    assert not errors,errors
    page.goto("http://127.0.0.1:8765/korrelationer.html?source=education")
    expect(page.locator("#corrDataset")).to_have_value("education",timeout=120000)
    wait_matrix(page,"education",page.locator("#year").input_value(),6)
    assert not errors,errors
    browser.close()
print("Education correlations: standalone, mixed, geographic, annual history and national cache verified",flush=True)
