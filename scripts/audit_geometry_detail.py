"""Diagnostic only: compare metric simplification with verified full-resolution polygons."""
import gzip,json,sys,math,statistics
from pathlib import Path
from shapely import coverage_is_valid,coverage_simplify,coverage_invalid_edges,union_all
from shapely.geometry import shape,mapping
from shapely.ops import transform
from shapely.strtree import STRtree
from pyproj import CRS,Transformer
root=Path(sys.argv[1]);geo=root/"geo"
out=Path("browser-results");out.mkdir(exist_ok=True)
manifest=json.loads((geo/"manifest.json").read_text())
forward=Transformer.from_crs(4326,3006,always_xy=True).transform
inverse=Transformer.from_crs(3006,4326,always_xy=True).transform
def encode(features):
    return gzip.compress(json.dumps({"type":"FeatureCollection","features":features},separators=(",",":")).encode(),compresslevel=9,mtime=0)
def percentile(values,p):
    a=sorted(values);i=(len(a)-1)*p;j=int(i)
    return a[j]+(a[min(j+1,len(a)-1)]-a[j])*(i-j)
def parts(g):
    return len(g.geoms) if g.geom_type=="MultiPolygon" else 1
def topology(gs):
    tree=STRtree(gs)
    overlap=0.;pairs=0
    for i,g in enumerate(gs):
        for j in tree.query(g,predicate="intersects"):
            if j<=i:continue
            area=g.intersection(gs[j]).area
            if area>0.01:overlap+=area;pairs+=1
    return {"overlap_m2":overlap,"overlap_pairs":pairs}
report={}
for version,expected in (("2018",5984),("2025",6160)):
    info=manifest[version]
    assert info["source_epsg"]==3006 and info["geojson_epsg"]==4326
    features=[];original_bytes=0
    for county in info["counties"]:
        path=geo/f"deso-{version}-{county}.json"
        features+=json.loads(path.read_text())["features"]
        original_bytes+=path.with_suffix(".bin").stat().st_size
    codes=[f["properties"]["desokod"] for f in features]
    assert len(set(codes))==len(codes)==expected
    originals=[transform(forward,shape(f["geometry"])) for f in features]
    assert all(g.is_valid and not g.is_empty and g.area>0 for g in originals)
    base_union=union_all(originals)
    base_topology=topology(originals)
    coverage_ok=bool(coverage_is_valid(originals))
    baseline={"count":expected,"gzip_bytes":original_bytes,"union_area_m2":base_union.area,"coverage_valid":coverage_ok,**base_topology}
    results=[]
    for tolerance in (25,50,100,200):
        # Shared-edge simplification is permitted only for an initially valid coverage.
        # Independent simplification is a diagnostic fallback, not an approved map.
        method="coverage" if coverage_ok else "independent"
        try:
            candidates=list(coverage_simplify(originals,tolerance)) if coverage_ok else [g.simplify(tolerance,preserve_topology=True) for g in originals]
            invalid=[code for code,g in zip(codes,candidates) if not g.is_valid or g.is_empty or g.geom_type not in ("Polygon","MultiPolygon")]
            if invalid:raise ValueError(f"{len(invalid)} invalid polygons")
            area_errors=[abs(g.area-o.area)/o.area*100 for g,o in zip(candidates,originals)]
            shape_errors=[g.symmetric_difference(o).area/o.area*100 for g,o in zip(candidates,originals)]
            component_changes=sum(parts(g)!=parts(o) for g,o in zip(candidates,originals))
            union=union_all(candidates)
            gaps=base_union.difference(union).area
            expansion=union.difference(base_union).area
            topo=topology(candidates)
            projected=[transform(inverse,g) for g in candidates]
            invalid_wgs=sum(not g.is_valid or g.is_empty for g in projected)
            encoded=encode([{"type":"Feature","properties":f["properties"],"geometry":mapping(g)} for f,g in zip(features,projected)])
            row={"tolerance_m":tolerance,"method":method,"count":len(candidates),"gzip_bytes":len(encoded),"reduction_pct":100*(1-len(encoded)/original_bytes),"area_error_median_pct":statistics.median(area_errors),"area_error_p95_pct":percentile(area_errors,.95),"area_error_max_pct":max(area_errors),"shape_error_p95_pct":percentile(shape_errors,.95),"shape_error_max_pct":max(shape_errors),"component_changes":component_changes,"lost_coverage_m2":gaps,"added_coverage_m2":expansion,"invalid_epsg4326":invalid_wgs,"coverage_valid":bool(coverage_is_valid(candidates)),**topo}
            row["worst_area_codes"]=[{"code":codes[i],"error_pct":area_errors[i]} for i in sorted(range(len(codes)),key=lambda i:area_errors[i],reverse=True)[:5]]
            # No automatic adoption: a separate decision is required.
        except Exception as exc:
            row={"tolerance_m":tolerance,"method":method,"error":str(exc)}
        results.append(row)
        print("DETAIL AUDIT",version,json.dumps(row),flush=True)
        report[version]={"baseline":baseline,"candidates":results}
        (out/"geometry-detail-audit.json").write_text(json.dumps(report,indent=2))
    print("DETAIL BASELINE",version,json.dumps(baseline),flush=True)
assert len(report)==2
