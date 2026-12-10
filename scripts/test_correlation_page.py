import json,math,statistics
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
root=Path("site/data")
def read(name):return json.loads((root/name).read_text())
income=read("manifest.json");standard=read("standard-manifest.json");quartiles=read("quartiles-manifest.json")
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
        assert a["opacity"]==1 and b["opacity"]==.3 and a["showscale"] and not b["showscale"]
        assert a["x"]==a["y"]==b["x"]==b["y"]
        assert len(a["x"])==hi-lo
        assert a["colorscale"]==b["colorscale"] and a["zmin"]==b["zmin"]==(0 if absolute else -1) and a["zmax"]==b["zmax"]==1
        for i,x in enumerate(cols[lo:hi]):
            for j,y in enumerate(cols[lo:hi]):
                keys=sorted(x.keys()&y.keys())
                xx=[x[k] for k in keys];yy=[y[k] for k in keys]
                expected=statistics.correlation(xx,yy) if len(keys)>=3 and min(xx)!=max(xx) and min(yy)!=max(yy) else None
                active,hidden=(a,b) if j<=i else (b,a)
                assert hidden["z"][i][j] is None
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
    page.evaluate("""()=>{const gd=document.getElementById('corrStandardPlot');const t=gd.data[1];gd.emit('plotly_click',{points:[{x:t.x[1],y:t.y[0],z:t.z[0][1]}]});}""")
    expect(page.locator("#corrPairSection")).to_be_visible()
    page.wait_for_function("()=>document.getElementById('corrPairPlot').data?.length>0",timeout=90000)
    year="2024";age=page.locator("#corrAge").input_value()
    std=read(f"standard-{year}.json");idx=standard["ages"].index(age)*3
    expected={k:(v[idx+1],v[idx]) for k,v in std.items() if k.startswith("2580") and v[idx] is not None and v[idx+1] is not None}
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
            assert a["opacity"]==1 and b["opacity"]==.3
            limit=(1 if absolute else 2) if index==2 else 1
            assert a["zmax"]==limit and a["zmin"]==(-limit if index==2 or not absolute else 0)
        for i in range(len(local)):
            for j in range(len(local)):
                a,na=corr(local[i],local[j]);b,nb=corr(other[i],other[j])
                aa=abs(a) if absolute and a is not None else a
                bb=abs(b) if absolute and b is not None else b
                expected=[aa,bb,None if aa is None or bb is None else aa-bb]
                for traceset,v in zip(traces,expected):
                    active,masked=traceset if j<=i else traceset[::-1]
                    assert masked["z"][i][j] is None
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
    assert not errors,errors
    print("Four standalone correlation matrices: exact Pearson r, n, upper-right opacity and local scope verified",flush=True)
    browser.close()
