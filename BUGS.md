# Bugs

One line per bug found outside the task in hand. Rule: Netie `docs/decisions/DR-0005-log-bugs-then-fix-the-cause.md`.
Format: `- YYYY-MM-DD | open or fixed | cause-slug | what happens | where`. Three open lines with one cause means one fix at the root.
No security holes, keys or customer data here.

- 2026-12-28 | fixed | house-preview-timeout | house _onto refused a good page when leftover preview time ran out | hand._onto
- 2026-12-28 | fixed | call-no-cap | one remaining complete() could still take the whole leftover budget | provider.timeout
- 2026-12-28 | fixed | preview-timeout-ok | timed-out preview rebuilt as ok true fails 0 and ranked clean | pagewise.finish
- 2026-12-28 | fixed | provider-no-deadline | one model call ran 176s and ate the 180s budget | provider.timeout
- 2026-12-28 | fixed | proof-small-zero | 0 and filler chart cells passed as small numbers | Proof.ok
- 2026-12-28 | fixed | prove-keeps-title | unproved title fell back to unproved message and stayed | pagewise.prove
- 2026-12-28 | fixed | date-needs-year | real dates without a year were treated as invented figures | deck_like._date_keys
- 2026-12-28 | fixed | prose-ungrounded | figure-free invented claims passed Proof.ok | Proof.ok
- 2026-12-28 | fixed | mix-ferry-words | mixed units used a ferry word list instead of the units | hand._mix
