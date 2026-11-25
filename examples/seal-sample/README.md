# seal-sample

A small sealbook written by the sibling tool `seal` (its code at commit `d855c3f`), with made-up calls,
used by `test_sample_sealbook_written_by_seal` to check that `agent-cal import --seal` reads seal's real
on-disk format. `seal` is not public yet; until it is, this folder is the only way to check that claim.

It holds four public predictions resolved by hand, one public prediction left unresolved, one rule, and
the seal of one hidden prediction (its text was removed from this copy, as `seal` keeps hidden text out of
public files). Importing it brings in the four resolved predictions only.

`make_seal_sample.py` is the script that wrote it: `python3 make_seal_sample.py PATH/TO/seal OUTPUT_DIR`.
