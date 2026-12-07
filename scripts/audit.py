import csv
import io
import zipfile
import collections
import sys
import time

path = sys.argv[1]
with zipfile.ZipFile(path) as z:
    names = [n for n in z.namelist() if n.lower().endswith(".csv")]
    print("Archive entries:", z.namelist(), flush=True)
    assert len(names) == 1, names
    name = names[0]
    print("Uncompressed bytes:", z.getinfo(name).file_size, flush=True)
    with z.open(name) as f:
        sample = f.read(65536)
    import codecs
    try:
        preview = codecs.getincrementaldecoder("utf-8-sig")().decode(sample, final=False)
        encoding = "utf-8-sig"
    except UnicodeDecodeError:
        encoding = "cp1252"
        preview = sample.decode(encoding)
    complete = preview.rsplit("\n", 1)[0]
    dialect = csv.Sniffer().sniff(complete, delimiters=";,\t")
    print("Encoding:", encoding, "Delimiter:", repr(dialect.delimiter), flush=True)
    with z.open(name) as f, io.TextIOWrapper(f, encoding=encoding, newline="") as stream:
        reader = csv.reader(stream, dialect)
        header = next(reader)
        print("Header:", header, flush=True)
        counts = [collections.Counter() for _ in header]
        capped = [False] * len(header)
        n = 0
        start = time.monotonic()
        for row in reader:
            if len(row) != len(header):
                raise ValueError(f"Unexpected row length at {reader.line_num}")
            if n < 8:
                print("Example:", row, flush=True)
            for i, (c, v) in enumerate(zip(counts, row)):
                if v in c or len(c) < 20000:
                    c[v] += 1
                else:
                    capped[i] = True
            n += 1
            if n % 250000 == 0:
                print(f"Processed {n:,} rows in {time.monotonic()-start:.1f} seconds", flush=True)
        print("Rows:", n, flush=True)
        for h, c, cap in zip(header, counts, capped):
            print(h, "distinct (at least):" if cap else "distinct:", len(c),
                  "tracked examples:", c.most_common(20), flush=True)
        assert n > 1000
