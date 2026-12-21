import json,math,statistics,time
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
ROOT=Path("site/data")
OUT=Path("browser-results");OUT.mkdir(exist_ok=True)
def read(name):return json.loads((ROOT/name).read_text())
income=read("manifest.json");standard=read("standard-manifest.json");quartiles=read("quartiles-manifest.json")
def ix(c,m):return income["components"].index(c)*len(income["measures"])+income["measures"].index(m)
def close(a,b):
    if b is None:assert a is None,(a,b)
    else:assert a is not None and math.isclose(a,b,rel_tol=1e-9,abs_tol=1e-9),(a,b)
def pair(a,b):
    keys=sorted(a.keys()&b.keys())
    x=[a[k] for k in keys];y=[b[k] for k in keys]
    return keys,x,y
def corr(a,b):
    keys,x,y=pair(a,b)
    return (len(keys),statistics.correlation(x,y) if len(keys)>=3 and min(x)!=max(x) and min(y)!=max(y) else None)
def column(rows,i,prefix=""):
    return {k:v[i] for k,v in rows.items() if k.startswith(prefix) and v[i] is not None}
def q(a,p):
    if not a:return None
    a=sorted(a);i=(len(a)-1)*p;j=math.floor(i)
    return a[j]+(a[min(j+1,len(a)-1)]-a[j])*(i-j)
def plot(page,id):
    page.locator("#"+id).scroll_into_view_if_needed()
    page.wait_for_function("(id)=>document.getElementById(id)?.data?.length>0",arg=id,timeout=90000)
    return page.evaluate("(id)=>document.getElementById(id).data",id)
def check_scatter(traces,a,b):
    keys,x,y=pair(a,b)
    actual={}
    for t in traces:
        if t.get("mode")!="markers":continue
        for row,v,w in zip(t["customdata"],t["x"],t["y"]):
            k=row[2];assert k not in actual;actual[k]=(v,w)
    assert set(actual)==set(keys)
    for k,v,w in zip(keys,x,y):close(actual[k][0],v);close(actual[k][1],w)
    return len(keys)
