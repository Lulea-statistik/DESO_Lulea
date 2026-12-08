import csv,json,sys
from pathlib import Path
from collections import defaultdict
import fiona
from shapely.geometry import shape,mapping
from shapely.ops import transform
from pyproj import CRS,Transformer
root=Path(sys.argv[1])
out=root/"geo";out.mkdir(exist_ok=True)
data=root/"data"
income=json.loads((data/"manifest.json").read_text())
standard=json.loads((data/"standard-manifest.json").read_text())
report={}
codes_by_version={}
for version in (2018,2025):
    groups=defaultdict(list);codes=set()
    with fiona.open(f"deso-{version}.gpkg",layer=f"DeSO_{version}") as src:
        crs=CRS.from_user_input(src.crs_wkt or src.crs)
        assert crs.to_epsg()==3006,crs
        tr=Transformer.from_crs(crs,4326,always_xy=True)
        for f in src:
            code=str(f.properties["desokod"])
            assert code not in codes,code
            codes.add(code)
            g=shape(f.geometry)
            assert g.is_valid and not g.is_empty and g.geom_type in ("Polygon","MultiPolygon"),code
            projected=transform(tr.transform,g)
            assert projected.is_valid and not projected.is_empty,code
            groups[code[:2]].append({"type":"Feature","properties":{"desokod":code},"geometry":mapping(projected)})
    assert len(codes)==(5984 if version==2018 else 6160)
    names=json.loads((data/f"names-{version}.json").read_text())
    assert set(names)==codes,(version,sorted(codes-set(names)),sorted(set(names)-codes))
    codes_by_version[version]=codes
    for county,features in groups.items():
        (out/f"deso-{version}-{county}.json").write_text(json.dumps({"type":"FeatureCollection","features":features},separators=(",",":")),encoding="utf-8")
    report[str(version)]={"source_epsg":3006,"geojson_epsg":4326,"count":len(codes),"counties":sorted(groups),"years":{}}
for year in income["years"]:
    version=2025 if int(year)>=2024 else 2018
    codes=codes_by_version[version]
    yearly={}
    for sex in income["sexes"]:
        with (data/f"{year}-{sex}.csv").open(encoding="utf-8",newline="") as f:
            present={r["region"] for r in csv.DictReader(f)}
        assert present<=codes,(year,sex,sorted(present-codes))
        yearly[sex]={"matched":len(present),"geometry_without_data":len(codes-present)}
    if year in standard["years"]:
        present=set(json.loads((data/f"standard-{year}.json").read_text()))
        assert present<=codes,(year,"standard",sorted(present-codes))
        yearly["standard"]={"matched":len(present),"geometry_without_data":len(codes-present)}
    report[str(version)]["years"][year]=yearly
    print(year,yearly,flush=True)
(out/"manifest.json").write_text(json.dumps(report,ensure_ascii=False),encoding="utf-8")
print("GeoJSON bytes",sum(p.stat().st_size for p in out.glob("*.json")),flush=True)
