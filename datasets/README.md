# Sample data and provenance

[swat_sample_normal_and_attack.csv](swat_sample_normal_and_attack.csv) is a
deterministically generated **synthetic** 300-row fixture, not an iTrust
recording, a network capture, or an exact export of the June 2020 workbooks.

Its columns are `Timestamp`, all 68 `dataset_column` names from the
[register map](../specs/02_plc_register_map.json), and `Normal/Attack`.
The first 200 rows are labelled Normal; the last 100 are labelled Attack and
use the specified demonstration value for `LIT-101`. These labels are inputs,
not IDS decisions.

The sample is tracked so a fresh checkout can run without private datasets.
Original workbooks and raw source material are not distributed or required
for startup. Obtain any real iTrust data through its authorized access process,
respect its usage terms, and do not commit private inputs.

See [datasets and captures](../docs/operations/datasets-and-captures.md) for
regeneration, accepted CSV headers, and replay limitations.
