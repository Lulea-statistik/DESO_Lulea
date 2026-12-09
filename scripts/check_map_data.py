import json,sys,math
from pathlib import Path
from collections import Counter
from shapely.geometry import shape
root=Path(sys.argv[1])
geo=root/"geo";data=root/"data"
manifest=json.loads((geo/"manifest.json").read_text())
income=json.loads((data/"manifest.json").read_text())
standard=json.loads((data/"standard-manifest.json").read_text())
assert income["income_format"]=="indexed-json-v1"
report={}
for version,expected,local in (("2018",5984,46),("2025",6160,48)):
    info=manifest[version]
    assert info["source_epsg"]==3006 and info["geojson_epsg"]==4326
    assert len(set(info["counties"]))==21
    codes=set();counts=Counter();county_features={}
    for county in info["counties"]:
        fc=json.loads((geo/f"deso-{version}-{county}.json").read_text())
        assert fc["type"]=="FeatureCollection"
        for feature in fc["features"]:
            code=feature["properties"]["desokod"]
            assert code[:2]==county and code not in codes,code
            codes.add(code);counts[code[:4]]+=1;county_features[code]=feature
            g=shape(feature["geometry"])
            assert g.geom_type in ("Polygon","MultiPolygon") and g.is_valid and not g.is_empty,code
            x0,y0,x1,y1=g.bounds
            assert 10<=x0<=x1<=25 and 55<=y0<=y1<=70,(code,g.bounds)
    assert len(codes)==expected and counts["2580"]==local
    municipal_codes=set()
    assert set(info["municipal"])==set(counts)
    for municipality,meta in info["municipal"].items():
        path=geo/"municipal"/f"deso-{version}-{municipality}.json"
        fc=json.loads(path.read_text(encoding="utf-8"))
        assert fc["type"]=="FeatureCollection"
        assert path.stat().st_size==meta["bytes"]
        assert len(fc["features"])==counts[municipality]==meta["features"]
        for feature in fc["features"]:
            code=feature["properties"]["desokod"]
            assert code[:4]==municipality and code not in municipal_codes,code
            assert feature==county_features[code],(version,code,"geometry or properties changed")
            municipal_codes.add(code)
    assert municipal_codes==codes
    print(version,"exact municipality/county JSON matches",len(municipal_codes),flush=True)
    names=json.loads((data/f"names-{version}.json").read_text())
    assert set(names)==codes
    checked=[]
    for year in income["years"]:
        if ("2025" if int(year)>=2024 else "2018")!=version:continue
        packages=[(f"{year}-{sex}.json",len(income["components"])*len(income["measures"])) for sex in income["sexes"]]
        if year in standard["years"]:packages.append((f"standard-{year}.json",len(standard["ages"])*len(standard["measures"])))
        for filename,width in packages:
            rows=json.loads((data/filename).read_text())
            assert set(rows)<=codes
            valid=[0]*width;local_valid=[0]*width
            for code,row in rows.items():
                assert len(row)==width,(filename,code)
                for i,v in enumerate(row):
                    if v is None:continue
                    assert type(v) in (int,float) and math.isfinite(v),(filename,code,i)
                    valid[i]+=1
                    if code.startswith("2580"):local_valid[i]+=1
            checked.append({"file":filename,"valid_by_variable":valid,"missing_by_variable":[expected-v for v in valid],"lulea_valid":local_valid,"lulea_missing":[local-v for v in local_valid]})
    report[version]={"count":expected,"lulea":local,"county_count":len(info["counties"]),"municipality_count":len(counts),"packages":checked}
    print(version,"geometries",expected,"municipalities",len(counts),"packages",len(checked),flush=True)
(root/"map-quality.json").write_text(json.dumps(report,ensure_ascii=False),encoding="utf-8")
print("Map data validation passed",flush=True)
