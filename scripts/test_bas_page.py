"""Numerically test BAS browser axes, profiles, references and controls against SCB files."""
import json
import math
import os
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
ROOT=Path("site/data")
def read(name):return json.loads((ROOT/name).read_text(encoding="utf-8"))
m=read("bas-manifest.json")
def cell(p,row,**sel):
    i=0
    for d in p["axis_order"]:
        a=p["axes"][d];v=sel.get(d,a[0] if len(a)==1 else None)
        if v not in a:return None
        i=i*len(a)+a.index(v)
    return row[i]
def pair(p,row,kind,role,sex,age):
    codes={"employed":"0000089X","unemployed":"0000089W","labour_force":"0000089V","outside":"0000089Z","population":"0000089Y"}
    if kind=="status":
        return cell(p,row,Kon=sex,Alder=age,ContentsCode=codes[role]),cell(p,row,Kon=sex,Alder=age,ContentsCode=codes["labour_force" if role=="unemployed" else "population"])
    d="SNI2007" if kind=="industry" else "ArbetsSektor";total="A-U+US" if kind=="industry" else "010"
    return cell(p,row,Kon=sex,**{d:role}),cell(p,row,Kon=sex,**{d:total})
def value(pair,share):
    n,d=pair
    return None if n is None or share and (d is None or d<=0) else 100*n/d if share else n
def close(a,b):
    if b is None:assert a is None,(a,b)
    else:assert a is not None and math.isclose(a,b,abs_tol=1e-8,rel_tol=1e-10),(a,b)
def traces(page,id):return page.locator("#"+id).evaluate("(el)=>el.data")
def settle(page,y):
    expect(page.locator("#status")).to_contain_text("områden med båda värdena",timeout=120000)
    expect(page.locator("#status")).to_contain_text("· "+y)
    page.evaluate("async()=>{for(const g of ['bas','distribution','extra'])await activateChartGroup(g)}")
    expect(page.locator("#basProfileInfo")).to_contain_text("· "+y+" ·",timeout=120000)
def check(page,y,prefix="2580",scope="all",sex="1+2",xkind="status",xrole="employed",xage="20-64",xshare=True,ykind="status",yrole="unemployed",yage="20-64",yshare=True):
    settle(page,y)
    def values(kind,role,age,share):
        p=read(f"bas-{kind}-deso-{y}.json")
        return {k:v for k,row in p["rows"].items() if (v:=value(pair(p,row,kind,role,sex,age),share)) is not None}
    x=values(xkind,xrole,xage,xshare);yy=values(ykind,yrole,yage,yshare)
    def included(k):return scope=="all" or k.startswith(prefix if scope=="local" else prefix[:2])
    expected={k:(v,yy[k]) for k,v in x.items() if k in yy and included(k)}
    actual={d[2]:(a,b) for t in traces(page,"plot")[:2] for d,a,b in zip(t["customdata"],t["x"],t["y"])}
    assert set(actual)==set(expected),(len(actual),len(expected))
    for k,(a,b) in actual.items():close(a,expected[k][0]);close(b,expected[k][1])
    rank={};ranked=sorted(x.values(),reverse=True)
    for i,v in enumerate(ranked,1):rank.setdefault(v,i)
    got={d[2]:(a,b) for t in traces(page,"rankPlot") for d,a,b in zip(t["customdata"],t["x"],t["y"])}
    assert set(got)==set(x)
    for k,(a,b) in got.items():assert a==rank[x[k]];close(b,x[k])
    for t in traces(page,"histPlot"):close(sum(t["y"]),100)
    box=traces(page,"boxPlot")[0]["y"]
    correct=sorted(v for k,v in x.items() if included(k))
    assert len(box)==len(correct)
    for a,b in zip(sorted(box),correct):close(a,b)
    return len(actual)
def profile(page,y,prefix,kind,role,age,sex,share):
    p=read(f"bas-{kind}-deso-{y}.json");local={k:r for k,r in p["rows"].items() if k.startswith(prefix)}
    # Area trace and local weighted profile for the selected role.
    expected={k:value(pair(p,r,kind,role,sex,age),share) for k,r in local.items()}
    expected={k:v for k,v in expected.items() if v is not None}
    tr=traces(page,"basCounts")[0]
    assert set(tr["x"])==set(expected)
    for k,v in zip(tr["x"],tr["y"]):close(v,expected[k])
    tr=traces(page,"basProfile")[0];idx=next(i for i,s in enumerate(tr["x"]) if s==page.locator("#basAreaRole option:checked").text_content())
    ps=[pair(p,local[k],kind,role,sex,age) for k in expected]
    n=sum(v[0] for v in ps);d=sum(v[1] for v in ps) if all(v[1] is not None for v in ps) else None
    close(tr["y"][idx],value((n,d),share));assert tr["customdata"][idx]==[n,d,len(ps),len(local)]
    return idx
