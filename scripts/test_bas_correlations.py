"""Independent BAS correlations: exact DeSO cells, pairwise counts and official geography."""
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

bas=read("bas-manifest.json")
years=bas["years"]
groups=read("reference-groups.json")
status={"employed":"0000089X","unemployed":"0000089W","labour_force":"0000089V","outside":"0000089Z","population":"0000089Y"}
status_names={"employed":"Sysselsatta","unemployed":"Arbetslösa","labour_force":"Arbetskraften","outside":"Utanför arbetskraften","population":"Befolkning totalt"}
share_names={"employed":"Sysselsättningsgrad","unemployed":"Arbetslöshet","labour_force":"Arbetskraftsdeltagande","outside":"Andel utanför arbetskraften"}
sni={"A-U+US":"Totalt sysselsatta","A":"Jordbruk, skogsbruk, fiske","B+C":"Industri och utvinning","D+E":"Energi och miljö","F":"Bygg","G":"Handel","H":"Transport och magasinering","I":"Hotell och restaurang","J":"Information och kommunikation","K":"Finans och försäkring","L":"Fastighet","M+N":"Företagstjänster","O":"Offentlig förvaltning och försvar","P":"Utbildning","Q":"Vård och omsorg","R+S+T+U":"Kultur, fritid och övriga tjänster","US":"Uppgift saknas"}
sector={"010":"Totalt sysselsatta","030":"Näringslivet","550":"Offentlig förvaltning"}
themes={"status":"Arbetsmarknadsstatus","industry":"Näringsgren (SNI 2007)","sector":"Sektor"}
def bas_cols(year,mode,sex,age,predicate):
    out={}
    for kind,roles in (("status",status_names),("industry",sni),("sector",sector)):
        p=read(f"bas-{kind}-deso-{year}.json")
        # Independent Cartesian expansion of all SCB column coordinates.
        import itertools
        coords=list(itertools.product(*(p["axes"][d] for d in p["axis_order"])))
        cols=[dict(zip(p["axis_order"],c)) for c in coords]
        sx={"totalt":"1+2","män":"1","kvinnor":"2"}[sex]
        def index(role):
            selection={"Kon":sx}
            if kind=="status":selection.update(Alder=age,ContentsCode=status[role])
            elif kind=="industry":selection.update(SNI2007=role)
            else:selection.update(ArbetsSektor=role)
            return next(i for i,c in enumerate(cols) if all(c.get(k)==v for k,v in selection.items()))
        total={"status":"population","industry":"A-U+US","sector":"010"}[kind]
        for role,label in roles.items():
            if mode=="share" and role==total:continue
            if mode=="share" and kind=="status":label=share_names[role]
            ni=index(role);di=index("labour_force" if kind=="status" and role=="unemployed" else total)
            col={}
            if kind!="status" or age not in ("16-66","20-66") or int(year)>=2026:
                for code,row in p["rows"].items():
                    if not predicate(code):continue
                    n,d=row[ni],row[di]
                    if n is not None and (mode=="count" or d is not None and d>0):col[code]=n if mode=="count" else 100*n/d
            out[f"Arbetsmarknad – {themes[kind]}: {label}"]=col
    return out

def wait_bas(page,dataset,year,sex,mode,age,scope,absolute,n):
    page.wait_for_function("""(a)=>{const [d,y,s,m,age,scope,z,n]=a,el=document.getElementById('corrPlot');return el.dataset.correlationDataset===d&&el.dataset.year===y&&el.dataset.sex===s&&el.dataset.basMode===m&&el.dataset.basAge===age&&el.dataset.corrScope===scope&&el.data?.[0]?.x.length===n&&el.data[0].zmin===z}""",arg=[dataset,year,sex,mode,age,scope,0 if absolute else -1,n],timeout=180000)
def sample_cell(page,id,x,y,cols,absolute=False):
    ts=traces(page,id);i,j=ts[0]["y"].index(y),ts[0]["x"].index(x)
    i,j=max(i,j),min(i,j)
    assert_triangle(ts)
    t=ts[0];r,n=corr(cols[x],cols[y])
    equal(t["z"][i][j],abs(r) if absolute and r is not None else r);assert t["customdata"][i][j]==n
    return i,j,r,n

