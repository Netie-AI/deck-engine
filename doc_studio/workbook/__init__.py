"""doc_studio.workbook: a finished Excel workbook and its dashboard from one spec whose every figure is SQL.

    store.py    files or DMS tables -> one SQLite file on this computer (two-row headers, codes kept as text)
    onto.py     the ontology: what each table is, which columns are dimensions or measures, how tables join
    plan.py     one sentence -> understanding -> questions -> sheet plan -> SQL, step by step on studio/harness.py
    resolve.py  runs the SQL of a spec, pivots, evaluates every formula (calc.py) and proves it equals the SQL value
    book.py     the .xlsx: live formulas with cached values, native charts, inputs, an index and a parameter sheet
    dash.py     the same spec as one offline HTML dashboard
    verify.py   recalculates the finished file in LibreOffice when it is there and compares every formula cell

resolve, calc, book, dash and verify import nothing from the studio, so another tool can carry them as they are.
docs/WORKBOOK.md is the contract."""
