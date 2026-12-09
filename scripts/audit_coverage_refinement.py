"""Diagnostic comparison of coverage repair and conservative overview candidates."""
import gzip,json,sys,statistics
from pathlib import Path
from shapely import coverage_is_valid,coverage_invalid_edges,coverage_simplify,set_precision,union_all
from shapely.geometry import shape,mapping
from shapely.ops import transform
from shapely.strtree import STRtree
from pyproj import Transformer
geo=Path(sys.argv[1])/"geo"
out=Path("browser-results");out.mkdir(exist_ok=True)
manifest=json.loads((geo/"manifest.json").read_text())
forward=Transformer.from_crs(4326,3006,always_xy=True).transform
inverse=Transformer.from_crs(3006,4326,always_xy=True).transform
report={}
def write():
    (out/"coverage-refinement.json").write_text(json.dumps(report,indent=2))
def p95(values):
    a=sorted(values);i=.95*(len(a)-1);j=int(i)
    return a[j]+(a[min(j+1,len(a)-1)]-a[j])*(i-j)
def components(g):
    return len(g.geoms) if g.geom_type=="MultiPolygon" else 1
def check(gs,base,features,base_bytes,base_union):
    assert len(gs)==len(base)
    assert all(g.geom_type in ("Polygon","MultiPolygon") and g.is_valid and not g.is_empty and g.area>0 for g in gs)
    delta=[100*abs(g.area-o.area)/o.area for g,o in zip(gs,base)]
    symmetric=[100*g.symmetric_difference(o).area/o.area for g,o in zip(gs,base)]
    edges=coverage_invalid_edges(gs)
    tree=STRtree(gs);overlap=0.;pairs=0
    for i,g in enumerate(gs):
        for j in tree.query(g,predicate="intersects"):
            if j<=i:continue
            a=g.intersection(gs[j]).area
            if a>.01:overlap+=a;pairs+=1
    u=union_all(gs)
    projected=[transform(inverse,g) for g in gs]
    packed=gzip.compress(json.dumps({"type":"FeatureCollection","features":[{"type":"Feature","properties":f["properties"],"geometry":mapping(g)} for f,g in zip(features,projected)]},separators=(",",":")).encode(),compresslevel=9,mtime=0)
    return {"count":len(gs),"coverage_valid":bool(coverage_is_valid(gs)),"invalid_edge_areas":sum(not e.is_empty for e in edges),"invalid_edge_length_m":sum(e.length for e in edges),"area_error_p95_pct":p95(delta),"area_error_max_pct":max(delta),"shape_error_p95_pct":p95(symmetric),"shape_error_max_pct":max(symmetric),"component_changes":sum(components(g)!=components(o) for g,o in zip(gs,base)),"overlap_m2":overlap,"overlap_pairs":pairs,"lost_coverage_m2":base_union.difference(u).area,"added_coverage_m2":u.difference(base_union).area,"invalid_epsg4326":sum(not g.is_valid or g.is_empty for g in projected),"gzip_bytes":len(packed),"reduction_pct":100*(1-len(packed)/base_bytes)}
for version,expected in (("2018",5984),("2025",6160)):
    meta=manifest[version]
    assert meta["source_epsg"]==3006 and meta["geojson_epsg"]==4326
    features=[];base_bytes=0
    for county in meta["counties"]:
        path=geo/f"deso-{version}-{county}.json"
        features.extend(json.loads(path.read_text())["features"])
        base_bytes+=path.with_suffix(".bin").stat().st_size
    codes=[f["properties"]["desokod"] for f in features]
    assert len(set(codes))==len(codes)==expected
    base=[transform(forward,shape(f["geometry"])) for f in features]
    assert all(g.is_valid and not g.is_empty for g in base)
    base_union=union_all(base)
    edges=coverage_invalid_edges(base)
    bad=[{"code":c,"length_m":e.length} for c,e in zip(codes,edges) if not e.is_empty]
    report[version]={"baseline":{"coverage_valid":bool(coverage_is_valid(base)),"gzip_bytes":base_bytes,"invalid_edge_count":len(bad),"invalid_edge_length_m":sum(x["length_m"] for x in bad),"invalid_edges":sorted(bad,key=lambda x:-x["length_m"])},"candidates":[]}
    print("COVERAGE BASELINE",version,json.dumps({k:v for k,v in report[version]["baseline"].items() if k!="invalid_edges"}),flush=True)
    write()
    def attempt(label,fn):
        try:
            gs=fn()
            row={"candidate":label,**check(gs,base,features,base_bytes,base_union)}
        except Exception as exc:
            row={"candidate":label,"error":str(exc)}
        report[version]["candidates"].append(row);write()
        print("COVERAGE REFINEMENT",version,json.dumps(row),flush=True)
        return row
    if version=="2018":
        # Rounding is experimental. Do not repair or adopt any geometry silently.
        for grid in (.001,.01,.1,1):
            snapped=lambda grid=grid:[set_precision(g,grid,mode="valid_output") for g in base]
            result=attempt(f"precision grid {grid} m",snapped)
            if result.get("coverage_valid") and result.get("component_changes")==0:
                attempt(f"grid {grid} m + coverage 25 m",lambda:list(coverage_simplify(snapped(),25,simplify_boundary=False)))
    else:
        assert coverage_is_valid(base)
        for tolerance in (5,10,15,25):
            for boundary in (False,True):
                attempt(f"coverage {tolerance} m, simplify_boundary={boundary}",lambda:list(coverage_simplify(base,tolerance,simplify_boundary=boundary)))
assert len(report)==2
