import json, sys
from pathlib import Path
m = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
for year in ("2015","2016","2017","2018","2019","2020","2021","2022","2023"):
    assert m["audit"][year]["deso_with_values"] == 5984, year
assert m["audit"]["2024"]["deso_with_values"] == 6160
assert m["audit"]["2024"]["lulea_with_values"] == 48
print("Coverage matches published national totals and Boverket Lulea 2024; not a code-by-code register comparison.")
