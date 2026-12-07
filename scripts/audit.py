import csv, io, zipfile, urllib.request, collections, re
URL = "https://www.statistikdatabasen.scb.se/Resources/PX/bulk/ssd/sv/TAB6683_sv.zip"
with urllib.request.urlopen(URL, timeout=180) as response:
    payload = response.read()
with zipfile.ZipFile(io.BytesIO(payload)) as z:
    names = [n for n in z.namelist() if n.lower().endswith(".csv")]
    assert len(names) == 1, names
    raw = z.read(names[0])
for encoding in ("utf-8-sig", "cp1252"):
    try:
        data = raw.decode(encoding)
        break
    except UnicodeDecodeError:
        pass
dialect = csv.Sniffer().sniff(data[:16000], delimiters=";,\t")
reader = csv.reader(io.StringIO(data), dialect)
header = next(reader)
print("Encoding:", encoding, "Delimiter:", repr(dialect.delimiter))
print("Header:", header)
counts = [collections.Counter() for _ in header]
n = 0
for row in reader:
    if len(row) != len(header):
        raise ValueError(f"Unexpected row length at {n+2}")
    if n < 8:
        print("Example:", row)
    for c, v in zip(counts, row):
        c[v] += 1
    n += 1
print("Rows:", n)
for h,c in zip(header,counts):
    print(h, "distinct:", len(c), "examples:", c.most_common(20))
assert n > 1000
