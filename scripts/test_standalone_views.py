import json,math
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
root=Path("site/data")
def read(name):return json.loads((root/name).read_text())
with sync_playwright() as p:
    browser=p.chromium.launch(args=["--enable-unsafe-swiftshader"])
    for filename in ("tidsutveckling.html","kartor.html"):
        page=browser.new_page(viewport={"width":1440,"height":1000})
        errors=[];requests=[];page.on("pageerror",lambda e:errors.append(str(e)));page.on("request",lambda r:requests.append(r.url))
        page.goto("http://127.0.0.1:8765/"+filename,wait_until="domcontentloaded")
        expect(page.locator("#xs")).to_have_value("standard")
        expect(page.locator("#focus")).to_have_value("2580")
        expect(page.locator("#sex")).to_be_disabled()
        assert page.locator("#sex option").all_text_contents()==["Totalt"]
        if filename=="tidsutveckling.html":
            expect(page.locator("#timeInfo")).to_contain_text("Median och kvartilintervall",timeout=120000)
            def verify_time():
                traces=page.evaluate("()=>document.getElementById('timePlot').data")
                years={str(y) for t in traces if t.get("name")=="Luleå" and t.get("mode")=="lines+markers" for y in t["x"]}
                assert years==set(read("standard-manifest.json")["years"])
            verify_time()
            annual_requests=lambda:len([u for u in requests if "/data/standard-" in u and u.rsplit("/",1)[-1][9:13].isdigit()])
            n=annual_requests()
            assert n==14,n
            assert all(u.endswith('.bin') for u in requests if '/data/standard-' in u and u.rsplit('/',1)[-1][9:13].isdigit()),requests
            page.locator("#comparison").select_option("fa")
            expect(page.locator("#timeInfo")).to_contain_text("Median och kvartilintervall",timeout=120000)
            verify_time()
            assert any("FA25" in t.get("name","") for t in page.evaluate("()=>document.getElementById('timePlot').data"))
            assert annual_requests()==n,(n,annual_requests())
            page.locator("#focusSearch").fill("Boden")
            page.locator("#focusList").get_by_role("option",name="Boden",exact=True).click()
            expect(page.locator("#timeInfo")).to_contain_text("Median och kvartilintervall",timeout=120000)
            assert annual_requests()==n
            assert any(t.get("name")=="Boden" for t in page.evaluate("()=>document.getElementById('timePlot').data"))
            page.locator("#focusSearch").fill("Luleå")
            page.locator("#focusList").get_by_role("option",name="Luleå",exact=True).click()
            expect(page.locator("#timeInfo")).to_contain_text("Median och kvartilintervall",timeout=120000)
            assert annual_requests()==n
            print("Time column cache: no new annual requests on geography changes",flush=True)
            page.locator("#xs").select_option("quartiles")
            expect(page.locator("#timeInfo")).to_contain_text("Median och kvartilintervall",timeout=120000)
            expect(page.locator("#timeTitle")).to_contain_text("Medianvärde")
            verify_time()
        else:
            expect(page.locator("#mapInfo")).to_contain_text("48 DeSO",timeout=90000)
            expect(page.locator("#mapInfo")).to_contain_text("DeSO 2025")
            assert page.evaluate("()=>mapLayer.getLayers().length")==48
            assert any(u.endswith("/geo/municipal/deso-2025-2580.bin") for u in requests),requests
            assert not any("/geo/" in u and "deso-" in u and u.endswith(".json") for u in requests),requests
            assert any(u.endswith("/data/standard-2024.bin") for u in requests),requests
            assert not any(u.endswith("/data/standard-2024.json") for u in requests),requests
            expected=json.loads(Path("site/geo/municipal/deso-2025-2580.json").read_text())
            # Leaflet may close or reorder rings in its own representation; verify decoded source exactly instead.
            decoded=page.evaluate("()=>loadCounty('2025','2580',new AbortController().signal)")
            assert decoded==expected
            assert not any(u.endswith("/geo/deso-2025-25.bin") for u in requests),requests
            page.evaluate("()=>{window.initialLayer=mapLayer;window.initialFeatures=mapLayer.getLayers().slice();mapInstance.setZoom(mapInstance.getZoom()+1,{animate:false});window.initialZoom=mapInstance.getZoom()}")
            geo_requests=lambda:len([u for u in requests if "/geo/" in u and u.endswith(".bin")])
            n=geo_requests()
            page.locator("#xs").select_option("quartiles")
            expect(page.locator("#mapRun")).to_be_enabled(timeout=90000)
            expect(page.locator("#mapTitle")).to_contain_text("Medianvärde")
            assert geo_requests()==n
            assert page.evaluate("()=>mapLayer===window.initialLayer && mapLayer.getLayers().every((l,i)=>l===window.initialFeatures[i]) && mapInstance.getZoom()===window.initialZoom")
            values=read("quartiles-2024.json")
            actual=page.evaluate("()=>mapLayer.getLayers().map(l=>({code:l.feature.properties.desokod,tooltip:l.getTooltip().getContent().textContent,color:l.options.fillColor}))")
            valid=[values[r["code"]][4] for r in actual if values.get(r["code"]) and values[r["code"]][4] is not None]
            lo,hi=min(valid),max(valid)
            colors=["#eff3ff","#bdd7e7","#6baed6","#3182bd","#08519c"]
            for row in actual:
                v=values.get(row["code"],[None]*7)[4]
                expected_color="#b7bdc5" if v is None else colors[2] if hi==lo else colors[max(0,min(4,math.floor((v-lo)/((hi-lo)/5))))]
                assert row["color"]==expected_color,(row,v)
                assert "Medianvärde" in row["tooltip"],row
            print("Map reuse: identical layers, no geometry requests, preserved zoom, verified colors and tooltips",flush=True)
            page.locator("#xs").select_option("standard")
            expect(page.locator("#mapRun")).to_be_enabled(timeout=90000)
            page.locator("#year").select_option("2023")
            expect(page.locator("#mapInfo")).to_contain_text("DeSO 2018",timeout=90000)
            assert page.evaluate("()=>mapLayer.getLayers().length")==46
            assert page.evaluate("()=>mapLayer!==window.initialLayer")
            page.locator("#mapScope").select_option("county")
            expect(page.locator("#mapRun")).to_be_enabled(timeout=90000)
            assert page.evaluate("()=>mapLayer.getLayers().length")>46
            page.locator("#xs").select_option("quartiles")
            expect(page.locator("#mapRun")).to_be_enabled(timeout=90000)
            expect(page.locator("#mapTitle")).to_contain_text("Medianvärde")
            page.locator("#year").select_option("2024")
            expect(page.locator("#mapRun")).to_be_enabled(timeout=90000)
            before=len(requests)
            page.locator("#mapScope").select_option("all")
            expect(page.locator("#mapInfo")).to_contain_text("Översiktsgeometri",timeout=120000)
            assert page.evaluate("()=>mapLayer.getLayers().length")==6160
            assert any(u.endswith("/geo/overview/sweden-2025.bin") for u in requests[before:])
            assert not any("/geo/deso-" in u for u in requests[before:])
            expected_codes=set()
            for path in Path("site/geo").glob("deso-2025-*.json"):
                expected_codes.update(f["properties"]["desokod"] for f in json.loads(path.read_text())["features"])
            assert set(page.evaluate("()=>mapLayer.getLayers().map(l=>l.feature.properties.desokod)"))==expected_codes
            national_colors=page.evaluate("()=>Object.fromEntries(mapLayer.getLayers().map(l=>[l.feature.properties.desokod,l.options.fillColor]))")
            legend=page.locator("#mapLegend").inner_text()
            page.evaluate("()=>{mapInstance.setView([65.58,22.15],10,{animate:false});}")
            expect(page.locator("#mapDetailInfo")).to_contain_text("Fullständig originalgeometri i kartvyn",timeout=120000)
            assert page.evaluate("()=>!mapInstance.hasLayer(mapLayer)&&mapInstance.hasLayer(viewportDetail.layer)")
            detail=page.evaluate("()=>viewportDetail.layer.getLayers().map(l=>({code:l.feature.properties.desokod,feature:l.feature,color:l.options.fillColor}))")
            counties={r["code"][:2] for r in detail}
            assert "25" in counties and len(counties)<21
            exact={}
            for county in counties:
                for feature in json.loads(Path(f"site/geo/deso-2025-{county}.json").read_text())["features"]:
                    exact[feature["properties"]["desokod"]]=feature
            assert len(detail)==len(exact)
            for row in detail:
                assert row["feature"]==exact[row["code"]]
                assert row["color"]==national_colors[row["code"]]
            assert page.locator("#mapLegend").inner_text()==legend
            page.evaluate("()=>{mapInstance.setView([62,16],5,{animate:false});}")
            expect(page.locator("#mapDetailInfo")).to_contain_text("Zooma in",timeout=90000)
            assert page.evaluate("()=>mapInstance.hasLayer(mapLayer)&&!viewportDetail.layer")
            print("Viewport detail: exact original polygons, national colors, exclusive layers, zoom-out verified",flush=True)
            page.locator("#mapFullDetail").check()
            expect(page.locator("#mapInfo")).to_contain_text("Fullständig geometri",timeout=180000)
            assert page.evaluate("()=>mapLayer.getLayers().length")==6160
            page.locator("#mapFullDetail").uncheck()
            expect(page.locator("#mapInfo")).to_contain_text("Översiktsgeometri",timeout=120000)
            print("National overview and original detail verified",flush=True)
        page.locator("#xs").select_option("income")
        page.locator("#xc").select_option("nettoinkomst")
        page.locator("#xm").select_option("Medelvärde för samtliga, tkr")
        expect(page.locator("#sex")).to_be_enabled()
        manifest=read("manifest.json")
        idx=manifest["components"].index("nettoinkomst")*len(manifest["measures"])+manifest["measures"].index("Medelvärde för samtliga, tkr")
        observed=[]
        if filename=="kartor.html":
            page.locator("#mapScope").select_option("local")
        for gender in manifest["sexes"]:
            page.locator("#sex").select_option(gender)
            if filename=="tidsutveckling.html":
                expect(page.locator("#timeTitle")).to_contain_text(gender,timeout=120000)
                expect(page.locator("#timeRun")).to_be_enabled(timeout=120000)
                expect(page.locator("#timeInfo")).to_contain_text("Median och kvartilintervall",timeout=120000)
                traces=page.evaluate("()=>document.getElementById('timePlot').data")
                actual={str(y):v for t in traces if t.get("name")=="Luleå" and t.get("mode")=="lines+markers" for y,v in zip(t["x"],t["y"])}
                import statistics
                for year in manifest["years"]:
                    vals=[row[idx] for k,row in read(f"{year}-{gender}.json").items() if k.startswith("2580") and row[idx] is not None]
                    assert math.isclose(actual[str(year)],statistics.median(vals),rel_tol=1e-9,abs_tol=1e-9),(gender,year,actual[str(year)],statistics.median(vals))
                observed.append(actual)
            else:
                expect(page.locator("#mapRun")).to_be_enabled(timeout=120000)
                expect(page.locator("#mapTitle")).to_contain_text(gender)
                actual=page.evaluate("()=>mapLayer.getLayers().map(l=>({code:l.feature.properties.desokod,color:l.options.fillColor}))")
                pack=read(f"{page.locator('#year').input_value()}-{gender}.json")
                vals=[pack[r["code"]][idx] for r in actual if r["code"] in pack and pack[r["code"]][idx] is not None]
                lo,hi=min(vals),max(vals)
                colors=["#eff3ff","#bdd7e7","#6baed6","#3182bd","#08519c"]
                for row in actual:
                    v=pack.get(row["code"],[None]*len(manifest["components"])*len(manifest["measures"]))[idx]
                    expected="#b7bdc5" if v is None else colors[2] if hi==lo else colors[max(0,min(4,math.floor((v-lo)/((hi-lo)/5))))]
                    assert row["color"]==expected
                observed.append({r["code"]:r["color"] for r in actual})
        assert any(v!=observed[0] for v in observed[1:])
        page.locator("#xs").select_option("standard")
        expect(page.locator("#sex")).to_be_disabled()
        assert page.locator("#sex option").all_text_contents()==["Totalt"]
        print("Standalone sex filter: exact annual medians or map colors verified",filename,flush=True)
        assert not any("papaparse" in u for u in requests),requests
        if filename=="kartor.html":
            assert not any("plotly" in u for u in requests),requests
            assert page.evaluate("()=>typeof Plotly")== "undefined"
        else:
            assert not any("leaflet" in u for u in requests),requests
            assert page.evaluate("()=>typeof L")== "undefined"
        print("Targeted libraries verified",filename,flush=True)
        assert not errors,errors
        print("Automatic standalone view passed",filename,flush=True)
        page.close()
    browser.close()
