"""Numerically verify the education page against the verified SCB annual packages."""
import json
import math
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

ROOT = Path("site/data")
def read(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))

manifest = read("education-manifest.json")
def source(year):
    return next(s for s in manifest["sources"].values() if year in s["years"])

def close(a, b):
    if b is None:
        assert a is None, (a, b)
    else:
        assert a is not None and math.isclose(a, b, rel_tol=1e-10, abs_tol=1e-8), (a, b)

def value(row, role, share, roles):
    total = sum(row) if all(v is not None for v in row) else None
    if role == "total":
        n = total
    elif role == "post_secondary":
        v, w = (row[roles.index(r)] for r in ("post_secondary_short", "post_secondary_long"))
        n = v + w if v is not None and w is not None else None
    else:
        n = row[roles.index(role)]
    return (100*n/total if n is not None and total else None) if share else n

def traces(page, id):
    return page.locator("#" + id).evaluate("(el)=>el.data")

def settle(page, year):
    expect(page.locator("#status")).to_contain_text("områden med båda värdena", timeout=120000)
    expect(page.locator("#status")).to_contain_text("· " + year)
    # Activate the same progressive chart entry points used on scroll.
    page.evaluate("async()=>{for(const g of ['education','distribution','extra'])await activateChartGroup(g)}")
    expect(page.locator("#educationProfileInfo")).to_contain_text("· " + year + " ·", timeout=120000)

def check(page, year, prefix, scope="all", area_share=False, role="post_secondary", share=True, asc=False):
    settle(page, year)
    src = source(year)
    roles = src["category_roles"]
    rows = read(f"education-deso-{year}.json")
    refs = read(f"education-reference-{year}.json")
    selected = {k:r for k,r in rows.items() if k.startswith(prefix)}
    valid = {k:r for k,r in selected.items() if all(v is not None for v in r)}
    expect(page.locator("#educationYearInfo")).to_contain_text(src["age_by_year"][year])
    expect(page.locator("#educationYearInfo")).to_contain_text("DeSO " + src["deso_version"])
    def included(k):
        return scope == "all" or (scope == "local" and k.startswith(prefix)) or (scope == "county" and k.startswith(prefix[:2]))
    expected = {k:(value(r,role,share,roles),value(r,"total",False,roles)) for k,r in rows.items() if included(k)}
    expected = {k:v for k,v in expected.items() if None not in v}
    result = {d[2]:(x,y) for t in traces(page,"plot")[:2] for d,x,y in zip(t["customdata"],t["x"],t["y"])}
    assert set(result)==set(expected)
    for k,(x,y) in result.items():
        close(x, expected[k][0]); close(y, expected[k][1])
    local_trace=traces(page,"plot")[1]
    assert all(d[2].startswith(prefix) for d in local_trace["customdata"])
    profile=traces(page,"educationProfile")
    groups=[valid, {k:r for k,r in rows.items() if included(k) and not k.startswith(prefix) and all(v is not None for v in r)}]
    for t, group in zip(profile,groups):
        sums=[sum(r[i] for r in group.values()) for i in range(len(roles))]
        total=sum(sums)
        for i,v in enumerate(t["y"]):
            close(v,100*sums[i]/total if total else None)
            assert t["customdata"][i][:3]==[sums[i],total,len(group)]
    assert len(profile)==(1 if scope=="local" else 2)
    for i,t in enumerate(traces(page,"educationCounts")):
        correct={k:value(r,roles[i],area_share,roles) for k,r in valid.items() if not area_share or sum(r)>0}
        assert set(t["x"])==set(correct)
        for k,v in zip(t["x"],t["y"]): close(v,correct[k])
    for t,code in zip(traces(page,"educationReferences"),[prefix,prefix[:2],"00"]):
        for i,r in enumerate([*roles,"post_secondary"]):
            close(t["y"][i],value(refs[code],r,True,roles))
            assert t["customdata"][i]==[value(refs[code],r,False,roles),value(refs[code],"total",False,roles)]
    # National ranking never changes population when comparison scope changes.
    national={k:value(r,role,share,roles) for k,r in rows.items()}
    national={k:v for k,v in national.items() if v is not None}
    ranked=sorted(national.values(),reverse=not asc)
    ranks={}
    for i,v in enumerate(ranked,1): ranks.setdefault(v,i)
    got={d[2]:(x,y) for t in traces(page,"rankPlot") for d,x,y in zip(t["customdata"],t["x"],t["y"])}
    assert set(got)==set(national)
    for k,(rank,v) in got.items():
        close(v,national[k]); assert rank==ranks[national[k]]
    # Histogram percentages and boxplot input cover the selected comparison.
    for t in traces(page,"histPlot"): close(sum(t["y"]),100)
    box=traces(page,"boxPlot")[0]["y"]
    correct=sorted(v for k,v in national.items() if included(k))
    assert len(box)==len(correct)
    for a,b in zip(sorted(box),correct): close(a,b)

