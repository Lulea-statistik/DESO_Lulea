import csv,json,sys
from pathlib import Path
from collections import defaultdict
import fiona
from shapely.geometry import shape,mapping,MultiPolygon
from shapely.validation import explain_validity
from shapely import make_valid, segmentize, transform
from pyproj import CRS,Transformer
root=Path(sys.argv[1])
out=root/"geo";out.mkdir(exist_ok=True)
data=root/"data"
income=json.loads((data/"manifest.json").read_text())
standard=json.loads((data/"standard-manifest.json").read_text())
report={}
municipal_out=out/"municipal";municipal_out.mkdir(exist_ok=True)
codes_by_version={}
for version in (2018,2025):
    groups=defaultdict(list);codes=set();repairs=[]
    with fiona.open(f"deso-{version}.gpkg",layer=f"DeSO_{version}") as src:
        crs=CRS.from_user_input(src.crs_wkt or src.crs)
        assert crs.to_epsg()==3006,crs
        tr=Transformer.from_crs(crs,4326,always_xy=True)
        back=Transformer.from_crs(4326,crs,always_xy=True)
        for f in src:
            code=str(f.properties["desokod"])
            assert code not in codes,code
            codes.add(code)
            g=shape(f.geometry)
            assert g.is_valid and not g.is_empty and g.geom_type in ("Polygon","MultiPolygon"),code
            projected=transform(g,tr.transform,interleaved=False)
            if not projected.is_valid:
                reason=explain_validity(projected)
                # Densify in the verified metric CRS before nonlinear projection.
                # This preserves the source straight edges while reducing chord error.
                original_projected=projected
                for step in (100,25,5):
                    projected=transform(segmentize(g,step),tr.transform,interleaved=False)
                    if projected.is_valid:
                        break
                fixed=projected if projected.is_valid else make_valid(projected)
                def polygons(geom):
                    if geom.geom_type=="Polygon":
                        yield geom
                    elif geom.geom_type in ("MultiPolygon","GeometryCollection"):
                        for part in geom.geoms:
                            yield from polygons(part)
                parts=list(polygons(fixed))
                assert parts,(code,reason,fixed.geom_type)
                candidate=parts[0] if len(parts)==1 else MultiPolygon(parts)
                assert candidate.is_valid and not candidate.is_empty,(code,reason)
                restored=transform(candidate,back.transform,interleaved=False)
                assert restored.is_valid,(code,"invalid roundtrip")
                area_delta=abs(restored.area-g.area)/g.area
                symmetric_delta=g.symmetric_difference(restored).area/g.area
                entry={"code":code,"reason":reason,"densification_step_m":step,"before_type":original_projected.geom_type,"after_type":candidate.geom_type,"relative_area_delta":area_delta,"relative_symmetric_difference":symmetric_delta}
                print("Projection repair",version,entry,flush=True)
                assert area_delta<=1e-6 and symmetric_delta<=1e-6,entry
                repairs.append(entry)
                projected=candidate
            assert projected.is_valid and not projected.is_empty,code
            groups[code[:2]].append({"type":"Feature","properties":{"desokod":code},"geometry":mapping(projected)})
    assert len(codes)==(5984 if version==2018 else 6160)
    names=json.loads((data/f"names-{version}.json").read_text())
    assert set(names)==codes,(version,sorted(codes-set(names)),sorted(set(names)-codes))
    codes_by_version[version]=codes
    for county,features in groups.items():
        (out/f"deso-{version}-{county}.json").write_text(json.dumps({"type":"FeatureCollection","features":features},separators=(",",":")),encoding="utf-8")
    municipal_sizes={}
    for county,features in groups.items():
        by_municipality=defaultdict(list)
        # Compare the actual published JSON representations, not tuples against lists.
        published=json.loads((out/f"deso-{version}-{county}.json").read_text(encoding="utf-8"))
        for feature in published["features"]:
            by_municipality[feature["properties"]["desokod"][:4]].append(feature)
        for code,items in by_municipality.items():
            dest=municipal_out/f"deso-{version}-{code}.json"
            dest.write_text(json.dumps({"type":"FeatureCollection","features":items},separators=(",",":")),encoding="utf-8")
            assert json.loads(dest.read_text(encoding="utf-8"))=={"type":"FeatureCollection","features":items},(version,code,"municipality differs from county JSON")
            municipal_sizes[code]={"bytes":dest.stat().st_size,"features":len(items)}
    assert len(municipal_sizes)==290
    assert sum(v["features"] for v in municipal_sizes.values())==len(codes)
    print("Municipal geometry Lulea",version,municipal_sizes["2580"],"county bytes",(out/f"deso-{version}-25.json").stat().st_size,flush=True)
    report[str(version)]={"municipal":municipal_sizes,"source_epsg":3006,"geojson_epsg":4326,"count":len(codes),"counties":sorted(groups),"years":{},"projection_repairs":repairs}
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
