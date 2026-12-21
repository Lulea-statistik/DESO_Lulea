import json,math,statistics
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
root=Path("site/data")
def read(name):return json.loads((root/name).read_text())
income=read("manifest.json");standard=read("standard-manifest.json");quartiles=read("quartiles-manifest.json")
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
def check(page,year,sex,measure,age,prefix="",absolute=False):
    rows=read(f"{year}-{sex}.json");std=read(f"standard-{year}.json");qr=read(f"quartiles-{year}.json")
    def col(data,i):return {k:v[i] for k,v in data.items() if k.startswith(prefix) and v[i] is not None}
    cols=[col(rows,i*len(income["measures"])+income["measures"].index(measure)) for i in range(len(income["components"]))]
    cols += [col(std,standard["ages"].index(age)*3+i) for i in range(2)]
    cols += [col(qr,i) for i in range(len(quartiles["measures"]))]
    n=len(income["components"])
    for id,lo,hi in [("corrIncomePlot",0,n),("corrStandardPlot",n,n+2),("corrQuartilePlot",n+2,len(cols)),("corrPlot",0,len(cols))]:
        page.wait_for_function("(id)=>document.getElementById(id).data?.length===2 && document.getElementById(id)._fullLayout?.yaxis?.range?.length===2",arg=id,timeout=90000)
        data=page.evaluate("(id)=>({traces:document.getElementById(id).data,yrange:document.getElementById(id)._fullLayout.yaxis.range,xrange:document.getElementById(id)._fullLayout.xaxis.range})",id)
        a,b=data["traces"]
        assert data["yrange"][0]>data["yrange"][1],(id,data["yrange"])
        assert data["xrange"][0]<data["xrange"][1],(id,data["xrange"])
        assert_triangle([a,b])
        assert a["x"]==a["y"]==b["x"]==b["y"]
        assert len(a["x"])==hi-lo
        assert a["zmin"]==(0 if absolute else -1) and a["zmax"]==1
        for i,x in enumerate(cols[lo:hi]):
            for j,y in enumerate(cols[lo:hi]):
                keys=sorted(x.keys()&y.keys())
                xx=[x[k] for k in keys];yy=[y[k] for k in keys]
                expected=statistics.correlation(xx,yy) if len(keys)>=3 and min(xx)!=max(xx) and min(yy)!=max(yy) else None
                if j>i:continue
                active=a
                assert active["customdata"][i][j]==len(keys)
                v=active["z"][i][j]
                if expected is not None:
                    assert abs(float(active["text"][i][j])-expected)<=.000501
                    if absolute:expected=abs(expected)
                assert (v is None if expected is None else v is not None and math.isclose(v,expected,rel_tol=1e-9,abs_tol=1e-9)),(id,i,j,v,expected)
