import gzip,hashlib,json,sys
from pathlib import Path
root=Path(sys.argv[1])
geo=root/"geo"
paths=sorted(geo.glob("deso-*.json"))+sorted((geo/"municipal").glob("deso-*.json"))
assert len(paths)==622,len(paths)
if "--prune" in sys.argv:
    for path in paths:
        assert gzip.decompress(path.with_suffix(".bin").read_bytes())==path.read_bytes(),path
    for path in paths:path.unlink()
    assert not list(geo.rglob("deso-*.json"))
    print("Published geometry packages: compressed only",len(list(geo.rglob("deso-*.bin"))),flush=True)
else:
    report={}
    for path in paths:
        raw=path.read_bytes()
        encoded=gzip.compress(raw,compresslevel=9,mtime=0)
        dest=path.with_suffix(".bin")
        dest.write_bytes(encoded)
        assert gzip.decompress(dest.read_bytes())==raw,path
        report[str(path.relative_to(geo))]={"raw_bytes":len(raw),"compressed_bytes":len(encoded),"sha256":hashlib.sha256(raw).hexdigest()}
    before=sum(v["raw_bytes"] for v in report.values())
    after=sum(v["compressed_bytes"] for v in report.values())
    print("Lossless geometry packages",len(report),"raw bytes",before,"compressed bytes",after,"reduction percent",round(100*(1-after/before),2),flush=True)
    for version in (2018,2025):
        for name in (f"municipal/deso-{version}-2580.json",f"deso-{version}-25.json"):
            print(name,report[name],flush=True)
    (root/"geometry-compression-report.json").write_text(json.dumps(report,separators=(",",":")),encoding="utf-8")
