"""Project decks: a colleague drops the papers of a project (PO, SOW, BOQ, minutes, survey, plan) and gets the review deck.

papers   reads any file into rows with their place, says what kind of paper it is, finds the fields and tables of the kind
agree    one value per field: which paper wins, what conflicts, what is missing, what a reviewer would ask
deck     the deck from those facts: every figure is a cell of a paper, the same input gives the same deck; a model only improves it
teach    an old deck with its papers shows the order, the wording and which paper field goes where
refill   the old deck itself with the new project's values, and a check that nothing of the old project is left
share    what was learned, without values, goes back to the owner; many contributions make the next pack
simulate fictional projects with known answers, to measure all of the above

`kinds/<id>.json` is what a kind of deck contains (fields, tables, pages, checks and which paper wins). Everything stays in the
studio store on this computer. No model is needed; with one the reading and the wording get better.
"""