with sync_playwright() as p:
    browser=p.chromium.launch()
    page=browser.new_page(viewport={"width":1440,"height":1000})
    errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
    page.goto("http://127.0.0.1:8765/korrelationer.html",wait_until="domcontentloaded")
    expect(page.locator("#corrTitle")).to_contain_text("2024",timeout=90000)
    check(page,"2024",page.locator("#sex").input_value(),page.locator("#corrMeasure").input_value(),page.locator("#corrAge").input_value())
    page.locator("#corrScope").select_option("local")
    expect(page.locator("#corrInfo")).to_contain_text("Luleå",timeout=90000)
    page.wait_for_function("()=>document.getElementById('corrPlot').data?.[0]?.customdata?.[0]?.[0]<=48",timeout=90000)
    check(page,"2024",page.locator("#sex").input_value(),page.locator("#corrMeasure").input_value(),page.locator("#corrAge").input_value(),"2580")
    page.locator("#corrMode").select_option("absolute")
    page.wait_for_function("()=>document.getElementById('corrPlot').data?.[0]?.zmin===0",timeout=90000)
    check(page,"2024",page.locator("#sex").input_value(),page.locator("#corrMeasure").input_value(),page.locator("#corrAge").input_value(),"2580",absolute=True)
    # Choose the negative or positive relationship between low and high economic standard.
    page.evaluate("""()=>{const gd=document.getElementById('corrStandardPlot');const t=gd.data[0];gd.emit('plotly_click',{points:[{x:t.x[0],y:t.y[1],z:t.z[1][0],curveNumber:0}]});}""")
    expect(page.locator("#corrPairSection")).to_be_visible()
    page.wait_for_function("()=>document.getElementById('corrPairPlot').data?.length>0",timeout=90000)
    year="2024";age=page.locator("#corrAge").input_value()
    std=read(f"standard-{year}.json");idx=standard["ages"].index(age)*3
    expected={k:(v[idx],v[idx+1]) for k,v in std.items() if k.startswith("2580") and v[idx] is not None and v[idx+1] is not None}
    traces=page.evaluate("()=>document.getElementById('corrPairPlot').data")
    actual={c[2]:(x,y) for t in traces for c,x,y in zip(t["customdata"],t["x"],t["y"])}
    assert actual==expected
    expect(page.locator("#corrPairInfo")).to_contain_text("n = "+str(len(expected)))
    page.locator("#corrMode").select_option("signed")
    page.wait_for_function("()=>document.getElementById('corrPlot').data?.[0]?.zmin===-1",timeout=90000)
    check(page,year,page.locator("#sex").input_value(),page.locator("#corrMeasure").input_value(),age,"2580")
    # Geographic comparison: independently verify every cell in all three matrices.
    page.locator("#corrGeoEnabled").check()
    page.wait_for_function("()=>document.getElementById('corrGeoDiff').data?.length===2",timeout=90000)
    sex=page.locator("#sex").input_value();measure=page.locator("#corrMeasure").input_value()
    rows=read(f"{year}-{sex}.json");std=read(f"standard-{year}.json");qr=read(f"quartiles-{year}.json")
    refs=read("reference-groups.json")
    def geographic_check(reference,absolute):
        def in_reference(k):
            code=k[:4]
            if code=="2580":return False
            if reference=="all":return True
            if reference=="county":return code.startswith("25")
            return refs[reference][code]["id"]==refs[reference]["2580"]["id"]
        def cols(predicate):
            def col(data,i):return {k:v[i] for k,v in data.items() if predicate(k) and v[i] is not None}
            return [col(rows,i*len(income["measures"])+income["measures"].index(measure)) for i in range(len(income["components"]))]+[col(std,standard["ages"].index(age)*3+i) for i in range(2)]+[col(qr,i) for i in range(len(quartiles["measures"]))]
        def corr(x,y):
            keys=sorted(x.keys()&y.keys());xx=[x[k] for k in keys];yy=[y[k] for k in keys]
            return (statistics.correlation(xx,yy) if len(keys)>=3 and min(xx)!=max(xx) and min(yy)!=max(yy) else None,len(keys))
        local=cols(lambda k:k.startswith("2580"));other=cols(in_reference)
        traces=[page.evaluate("(id)=>document.getElementById(id).data",id) for id in ("corrGeoLocal","corrGeoRef","corrGeoDiff")]
        for index,(a,b) in enumerate(traces):
            assert_triangle([a,b])
            limit=(1 if absolute else 2) if index==2 else 1
            assert a["zmax"]==limit and a["zmin"]==(-limit if index==2 or not absolute else 0)
        for i in range(len(local)):
            for j in range(len(local)):
                a,na=corr(local[i],local[j]);b,nb=corr(other[i],other[j])
                aa=abs(a) if absolute and a is not None else a
                bb=abs(b) if absolute and b is not None else b
                expected=[aa,bb,None if aa is None or bb is None else aa-bb]
                for traceset,v in zip(traces,expected):
                    if j>i:continue
                    active=traceset[0]
                    assert active["customdata"][i][j][2:]==[na,nb]
                    actual=active["z"][i][j]
                    assert actual is None if v is None else actual is not None and math.isclose(actual,v,rel_tol=1e-9,abs_tol=1e-9)
    geographic_check("all",False)
    page.locator("#corrMode").select_option("absolute")
    page.wait_for_function("()=>document.getElementById('corrGeoDiff').data?.[0]?.zmin===-1",timeout=90000)
    geographic_check("all",True)
    page.locator("#corrGeoReference").select_option("county")
    page.wait_for_function("()=>document.getElementById('corrGeoDiff').data?.[0]?.customdata?.[0]?.[0]?.[3]<1000",timeout=90000)
    geographic_check("county",True)
    print("Geographic correlation comparison verified: disjoint samples, signed and absolute differences, missing values and counts",flush=True)
    # Historical analysis: independent annual coefficients and endpoint matrices.
    page.locator("#corrGeoEnabled").uncheck()
    page.locator("#corrGeoReference").select_option("all")
    page.locator("#corrMode").select_option("signed")
    expect(page.locator("#corrHistoryFrom")).to_have_value("2011")
    expect(page.locator("#corrHistoryTo")).to_have_value("2023")
    xname=standard["measures"][0].replace(", procent","")
    yname=standard["measures"][1].replace(", procent","")
    page.locator("#corrHistoryX").select_option(xname)
    page.locator("#corrHistoryY").select_option(yname)
    page.locator("#corrHistoryRun").click()
    expect(page.locator("#corrHistoryInfo")).to_contain_text("jämförbara unika variabelpar",timeout=120000)
    def independent_corr(x,y):
        keys=sorted(x.keys()&y.keys());xx=[x[k] for k in keys];yy=[y[k] for k in keys]
        return (statistics.correlation(xx,yy) if len(keys)>=3 and min(xx)!=max(xx) and min(yy)!=max(yy) else None,len(keys))
    def equal(v,w):
        assert v is None if w is None else v is not None and math.isclose(v,w,rel_tol=1e-9,abs_tol=1e-9),(v,w)
    series=page.evaluate("()=>document.getElementById('corrHistoryPlot').data")
    assert len(series)==4
    idx=standard["ages"].index(age)*3
    for key in ("local","other"):
        seen=set()
        for trace in series:
            if trace["legendgroup"]!=key:continue
            assert not (min(trace["x"])<2024<=max(trace["x"]))
            for year_i,v,details in zip(trace["x"],trace["y"],trace["customdata"]):
                pack=read(f"standard-{year_i}.json")
                subset={k:row for k,row in pack.items() if k.startswith("2580")== (key=="local")}
                x={k:row[idx] for k,row in subset.items() if row[idx] is not None}
                y={k:row[idx+1] for k,row in subset.items() if row[idx+1] is not None}
                expected,n=independent_corr(x,y)
                equal(v,expected);equal(details[0],expected);assert details[1]==n
                seen.add(str(year_i))
        assert seen==set(income["years"])
    def endpoint(year):
        rows=read(f"{year}-{sex}.json");std=read(f"standard-{year}.json");qr=read(f"quartiles-{year}.json")
        def col(data,i):return {k:v[i] for k,v in data.items() if k.startswith("2580") and v[i] is not None}
        return [col(rows,i*len(income["measures"])+income["measures"].index(measure)) for i in range(len(income["components"]))]+[col(std,idx+i) for i in range(2)]+[col(qr,i) for i in range(len(quartiles["measures"]))]
    def endpoint_check(from_year,to_year,absolute):
        a,b=endpoint(from_year),endpoint(to_year)
        plots=[page.evaluate("(id)=>document.getElementById(id).data",id) for id in ("corrHistoryStart","corrHistoryEnd","corrHistoryDiff")]
        labels=plots[0][0]["x"]
        for ts in plots:assert_triangle(ts)
        rankings={}
        for i in range(len(a)):
            for j in range(len(a)):
                v,nv=independent_corr(a[i],a[j]);w,nw=independent_corr(b[i],b[j])
                vv=abs(v) if absolute and v is not None else v
                ww=abs(w) if absolute and w is not None else w
                values=[vv,ww,None if vv is None or ww is None else ww-vv]
                for traceset,expected in zip(plots,values):
                    if j>i:continue
                    active=traceset[0]
                    assert active["customdata"][i][j][2:]==[nv,nw]
                    equal(active["z"][i][j],expected)
                if i<j and v is not None and w is not None:
                    rankings[labels[i]+" × "+labels[j]]=abs(w)-abs(v)
        for id,sign in (("corrHistoryUp",1),("corrHistoryDown",-1)):
            trace=page.evaluate("(id)=>document.getElementById(id).data[0]",id)
            expected=sorted((v for v in rankings.values() if sign*v>0),reverse=sign>0)[:10]
            assert len(trace["x"])==len(expected)
            assert len(set(trace["y"]))==len(expected)
            for name,v,w in zip(trace["y"],trace["x"],expected):
                equal(v,w);equal(v,rankings[name])
    endpoint_check("2011","2023",False)
    page.locator("#corrHistoryTo").select_option("2024")
    page.locator("#corrMode").select_option("absolute")
    page.locator("#corrHistoryRun").click()
    expect(page.locator("#corrHistoryInfo")).to_contain_text("Varning: DeSO-indelningen",timeout=120000)
    endpoint_check("2011","2024",True)
    page.locator("#corrHistoryFrom").select_option("2024")
    page.locator("#corrHistoryRun").click()
    expect(page.locator("#corrHistoryInfo")).to_contain_text("Slutåret måste vara senare")
    print("Correlation history verified: annual r/n, disjoint populations, geography break, endpoint matrices and unique top-ten changes",flush=True)
    # Correlation page always contains income variables independently of selected scatter axes.
    expect(page.locator("#sex")).to_be_enabled()
    expect(page.locator("label").filter(has=page.locator("#sex")).locator("span")).to_have_text("Kön (inkomststruktur)")
    page.locator("#corrMode").select_option("signed")
    snapshots=[]
    for gender in income["sexes"]:
        page.locator("#sex").select_option(gender)
        expect(page.locator("#corrInfo")).to_contain_text(gender+" (inkomst)",timeout=90000)
        page.wait_for_function("(g)=>document.getElementById('corrPlot').dataset.sex===g",arg=gender,timeout=90000)
        check(page,"2024",gender,page.locator("#corrMeasure").input_value(),page.locator("#corrAge").input_value(),"2580")
        snapshots.append(page.evaluate("()=>document.getElementById('corrIncomePlot').data[0].z"))
    assert any(v!=snapshots[0] for v in snapshots[1:])
    print("Correlation sex filter: exact coefficients and changed income matrices verified",flush=True)
    # Demographic and combined datasets: independent reconstruction of published columns.
    dm=read("demographic-manifest.json")
    def demo_columns(year,gender,mode,prefix='2580'):
        pop=read(f"demographic-{year}-{gender}.json");house=read(f"household-{year}.json")
        result=[]
        for topic in ("age","background","birth_region","civil_status","household"):
            src=dm["sources"][topic];ti=src["total_index"]
            for i,cat in enumerate(src["categories"]):
                if i==ti and (mode=="share" or topic not in ("age","household")):continue
                column={}
                for code,row in (house if topic=="household" else pop["rows"]).items():
                    if not code.startswith(prefix):continue
                    if topic=="household":total=row[ti];v=row[i]
                    elif topic=="age":total=row["age"][ti];v=row["age"][i]
                    else:
                        total=pop["total_overrides"].get(code,{}).get(topic,row["age"][dm["sources"]["age"]["total_index"]])
                        v=total if i==ti else row[topic][i-int(i>ti)]
                    if v is not None and (mode=="count" or total is not None and total>0):
                        column[code]=v if mode=="count" else 100*v/total
                result.append(column)
        return result
    def verify_demo_matrix(id,cols):
        page.wait_for_function("([id,n])=>document.getElementById(id).data?.[0]?.x.length===n",arg=[id,len(cols)],timeout=120000)
        traces=page.evaluate("(id)=>document.getElementById(id).data",id)
        assert_triangle(traces)
        for i,x in enumerate(cols):
            for j,y in enumerate(cols):
                expected,n=independent_corr(x,y)
                if j>i:continue
                a=traces[0]
                equal(a["z"][i][j],expected)
                assert a["customdata"][i][j]==n
    page.locator("#corrDataset").select_option("demographic")
    assert set(page.locator("#year option").evaluate_all("(els)=>els.map(e=>e.value)"))==set(dm["sources"]["household"]["years"])
    page.locator("#year").select_option("2025")
    page.locator("#sex").select_option("kvinnor")
    expect(page.locator("#corrInfo")).to_contain_text("kvinnor (hushåll: totalt)",timeout=90000)
    page.wait_for_function("()=>document.getElementById('corrPlot').dataset.sex==='kvinnor' && document.getElementById('corrPlot').data?.[0]?.x.length===31",timeout=120000)
    cols=demo_columns("2025","kvinnor","share")
    assert len(cols)==31
    verify_demo_matrix("corrPlot",cols)
    for id,lo,hi in [("corrAgePlot",0,17),("corrBackgroundPlot",17,19),("corrBirthPlot",19,22),("corrCivilPlot",22,26),("corrHouseholdPlot",26,31)]:
        verify_demo_matrix(id,cols[lo:hi])
    page.locator("#corrDemoMeasure").select_option("count")
    cols=demo_columns("2025","kvinnor","count")
    assert len(cols)==33
    verify_demo_matrix("corrPlot",cols)
    page.locator("#corrDataset").select_option("combined")
    expect(page.locator("#year")).to_have_value("2024")
    page.locator("#corrDemoMeasure").select_option("share")
    page.wait_for_function("()=>document.getElementById('corrPlot').data?.[0]?.x.length===57",timeout=120000)
    # Independent mixed coefficients including socioeconomics and all demographic variables.
    sex="kvinnor";measure=page.locator("#corrMeasure").input_value()
    rows=read(f"2024-{sex}.json");std=read("standard-2024.json");qr=read("quartiles-2024.json")
    def col(data,i):return {k:v[i] for k,v in data.items() if k.startswith("2580") and v[i] is not None}
    mixed=[col(rows,i*len(income["measures"])+income["measures"].index(measure)) for i in range(len(income["components"]))]+[col(std,idx+i) for i in range(2)]+[col(qr,i) for i in range(len(quartiles["measures"]))]+demo_columns("2024",sex,"share")
    verify_demo_matrix("corrPlot",mixed)
    page.locator("#corrGeoEnabled").check()
    page.wait_for_function("()=>document.getElementById('corrGeoDiff').data?.[0]?.x.length===57",timeout=120000)
    traces=page.evaluate("()=>document.getElementById('corrGeoLocal').data")
    for i,j in [(0,26),(26,27),(52,56)]:
        expected,n=independent_corr(mixed[i],mixed[j])
        i,j=max(i,j),min(i,j)
        active=traces[0]
        equal(active["z"][i][j],expected)
        assert active["customdata"][i][j][2]==n
    page.locator("#corrGeoEnabled").uncheck()
    page.locator("#corrHistoryFrom").select_option("2011")
    page.locator("#corrHistoryTo").select_option("2023")
    labels=page.evaluate("()=>document.getElementById('corrPlot').data[0].x")
    page.locator("#corrHistoryX").select_option(labels[26])
    page.locator("#corrHistoryY").select_option(labels[27])
    page.locator("#corrHistoryRun").click()
    expect(page.locator("#corrHistoryInfo")).to_contain_text("jämförbara unika variabelpar",timeout=180000)
    for trace in page.evaluate("()=>document.getElementById('corrHistoryPlot').data"):
        if trace["legendgroup"]!="local":continue
        for year,v,d in zip(trace["x"],trace["y"],trace["customdata"]):
            c=demo_columns(str(year),sex,"share")
            expected,n=independent_corr(c[0],c[1])
            equal(v,expected);assert d[1]==n
    # Full national matrix in the maximum 59-variable mode, every cell independently.
    page.locator("#corrScope").select_option("comparison")
    page.locator("#comparison").select_option("all")
    page.locator("#corrDemoMeasure").select_option("count")
    page.wait_for_function("()=>document.getElementById('corrPlot').data?.[0]?.x.length===59 && document.getElementById('corrPlot').data[0].customdata[0][0]>1000",timeout=120000)
    def national_col(data,i):return {k:v[i] for k,v in data.items() if v[i] is not None}
    national=[national_col(rows,i*len(income["measures"])+income["measures"].index(measure)) for i in range(len(income["components"]))]+[national_col(std,idx+i) for i in range(2)]+[national_col(qr,i) for i in range(len(quartiles["measures"]))]+demo_columns("2024",sex,"count",prefix="")
    assert len(national)==59
    verify_demo_matrix("corrPlot",national)
    print("National maximum correlation matrix verified: 3481 cells, exact r and n",flush=True)
    # Changing a display mode must not reload the same five annual packages.
    urls=[];page.on("request",lambda req:urls.append(req.url))
    page.locator("#corrMode").select_option("absolute")
    page.wait_for_function("()=>document.getElementById('corrPlot').data?.[0]?.zmin===0",timeout=120000)
    annual=[u for u in urls if "/data/" in u and u.endswith(".bin")]
    assert not annual,annual
    assert page.evaluate("()=>[...cache.keys()].filter(annualStatisticPath).length<=6")
    print("Combined matrix warm filter: zero new annual package requests, bounded six-package cache",flush=True)
    print("Demographic and combined correlation matrices, geography and annual history verified",flush=True)
    assert not errors,errors
    print("Four standalone correlation matrices: exact Pearson r, n, hidden upper triangle and neutral diagonal and local scope verified",flush=True)
    browser.close()