with sync_playwright() as p:
    kw={"args":["--enable-unsafe-swiftshader","--no-sandbox"]}
    if os.environ.get("CHROMIUM_PATH"):kw["executable_path"]=os.environ["CHROMIUM_PATH"]
    browser=p.chromium.launch(**kw);page=browser.new_page(viewport={"width":1440,"height":1000});errors=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.goto("http://127.0.0.1:8765/arbetsmarknad.html")
    expect(page.locator("#xs")).to_have_value("bas-status",timeout=120000)
    expect(page.locator("#ys")).to_have_value("bas-status")
    expect(page.locator("#xa")).to_have_value("20-64")
    expect(page.locator("#ya")).to_have_value("20-64")
    expect(page.locator("#xc")).to_have_value("employed")
    expect(page.locator("#yc")).to_have_value("unemployed")
    expect(page.locator("#xm")).to_have_value("Andel (%)")
    expect(page.locator("#ym")).to_have_value("Andel (%)")
    assert set(page.locator("#year option").evaluate_all("(els)=>els.map(e=>e.value)"))==set(m["years"])
    y=m["years"][-1];n=check(page,y)
    profile(page,y,"2580","status","employed","20-64","1+2",True)
    # Check every official rate in the selected geography against the directly published SCB cells.
    rates=read(f"bas-rates-{y}.json")
    for t,code in zip(traces(page,"basReferences"),["2580","25","00"]):
        for i,cc in enumerate(["000002NS","000002NN","000002NK"]):
            q=rates["columns"].index(["1+2","20-64",cc]);close(t["y"][i],rates["regions"][code][q][0])
    page.locator("#year").select_option("2020")
    check(page,"2020")
    assert "20-65" not in page.locator("#ya option").evaluate_all("(e)=>e.map(x=>x.value)")
    assert "20-65" in page.locator("#xa option").evaluate_all("(e)=>e.map(x=>x.value)")
    assert "20-66" not in page.locator("#xa option").evaluate_all("(e)=>e.map(x=>x.value)")
    page.locator("#year").select_option(y)
    page.locator("#focusSearch").fill("Boden");page.get_by_role("option",name="Boden",exact=True).click()
    page.locator("#comparison").select_option("county")
    page.locator("#sex").select_option("kvinnor")
    page.locator("#xs").select_option("bas-industry")
    page.locator("#xc").select_option("Q")
    page.locator("#xm").select_option("Andel (%)")
    page.locator("#ys").select_option("bas-sector")
    page.locator("#yc").select_option("550")
    page.locator("#ym").select_option("Antal personer")
    check(page,y,"2582","county","2","industry","Q","15-74",True,"sector","550","15-74",False)
    page.locator("#basTheme").select_option("industry")
    page.locator("#basAreaRole").select_option("Q")
    settle(page,y);profile(page,y,"2582","industry","Q","15-74","2",True)
    page.locator("#basTheme").select_option("sector")
    page.locator("#basMeasure").select_option("count")
    page.locator("#basAreaRole").select_option("550")
    settle(page,y);profile(page,y,"2582","sector","550","15-74","2",False)
    assert page.evaluate("()=>[basValue({n:0,d:5},true),basValue({n:1,d:0},true),basValue({n:null,d:5},true),basValue({n:0,d:null},false)]")==[0,None,None,0]
    assert not errors,errors
    for filename in ("index.html","demografi.html","bostadsbestand.html","utbildningsniva.html","ekonomisk-standard.html","inkomstfordelning.html","kartor.html","korrelationer.html","tidsutveckling.html"):
        assert 'href="arbetsmarknad.html"' in (Path("site")/filename).read_text()
    browser.close()
print("BAS browser verified: scatter, national ranks, histograms, boxplot, weighted profile, direct official rates, sex/age/theme filters; default points",n,flush=True)

