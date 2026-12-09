from openpyxl import load_workbook
import sys
for path in sys.argv[1:]:
    print("SOURCE",path,flush=True)
    wb=load_workbook(path,read_only=True,data_only=True)
    for ws in wb:
        print("SHEET",ws.title,ws.max_row,ws.max_column,flush=True)
        for row in ws.iter_rows(min_row=1,max_row=min(ws.max_row,15),values_only=True):
            print(repr(row),flush=True)
        for row in ws.iter_rows(values_only=True):
            if any(str(v).strip() in ("2580","2582","Luleå","Boden") for v in row):
                print("LOCAL",repr(row),flush=True)