if __name__=="__main__":
    with sync_playwright() as p:
        browser=p.chromium.launch(args=["--enable-unsafe-swiftshader"])
        page=browser.new_page(viewport={"width":1440,"height":1000})
        errors=[];requests=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.on("request",lambda r:requests.append(r.url))
        page.goto("http://127.0.0.1:8765/korrelationer.html")
        expect(page.locator("#corrTitle")).to_contain_text("2024",timeout=120000)
        assert not any("/data/bas-" in u and u.endswith(".bin") for u in requests)
        page.goto("http://127.0.0.1:8765/korrelationer.html?source=bas")
        expect(page.locator("#corrDataset")).to_have_value("bas",timeout=120000)
        expect(page.locator("#sex")).to_be_enabled()
        expect(page.locator("#corrBasAge")).to_have_value("20-64")
        for control in ("corrMeasure","corrAge","corrDemoMeasure","corrHousingMeasure","corrEducationMeasure"):expect(page.locator("#"+control)).to_be_disabled()
        assert set(page.locator("#year option").evaluate_all("(a)=>a.map(e=>e.value)"))==set(years)
        latest=years[-1];page.locator("#year").select_option(latest)
        wait_bas(page,"bas",latest,"totalt","share","20-64","all",False,22)
        national=bas_cols(latest,"share","totalt","20-64",lambda k:True)
        matrix(page,"corrPlot",national)
        for kind,id in (("status","corrBasStatusPlot"),("industry","corrBasIndustryPlot"),("sector","corrBasSectorPlot")):matrix(page,id,{k:v for k,v in national.items() if k.startswith("Arbetsmarknad – "+themes[kind]+": ")})
        n=len(requests);page.locator("#corrMode").select_option("absolute")
        wait_bas(page,"bas",latest,"totalt","share","20-64","all",True,22)
        matrix(page,"corrPlot",national,True)
        assert not [u for u in requests[n:] if "/data/" in u and u.endswith(".bin")]
        page.locator("#corrScope").select_option("local")
        page.locator("#sex").select_option("kvinnor")
        page.locator("#corrBasMeasure").select_option("count")
        wait_bas(page,"bas",latest,"kvinnor","count","20-64","local",True,25)
        matrix(page,"corrPlot",bas_cols(latest,"count","kvinnor","20-64",local),True)
        page.locator("#corrMode").select_option("signed")
        page.locator("#corrBasMeasure").select_option("share")
        page.locator("#corrBasAge").select_option("20-65")
        page.locator("#year").select_option("2020")
        wait_bas(page,"bas","2020","kvinnor","share","20-65","local",False,22)
        early=bas_cols("2020","share","kvinnor","20-65",local)
        matrix(page,"corrPlot",early)
        x="Arbetsmarknad – Arbetsmarknadsstatus: Arbetslöshet";y="Arbetsmarknad – Näringsgren (SNI 2007): Vård och omsorg"
        assert not early[x]
        page.locator("#corrGeoReference").select_option("county")
        page.locator("#corrHistoryX").select_option(x);page.locator("#corrHistoryY").select_option(y)
        page.locator("#corrHistoryFrom").select_option(years[0]);page.locator("#corrHistoryTo").select_option(latest)
        page.locator("#corrHistoryRun").click()
        expect(page.locator("#corrHistoryInfo")).to_contain_text("samma statusålder",timeout=240000)
        expect(page.locator("#corrHistoryRun")).to_be_enabled()
        other=lambda k:k.startswith("25") and not local(k)
        history=traces(page,"corrHistoryPlot")
        for key,predicate in (("local",local),("other",other)):
            ts=[t for t in history if t["legendgroup"]==key]
            assert len(ts)==2 and all(max(t["x"])<=2023 or min(t["x"])>=2024 for t in ts)
            assert {str(y) for t in ts for y in t["x"]}==set(years)
            for t in ts:
                assert t["connectgaps"] is False
                for year,r,d in zip(t["x"],t["y"],t["customdata"]):
                    cols=bas_cols(str(year),"share","kvinnor","20-65",predicate)
                    expected,n=corr(cols[x],cols[y]);equal(r,expected);assert d[1]==n
        # Compare actual endpoint matrices, including null differences for missing ages.
        hstart=bas_cols(years[0],"share","kvinnor","20-65",local)
        hend=bas_cols(latest,"share","kvinnor","20-65",local)
        ts=traces(page,"corrHistoryDiff")
        for a,b in ((x,y),("Arbetsmarknad – Arbetsmarknadsstatus: Sysselsättningsgrad",y)):
            i,j=ts[0]["y"].index(b),ts[0]["x"].index(a)
            i,j=max(i,j),min(i,j)
            assert_triangle(ts)
            t=ts[0]
            r0,n0=corr(hstart[a],hstart[b]);r1,n1=corr(hend[a],hend[b])
            equal(t["z"][i][j],None if r0 is None or r1 is None else r1-r0)
            assert t["customdata"][i][j][2:]==[n0,n1]
        page.locator("#corrBasAge").select_option("20-64")
        page.locator("#corrDataset").select_option("basCombined")
        expected_years=set(income["years"])&set(standard["years"])&set(quartiles["years"])&set(housing["years"])&set(education["years"])&set(years)
        for src in demo["sources"].values():expected_years&=set(src["years"])
        assert set(page.locator("#year option").evaluate_all("(a)=>a.map(e=>e.value)"))==expected_years
        yr=max(expected_years);page.locator("#year").select_option(yr)
        measure=page.locator("#corrMeasure").input_value();age=page.locator("#corrAge").input_value()
        def mixed(predicate):
            return mixed_cols(yr,"kvinnor",measure,age,predicate)|housing_cols(yr,"share",predicate)|education_cols(yr,"share",predicate)|bas_cols(yr,"share","kvinnor","20-64",predicate)
        cols=mixed(local);assert len(cols)==89
        wait_bas(page,"basCombined",yr,"kvinnor","share","20-64","local",False,len(cols))
        labels=matrix(page,"corrPlot",cols)
        y="Utbildningsnivå: Eftergymnasial utbildning totalt"
        if labels.index(x)>labels.index(y):x,y=y,x
        page.evaluate("""([x,y])=>{const gd=document.getElementById('corrPlot');const i=gd.data[0].y.indexOf(y),j=gd.data[0].x.indexOf(x);gd.emit('plotly_click',{points:[{x,y,z:gd.data[0].z[i][j],curveNumber:0}]})}""",[x,y])
        expect(page.locator("#corrPairSection")).to_be_visible()
        page.wait_for_function("()=>document.getElementById('corrPairPlot').data?.length>0",timeout=120000)
        actual={d[2]:(a,b) for t in traces(page,"corrPairPlot") for d,a,b in zip(t["customdata"],t["x"],t["y"])}
        assert set(actual)==cols[x].keys()&cols[y].keys()
        for k,(a,b) in actual.items():equal(a,cols[x][k]);equal(b,cols[y][k])
        page.locator("#corrGeoEnabled").check()
        page.wait_for_function("()=>document.getElementById('corrGeoDiff').data?.[0]?.x.length===89",timeout=180000)
        othercols=mixed(other);i,j=labels.index(y),labels.index(x)
        a,na=corr(cols[y],cols[x]);b,nb=corr(othercols[y],othercols[x])
        i,j=max(i,j),min(i,j)
        assert_triangle(traces(page,"corrGeoDiff"))
        t=traces(page,"corrGeoDiff")[0]
        equal(t["z"][i][j],None if a is None or b is None else a-b)
        assert t["customdata"][i][j][2:]==[na,nb]
        assert page.evaluate("()=>[...cache.keys()].filter(annualStatisticPath).length<=10")
        assert all(u.endswith(".bin") for u in requests if any("/data/bas-"+k+"-deso-" in u for k in themes))
        assert not any("/data/bas-rates-" in u or "/geo/" in u or "leaflet" in u for u in requests)
        assert not errors,errors
        browser.close()
    print("BAS correlations: national matrices, local counts, fixed-age missingness, history, mixed matrix, scatter and geography verified",flush=True)
