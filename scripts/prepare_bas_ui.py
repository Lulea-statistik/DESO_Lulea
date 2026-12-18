"""Extract compact browser-facing BAS availability and annual official-rate files."""
import json
import sys
from pathlib import Path
from build_education import dump

def prepare(root):
    manifest=json.loads((root/"bas-manifest.json").read_text())
    reconciliation=json.loads((root/"bas-reconciliation.json").read_text())
    rates=json.loads((root/"bas-reference-rates.json").read_text())
    years=manifest["years"]
    assert set(years)==set(reconciliation["years"])==set(rates["years"])
    availability={}
    for year in years:
        availability[year]=reconciliation["years"][year]["availability"]
        # The API audit already checks all ratios and the source report SHA256.
        # Retain only direct official rates, not diagnostic calculations, in the browser payload.
        source=rates["years"][year]
        rows={k:[[v[0]] for v in row] for k,row in source["regions"].items()}
        assert len(rows)==312
        assert all(len(row)==len(source["columns"]) for row in rows.values())
        dump(root/f"bas-rates-{year}.json",{"columns":source["columns"],"regions":rows})
    (root/"bas-ui.json").write_text(json.dumps({"years":years,"availability":availability},ensure_ascii=False,separators=(",",":")))
    print("BAS UI prepared:",len(years),"annual official rate files",flush=True)

if __name__=="__main__":
    prepare(Path(sys.argv[1]))