with sync_playwright() as p:
    browser=p.chromium.launch(args=["--enable-unsafe-swiftshader"])
    page=browser.new_page(viewport={"width":1440,"height":1000})
    errors=[]
    page.on("pageerror",lambda e: errors.append(str(e)))
    page.goto("http://127.0.0.1:8765/utbildningsniva.html")
    expect(page.locator("#xs")).to_have_value("education",timeout=120000)
    expect(page.locator("#ys")).to_have_value("education")
    expect(page.locator("#xc")).to_have_value("post_secondary")
    expect(page.locator("#yc")).to_have_value("total")
    expect(page.locator("#xm")).to_have_value("Andel (%)")
    expect(page.locator("#sex")).to_be_disabled()
    assert set(page.locator("#year option").evaluate_all("(els)=>els.map(e=>e.value)"))==set(manifest["years"])
    latest=manifest["years"][-1]
    check(page,latest,"2580")
    # Explicitly exercise both method breaks and a second municipality.
    for year in ("2024","2023","2022"):
        page.locator("#year").select_option(year)
        check(page,year,"2580")
    page.locator("#focusSearch").fill("Boden")
    page.get_by_role("option",name="Boden",exact=True).click()
    page.locator("#comparison").select_option("county")
    page.locator("#educationAreaMeasure").select_option("share")
    page.locator("#xc").select_option("post_secondary_long")
    page.locator("#rankOrder").select_option("asc")
    check(page,"2022","2582",scope="county",area_share=True,role="post_secondary_long",asc=True)
    page.locator("#comparison").select_option("local")
    page.locator("#xm").select_option("Antal personer")
    check(page,"2022","2582",scope="local",area_share=True,role="post_secondary_long",share=False,asc=True)
    # Direct edge case assertions on the same function driving browser axes.
    assert page.evaluate("""()=>{const s=educationSource('2022');return [
        educationValue([1,2,3,4,5],'post_secondary',false,s),
        educationValue([1,2,3,4,5],'total',false,s),
        educationValue([1,2,3,4,null],'post_secondary',true,s),
        educationValue([1,2,null,4,5],'post_secondary',false,s),
        educationValue([0,0,0,0,0],'unknown',true,s),
        educationValue([0,0,0,0,0],'unknown',false,s)]}""")==[7,15,None,None,None,0]
    page.locator("#ys").select_option("standard")
    assert set(page.locator("#year option").evaluate_all("(els)=>els.map(e=>e.value)"))==set(manifest["years"]) & set(read("standard-manifest.json")["years"])
    expect(page.locator("#status")).to_contain_text("områden med båda värdena",timeout=120000)
    assert not errors,errors
    for filename in ("index.html","demografi.html","bostadsbestand.html","ekonomisk-standard.html","inkomstfordelning.html","kartor.html","tidsutveckling.html","korrelationer.html"):
        assert 'href="utbildningsniva.html"' in (Path("site")/filename).read_text(encoding="utf-8")
    browser.close()
print("Education browser: SCB counts, shares, profiles, official references, ranking, distributions and filters verified",flush=True)
