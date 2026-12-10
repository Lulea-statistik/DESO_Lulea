"""Lossless transport for annual statistics; retain JSON reference files for tests."""
import gzip,hashlib,json,sys
from pathlib import Path
root=Path(sys.argv[1]); data=root/"data"
def read(name):return json.loads((data/name).read_text())
income=read("manifest.json")
standard=read("standard-manifest.json")
quartiles=read("quartiles-manifest.json")
groups={"income":[f"{y}-{s}.json" for y in income["years"] for s in income["sexes"]],"standard":[f"standard-{y}.json" for y in standard["years"]],"quartiles":[f"quartiles-{y}.json" for y in quartiles["years"]]}
report={}
for group,files in groups.items():
    raw_total=packed_total=0
    for name in files:
        path=data/name
        raw=path.read_bytes()
        encoded=gzip.compress(raw,compresslevel=9,mtime=0)
        dest=path.with_suffix(".bin")
        dest.write_bytes(encoded)
        assert gzip.decompress(dest.read_bytes())==raw,name
        report[name]={"group":group,"raw_bytes":len(raw),"gzip_bytes":len(encoded),"sha256":hashlib.sha256(raw).hexdigest()}
        raw_total+=len(raw);packed_total+=len(encoded)
    print("STAT COMPRESSION",group,json.dumps({"files":len(files),"raw_bytes":raw_total,"gzip_bytes":packed_total,"reduction_pct":100*(1-packed_total/raw_total)}),flush=True)
assert len(report)==sum(map(len,groups.values()))
(root/"statistics-compression-report.json").write_text(json.dumps(report,indent=2))
print("Verified exact annual statistic packages",len(report),flush=True)
