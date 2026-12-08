import json,re
from collections import Counter
import fiona
from pyproj import CRS,Transformer
from shapely.geometry import shape
from shapely.ops import transform
report={}
for version in (2018,2025):
    path=f"deso-{version}.gpkg"
    layers=fiona.listlayers(path)
    print(version,"layers",layers,flush=True)
    candidates=[]
    for layer in layers:
        with fiona.open(path,layer=layer) as src:
            print(layer,src.schema,src.crs_wkt,flush=True)
            if "Polygon" in src.schema["geometry"]: candidates.append(layer)
    assert len(candidates)==1,candidates
    with fiona.open(path,layer=candidates[0]) as src:
        crs=CRS.from_user_input(src.crs_wkt or src.crs)
        epsg=crs.to_epsg()
        assert epsg is not None,"Unresolved source CRS"
        tr=Transformer.from_crs(crs,4326,always_xy=True)
        codes=set();invalid=[];types=Counter();fields=Counter();bounds=[180,90,-180,-90]
        for feature in src:
            props=dict(feature.properties)
            matches=[(k,str(v)) for k,v in props.items() if re.fullmatch(r"[0-9]{4}[ABC][0-9]{4}",str(v))]
            assert len({v for k,v in matches})==1,props
            code=matches[0][1]
            assert code not in codes,code
            codes.add(code);fields.update(k for k,v in matches)
            geom=shape(feature.geometry)
            assert not geom.is_empty and geom.geom_type in ("Polygon","MultiPolygon"),code
            types[geom.geom_type]+=1
            if not geom.is_valid:invalid.append(code)
            g=transform(tr.transform,geom)
            x0,y0,x1,y1=g.bounds
            assert -180<=x0<=x1<=180 and -90<=y0<=y1<=90,code
            bounds=[min(bounds[0],x0),min(bounds[1],y0),max(bounds[2],x1),max(bounds[3],y1)]
        local=sorted(c for c in codes if c.startswith("2580"))
        result={"layer":candidates[0],"source_epsg":epsg,"target_epsg":4326,"bounds_4326":bounds,"count":len(codes),"lulea_count":len(local),"lulea_codes":local,"code_fields":dict(fields),"geometry_types":dict(types),"invalid_codes":invalid,"codes":sorted(codes)}
        report[str(version)]=result
        print({k:v for k,v in result.items() if k!="codes"},flush=True)
        assert len(codes)==(5984 if version==2018 else 6160)
        assert len(local)==(46 if version==2018 else 48)
with open("geodata-audit.json","w",encoding="utf-8") as f:json.dump(report,f,ensure_ascii=False)
