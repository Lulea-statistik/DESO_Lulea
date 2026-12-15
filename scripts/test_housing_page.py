"""Browser checks for the dedicated housing analysis using published package values."""
import json
import math
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
ROOT = Path("site/data")
def read(name):
    return json.loads((ROOT / name).read_text())
manifest = read("housing-manifest.json")
def expected(year, prefix):
    source = next(s for s in manifest["sources"].values() if year in s["years"])
    return source["categories"], {k:r for k,r in read(f"housing-deso-{year}.json").items() if k.startswith(prefix)}
def close(a,b):
    assert math.isclose(a,b,abs_tol=1e-8,rel_tol=1e-8), (a,b)
def check(page,year,prefix):
    cats, rows = expected(year,prefix)
    valid = {k:r for k,r in rows.items() if all(v is not None for v in r)}
    expect(page.locator("#status")).to_contain_text("områden med båda värdena",timeout=120000)
    assert page.locator("#year").input_value() == year
    expected_codes = sorted(k for k,r in valid.items() if sum(r)>0)
    page.wait_for_function("""(keys)=>{const t=document.getElementById('plot').data?.[1];return t?.customdata&&JSON.stringify(t.customdata.map(d=>d[2]).sort())===JSON.stringify(keys)}""",arg=expected_codes,timeout=120000)
    expect(page.locator("#status")).to_contain_text("· "+year)
    traces = page.evaluate("()=>document.getElementById('plot').data")
    local = traces[1]
    result = {d[2]:(x,y) for d,x,y in zip(local["customdata"],local["x"],local["y"])}
    correct = {k:(100*r[cats.index("hyresrätt")]/sum(r),sum(r)) for k,r in valid.items() if sum(r)>0}
    assert set(result)==set(correct)
    for k,(x,y) in result.items():
        close(x,correct[k][0]);close(y,correct[k][1])
    page.locator("#housingProfile").scroll_into_view_if_needed()
    name=next(iter(read("names-"+("2025" if year>="2024" else "2018")+".json")[k][1] for k in rows))
    expect(page.locator("#housingProfileInfo")).to_contain_text(name+" · "+year+" · "+str(len(valid))+" av "+str(len(rows)),timeout=120000)
    profile = page.evaluate("()=>document.getElementById('housingProfile').data[0]")
    sums = [sum(r[i] for r in valid.values()) for i in range(len(cats))]
    assert profile["x"]==cats
    for v,n in zip(profile["y"],sums):
        close(v,100*n/sum(sums))
    assert profile["customdata"]==[[n,sum(sums),len(valid),len(rows)] for n in sums]
    page.locator("#housingCounts").scroll_into_view_if_needed()
    page.wait_for_function("()=>document.getElementById('housingCounts').data?.length===4",timeout=120000)
    for t in page.evaluate("()=>document.getElementById('housingCounts').data"):
        assert dict(zip(t["x"],t["y"]))=={k:r[cats.index(t["name"])] for k,r in valid.items()}
with sync_playwright() as p:
    browser=p.chromium.launch(args=["--enable-unsafe-swiftshader"])
    page=browser.new_page(viewport={"width":1440,"height":1000})
    errors=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.goto("http://127.0.0.1:8765/bostadsbestand.html")
    expect(page.locator("#xs")).to_have_value("housing",timeout=120000)
    expect(page.locator("#ys")).to_have_value("housing")
    expect(page.locator("#xc")).to_have_value("hyresrätt")
    expect(page.locator("#xm")).to_have_value("Andel (%)")
    expect(page.locator("#yc")).to_have_value("Totalt antal bostäder")
    expect(page.locator("#sex")).to_be_disabled()
    assert set(page.locator("#year option").evaluate_all("(els)=>els.map(e=>e.value)"))==set(manifest["years"])
    check(page,manifest["years"][-1],"2580")
    page.locator("#year").select_option("2023")
    check(page,"2023","2580")
    page.locator("#focusSearch").fill("Boden")
    page.get_by_role("option",name="Boden",exact=True).click()
    check(page,"2023","2582")
    page.locator("#ys").select_option("standard")
    assert set(page.locator("#year option").evaluate_all("(els)=>els.map(e=>e.value)"))==set(manifest["years"]) & set(read("standard-manifest.json")["years"])
    expect(page.locator("#status")).to_contain_text("områden med båda värdena",timeout=120000)
    assert not errors,errors
    browser.close()
print("Housing page counts, shares, profiles, year intersections and municipality filters verified",flush=True)
