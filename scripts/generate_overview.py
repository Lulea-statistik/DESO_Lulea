"""Generate an optional 2025 national overview, without changing original packages."""
import gzip,json,sys
from pathlib import Path
from shapely import coverage_is_valid,coverage_simplify,union_all
from shapely.geometry import shape,mapping
from shapely.ops import transform
from pyproj import Transformer
geo=Path(sys.argv[1])/"geo"
meta=json.loads((geo/"manifest.json").read_text())["2025"]
assert meta["source_epsg"]==3006 and meta["geojson_epsg"]==4326
dest=geo/"overview";dest.mkdir(exist_ok=True)
target=dest/"sweden-2025.bin"
target.unlink(missing_ok=True)
features=[];county_bounds={}
for county in meta["counties"]:
    group=json.loads((geo/f"deso-2025-{county}.json").read_text())["features"]
    bounds=[shape(f["geometry"]).bounds for f in group]
    county_bounds[county]=[min(b[0] for b in bounds),min(b[1] for b in bounds),max(b[2] for b in bounds),max(b[3] for b in bounds)]
    features.extend(group)
assert len(features)==len({f["properties"]["desokod"] for f in features})==6160
forward=Transformer.from_crs(4326,3006,always_xy=True).transform
inverse=Transformer.from_crs(3006,4326,always_xy=True).transform
base=[transform(forward,shape(f["geometry"])) for f in features]
assert all(g.is_valid and not g.is_empty for g in base) and coverage_is_valid(base)
overview=list(coverage_simplify(base,25,simplify_boundary=False))
assert coverage_is_valid(overview)
def components(g):return len(g.geoms) if g.geom_type=="MultiPolygon" else 1
assert all(g.is_valid and not g.is_empty and g.geom_type in ("Polygon","MultiPolygon") and components(g)==components(o) for g,o in zip(overview,base))
assert union_all(base).symmetric_difference(union_all(overview)).area<.01
area_error=max(abs(g.area-o.area)/o.area*100 for g,o in zip(overview,base))
shape_error=max(g.symmetric_difference(o).area/o.area*100 for g,o in zip(overview,base))
assert area_error<=3 and shape_error<=6,(area_error,shape_error)
projected=[transform(inverse,g) for g in overview]
assert all(g.is_valid and not g.is_empty for g in projected)
encoded=gzip.compress(json.dumps({"type":"FeatureCollection","features":[{"type":"Feature","properties":f["properties"],"geometry":mapping(g)} for f,g in zip(features,projected)]},separators=(",",":")).encode(),compresslevel=9,mtime=0)
target.write_bytes(encoded)
report={"county_bounds":county_bounds,"count":6160,"source_epsg":3006,"geojson_epsg":4326,"tolerance_m":25,"boundary_simplified":False,"max_area_error_pct":area_error,"max_shape_error_pct":shape_error,"gzip_bytes":len(encoded)}
(dest/"quality.json").write_text(json.dumps(report,indent=2))
print("Verified national overview",json.dumps(report),flush=True)
