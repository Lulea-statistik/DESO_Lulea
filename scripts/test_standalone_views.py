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
        if filename=="tidsutveckling.html":
            expect(page.locator("#timeInfo")).to_contain_text("Median och kvartilintervall",timeout=120000)
            def verify_time():
                traces=page.evaluate("()=>document.getElementById('timePlot').data")
                years={str(y) for t in traces if t.get("name")=="Luleå" and t.get("mode")=="lines+markers" for y in t["x"]}
                assert years==set(read("standard-manifest.json")["years"])
            verify_time()
            page.locator("#comparison").select_option("fa")
            expect(page.locator("#timeInfo")).to_contain_text("Median och kvartilintervall",timeout=120000)
            verify_time()
            assert any("FA25" in t.get("name","") for t in page.evaluate("()=>document.getElementById('timePlot').data"))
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
            expected=json.loads(Path("site/geo/municipal/deso-2025-2580.json").read_text())
            # Leaflet may close or reorder rings in its own representation; verify decoded source exactly instead.
            decoded=page.evaluate("()=>loadCounty('2025','2580',new AbortController().signal)")
            assert decoded==expected
            assert not any(u.endswith("/geo/deso-2025-25.bin") for u in requests),requests
            page.locator("#year").select_option("2023")
            expect(page.locator("#mapInfo")).to_contain_text("DeSO 2018",timeout=90000)
            assert page.evaluate("()=>mapLayer.getLayers().length")==46
            page.locator("#mapScope").select_option("county")
            expect(page.locator("#mapRun")).to_be_enabled(timeout=90000)
            assert page.evaluate("()=>mapLayer.getLayers().length")>46
            page.locator("#xs").select_option("quartiles")
            expect(page.locator("#mapRun")).to_be_enabled(timeout=90000)
            expect(page.locator("#mapTitle")).to_contain_text("Medianvärde")
        assert not errors,errors
        print("Automatic standalone view passed",filename,flush=True)
        page.close()
    browser.close()