results=[]
with sync_playwright() as p:
    browser=p.chromium.launch(args=["--enable-unsafe-swiftshader"])
    for filename in ("index.html","ekonomisk-standard.html","inkomstfordelning.html"):
        page=browser.new_page(viewport={"width":1440,"height":1000})
        page.set_default_timeout(60000)
        page.goto("http://127.0.0.1:8765/"+filename,wait_until="domcontentloaded")
        expect(page.locator("#status")).to_contain_text("områden med båda värdena",timeout=90000)
        year=page.locator("#year").input_value();sex=page.locator("#sex").input_value()
        rows=read(f"{year}-{sex}.json");std=read(f"standard-{year}.json")
        def axis(a):
            if page.locator("#"+a+"s").input_value()=="quartiles":
                i=quartiles["measures"].index(page.locator("#"+a+"c").input_value())
                return column(read(f"quartiles-{year}.json"),i),("quartiles",i)
            if page.locator("#"+a+"s").input_value()=="standard":
                i=standard["ages"].index(page.locator("#"+a+"a").input_value())*len(standard["measures"])+standard["measures"].index(page.locator("#"+a+"c").input_value())
                return column(std,i),("standard",i)
            i=ix(page.locator("#"+a+"c").input_value(),page.locator("#"+a+"m").input_value())
            return column(rows,i),("income",i)
        a,spec=axis("x");b,_=axis("y")
        n=check_scatter(plot(page,"plot"),a,b)
        matrix=plot(page,"corrPlot")[0]
        measure=page.locator("#corrMeasure").input_value()
        age=standard["ages"].index(page.locator("#corrAge").input_value())
        cols=[column(rows,ix(c,measure)) for c in income["components"]]+[column(std,age*len(standard["measures"])+i) for i in range(2)]
        qr=read(f"quartiles-{year}.json")
        cols.extend(column(qr,i) for i in range(len(quartiles["measures"])))
        assert len(matrix["z"])==len(cols)==26
        assert matrix["x"][-7:]==["Inkomstfördelning: "+m for m in quartiles["measures"]]
        for i,x in enumerate(cols):
            for j,y in enumerate(cols):
                count,r=corr(x,y)
                assert matrix["customdata"][i][j]==count
                close(matrix["z"][i][j],r)
        page.locator("#regression").check()
        page.wait_for_function("()=>document.getElementById('plot').data.some(t=>t.mode==='lines')")
        traces=plot(page,"plot")
        keys,x,y=pair(a,b)
        slope,intercept=statistics.linear_regression(x,y)
        line=next(t for t in traces if t.get("mode")=="lines")
        for v,w in zip(line["x"],line["y"]):close(w,intercept+slope*v)
        page.locator('details.legacy-analysis').filter(has=page.locator("#timeRun")).evaluate("(el)=>el.open=true")
        page.locator("#timeRun").click()
        expect(page.locator("#timeInfo")).to_contain_text("Median och kvartilintervall",timeout=120000)
        times=plot(page,"timePlot")
        local=[t for t in times if t.get("name")=="Luleå" and t.get("mode")=="lines+markers"]
        checked=set()
        for trace in local:
            for y,med,details in zip(trace["x"],trace["y"],trace["customdata"]):
                source,i=spec
                pack=read(f"quartiles-{y}.json" if source=="quartiles" else f"standard-{y}.json" if source=="standard" else f"{y}-{sex}.json")
                values=list(column(pack,i,"2580").values())
                assert details[0]==len(values)
                close(med,q(values,.5));close(details[1],q(values,.25));close(details[2],q(values,.75))
                checked.add(str(y))
        assert checked==set(income["years"])
        results.append({"page":filename,"scatter_pairs":n,"correlation_cells":len(cols)**2,"time_years":len(checked),"regression":"passed"})
        print(results[-1],flush=True)
        # Verify the new source against its published package, including mixed axes.
        quart=read("quartiles-manifest.json")
        qr=read(f"quartiles-{year}.json")
        page.locator("#ys").select_option("quartiles")
        page.locator("#yc").select_option(quart["measures"][3])
        page.wait_for_function("()=>document.getElementById('plot').layout?.yaxis?.title?.text?.includes('Kvartil 4')",timeout=90000)
        expect(page.locator("#ya")).to_be_disabled()
        expect(page.locator("#ym")).to_be_disabled()
        count=check_scatter(plot(page,"plot"),a,column(qr,3))
        assert count==len(a.keys()&column(qr,3).keys())
        page.locator('details.legacy-analysis').filter(has=page.locator("#mapRun")).evaluate("(el)=>el.open=true")
        page.locator("#mapAxis").select_option("y")
        page.locator('details.legacy-analysis').filter(has=page.locator("#mapRun")).evaluate("(el)=>el.open=true")
        page.locator("#mapRun").click()
        expect(page.locator("#mapInfo")).to_contain_text("DeSO 2025",timeout=90000)
        assert page.evaluate("()=>mapLayer.getLayers().length")==48
        page.locator('details.legacy-analysis').filter(has=page.locator("#timeRun")).evaluate("(el)=>el.open=true")
        page.locator("#timeAxis").select_option("y")
        page.locator('details.legacy-analysis').filter(has=page.locator("#timeRun")).evaluate("(el)=>el.open=true")
        page.locator("#timeRun").click()
        expect(page.locator("#timeInfo")).to_contain_text("Median och kvartilintervall",timeout=120000)
        for t in plot(page,"timePlot"):
            if t.get("name")!="Luleå" or t.get("mode")!="lines+markers":continue
            for y,med,d in zip(t["x"],t["y"],t["customdata"]):
                v=list(column(read(f"quartiles-{y}.json"),3,"2580").values())
                close(med,q(v,.5));assert d[0]==len(v)
        results[-1]["quartile_mixed_pairs"]=count
        print("TAB6684 mixed-axis check",filename,count,flush=True)
        refs=read("reference-groups.json")
        for scope in ("fa","skr"):
            members={k for k,v in refs[scope].items() if v["id"]==refs[scope]["2580"]["id"]}
            if scope=="fa":assert members=={"2514","2560","2580","2581","2582"}
            else:assert len(members)==23
            page.locator("#comparison").select_option(scope)
            expected_a={k:v for k,v in a.items() if k[:4] in members}
            expected_b={k:v for k,v in column(qr,3).items() if k[:4] in members}
            expected_count=len(expected_a.keys()&expected_b.keys())
            expect(page.locator("#axisLock")).to_be_enabled()
            expect(page.locator("#referenceInfo")).to_contain_text(str(len(members))+" kommuner")
            assert check_scatter(plot(page,"plot"),expected_a,expected_b)==expected_count
            page.wait_for_function("(label)=>document.getElementById('corrInfo').textContent.includes(label)",arg="FA25:" if scope=="fa" else "SKR 2023:",timeout=90000)
            matrix=plot(page,"corrPlot")[0]
            filtered=[{k:v for k,v in col.items() if k[:4] in members} for col in cols]
            for i,x in enumerate(filtered):
                for j,y in enumerate(filtered):
                    count,r=corr(x,y)
                    assert matrix["customdata"][i][j]==count
                    close(matrix["z"][i][j],r)
            print("Reference group passed",filename,scope,len(members),expected_count,flush=True)
        page.locator("#comparison").select_option("all")
        expect(page.locator("#axisLock")).to_be_enabled()
        page.locator("#yc").select_option("Antal personer totalt")
        expect(page.locator("#axisLock")).to_be_enabled()
        expect(page.locator("#ym")).to_be_disabled()
        assert page.locator("#yc").evaluate("(el)=>getComputedStyle(el).backgroundColor")=="rgb(229, 243, 229)"
        def ranges():
            return page.evaluate("()=>[document.getElementById('plot')._fullLayout.xaxis.range,document.getElementById('plot')._fullLayout.yaxis.range]")
        before=ranges()
        page.locator("#axisLock").check()
        for gender in (income["sexes"] if filename=="index.html" else ["totalt"]):
            if filename=="index.html":page.locator("#sex").select_option(gender)
            else:expect(page.locator("#sex")).to_be_disabled()
            expect(page.locator("#axisLock")).to_be_enabled()
            expect(page.locator("#axisLock")).to_be_checked()
            assert ranges()==before
        if filename=="index.html":
            page.locator("#ys").select_option("income")
            expect(page.locator("#yc")).to_have_value("Antal personer totalt")
            expect(page.locator("#ym")).to_be_disabled()
            expect(page.locator("#ym")).to_have_value("Enligt variabel")
            expect(page.locator("#axisLock")).to_be_enabled()
            expect(page.locator("#axisLock")).not_to_be_checked()
            selected_sex=page.locator("#sex").input_value()
            pack=read(f"{year}-{selected_sex}.json")
            x=column(pack,ix(page.locator("#xc").input_value(),page.locator("#xm").input_value()))
            y=column(pack,ix("nettoinkomst","Antal personer totalt"))
            check_scatter(plot(page,"plot"),x,y)
        page.locator("#xc").select_option("Antal personer totalt")
        expect(page.locator("#axisLock")).to_be_enabled()
        expect(page.locator("#xm")).to_be_disabled()
        expect(page.locator("#xm")).to_have_value("Enligt variabel")
        assert page.locator("#xc").evaluate("(el)=>getComputedStyle(el).backgroundColor")=="rgb(229, 243, 229)"
        source=page.locator("#xs").input_value()
        selected_sex=page.locator("#sex").input_value()
        if source=="income":
            expected_x=column(read(f"{year}-{selected_sex}.json"),ix("nettoinkomst","Antal personer totalt"))
        elif source=="standard":
            expected_x=column(std,standard["ages"].index(page.locator("#xa").input_value())*len(standard["measures"])+standard["measures"].index("Antal personer totalt"))
        else:
            expected_x=column(qr,quartiles["measures"].index("Antal personer totalt"))
        source_y=page.locator("#ys").input_value()
        if source_y=="income":
            expected_y=column(read(f"{year}-{selected_sex}.json"),ix("nettoinkomst","Antal personer totalt"))
        elif source_y=="standard":
            expected_y=column(std,standard["ages"].index(page.locator("#ya").input_value())*len(standard["measures"])+standard["measures"].index("Antal personer totalt"))
        else:
            expected_y=column(qr,quartiles["measures"].index("Antal personer totalt"))
        check_scatter(plot(page,"plot"),expected_x,expected_y)
        expect(page.locator("#focusSearch")).to_have_value("Luleå")
        page.locator("#focusSearch").fill("2582")
        expect(page.locator("#focusList").get_by_role("option",name="Boden",exact=True)).to_be_visible()
        page.locator("#focusList").get_by_role("option",name="Boden",exact=True).click()
        expect(page.locator("#focus")).to_have_value("2582")
        expect(page.locator("#focusSearch")).to_have_value("Boden")
        print("Person count verified on both axes; municipality labels hide codes while code search works",filename,flush=True)
        # Sex filter respects the actual source on each axis.
        def sex_state(label,enabled):
            expect(page.locator("label").filter(has=page.locator("#sex")).locator("span")).to_have_text(label)
            if enabled:
                expect(page.locator("#sex")).to_be_enabled()
                assert set(page.locator("#sex option").evaluate_all("(els)=>els.map(e=>e.value)"))==set(income["sexes"])
            else:
                expect(page.locator("#sex")).to_be_disabled()
                assert page.locator("#sex option").all_text_contents()==["Totalt"]
                expect(page.locator("#sex")).to_have_value("totalt")
        page.locator("#focusSearch").fill("Luleå")
        page.locator("#focusList").get_by_role("option",name="Luleå",exact=True).click()
        page.locator("#xs").select_option("standard")
        page.locator("#ys").select_option("quartiles")
        sex_state("Kön (saknar könsuppdelning)",False)
        if filename!="ekonomisk-standard.html":
            for affected in ("x","y"):
                other="y" if affected=="x" else "x"
                page.locator("#"+affected+"s").select_option("income")
                page.locator("#"+affected+"c").select_option("nettoinkomst")
                page.locator("#"+affected+"m").select_option("Medelvärde för samtliga, tkr")
                sex_state("Kön (bara "+affected.upper()+"-axel)",True)
                fixed_src=page.locator("#"+other+"s").input_value()
                fixed_c=page.locator("#"+other+"c").input_value()
                fixed=column(std,standard["ages"].index(page.locator("#"+other+"a").input_value())*len(standard["measures"])+standard["measures"].index(fixed_c)) if fixed_src=="standard" else column(qr,quartiles["measures"].index(fixed_c))
                observed=[]
                for gender in income["sexes"]:
                    page.locator("#sex").select_option(gender)
                    expect(page.locator("#axisLock")).to_be_enabled()
                    variable=column(read(f"{year}-{gender}.json"),ix("nettoinkomst","Medelvärde för samtliga, tkr"))
                    check_scatter(plot(page,"plot"),variable if affected=="x" else fixed,fixed if affected=="x" else variable)
                    observed.append(variable)
                assert any(observed[0]!=v for v in observed[1:])
                page.locator("#"+affected+"s").select_option("standard" if affected=="x" else "quartiles")
                sex_state("Kön (saknar könsuppdelning)",False)
            page.locator("#xs").select_option("income")
            page.locator("#ys").select_option("income")
            sex_state("Kön",True)
        print("Contextual sex filter and actual sex-specific scatter coordinates verified",filename,flush=True)
        # Verify demographic columns against the persisted published counts.
        dm=read("demographic-manifest.json")
        def demo_col(topic,cat,gender,share):
            src=dm["sources"][topic];idx=src["categories"].index(cat);ti=src["total_index"]
            pack=read(f"household-{year}.json" if topic=="household" else f"demographic-{year}-{gender}.json")
            out={}
            for code,row in (pack if topic=="household" else pack["rows"]).items():
                if topic=="household":total=row[ti];v=row[idx]
                elif topic=="age":total=row["age"][ti];v=row["age"][idx]
                else:
                    total=pack["total_overrides"].get(code,{}).get(topic,row["age"][dm["sources"]["age"]["total_index"]])
                    v=total if idx==ti else row[topic][idx-int(idx>ti)]
                if v is not None and (not share or (total is not None and total>0)):
                    out[code]=100*v/total if share else v
            return out
        page.locator("#ys").select_option("demography")
        page.locator("#yTopic").select_option("household")
        hc=dm["sources"]["household"]["categories"][0]
        page.locator("#yc").select_option(hc)
        page.locator("#ym").select_option("Andel (%)")
        fixed=demo_col("household",hc,"totalt",True)
        for topic in ("age","background","birth_region","civil_status","household"):
            page.locator("#xs").select_option("demography")
            page.locator("#xTopic").select_option(topic)
            src=dm["sources"][topic]
            options=page.locator("#xc option").evaluate_all("(els)=>els.map(e=>e.value)")
            assert options==[v for i,v in enumerate(src["categories"]) if topic in ("age","household") or i!=src["total_index"]]
            sex_state("Kön (saknar könsuppdelning)" if topic=="household" else "Kön (bara X-axel)",topic!="household")
            for cat in options:
                page.locator("#xc").select_option(cat)
                for measure in (["Antal"] if cat==src["categories"][src["total_index"]] else ["Antal","Andel (%)"]):
                    if page.locator("#xm").is_enabled():page.locator("#xm").select_option(measure)
                    expect(page.locator("#axisLock")).to_be_enabled()
                    gender=page.locator("#sex").input_value()
                    check_scatter(plot(page,"plot"),demo_col(topic,cat,gender,measure=="Andel (%)"),fixed)
            if topic!="household":
                cat=next(v for v in options if v!=src["categories"][src["total_index"]])
                page.locator("#xc").select_option(cat)
                page.locator("#xm").select_option("Andel (%)")
                for gender in dm["sexes"]:
                    page.locator("#sex").select_option(gender)
                    expect(page.locator("#axisLock")).to_be_enabled()
                    check_scatter(plot(page,"plot"),demo_col(topic,cat,gender,True),fixed)
        page.locator("#ys").select_option("demography")
        page.locator("#yTopic").select_option("age")
        sex_state("Kön (bara Y-axel)",True)
        page.locator("#yc").select_option(dm["sources"]["age"]["categories"][0])
        page.locator("#xs").select_option("demography")
        page.locator("#xTopic").select_option("background")
        sex_state("Kön",True)
        page.locator("#xc").select_option("utländsk bakgrund")
        page.locator("#xm").select_option("Andel (%)")
        page.locator("#sex").select_option("kvinnor")
        expect(page.locator("#axisLock")).to_be_enabled()
        check_scatter(plot(page,"plot"),demo_col("background","utländsk bakgrund","kvinnor",True),demo_col("age",dm["sources"]["age"]["categories"][0],"kvinnor",False))
        print("All 33 demographic variables, counts/shares and contextual sex filters verified",filename,flush=True)
        page.close()
    browser.close()
(OUT/"numeric-report.json").write_text(json.dumps(results,ensure_ascii=False,indent=2))
assert len(results)==3
