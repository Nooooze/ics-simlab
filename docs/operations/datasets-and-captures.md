# Datasets and captures

This guide covers input provenance and offline fixtures. It does not define
new tag mappings or protocols; use the
[register map](../../specs/02_plc_register_map.json) and
[protocol contract](../../specs/04_protocol_contract.md).

## Bundled sample

[The tracked CSV](../../datasets/swat_sample_normal_and_attack.csv) contains
300 deterministic **synthetic** one-second rows, not a real iTrust recording
and not an exact header export from the source workbooks.

- Columns: `Timestamp`, the 68 mapped `dataset_column` names, `Normal/Attack`.
- Rows 1-200: Normal demonstration data.
- Rows 201-300: Attack-labelled demonstration data using the specified
  `LIT-101` example value.

The label is an input to replay; it does not mean an IDS detected an attack.
The repository does not distribute original iTrust workbooks or captures.
Obtain real data through authorized channels and comply with its usage terms.
Optional local CSV inputs belong in the gitignored `datasets/local/` directory,
not in commits or container images.

Regenerate the sample from the repository root after installing the
[Python requirements](../../requirements.txt):

```powershell
python -m src.hil_physics.sample_data --output datasets\swat_sample_normal_and_attack.csv
```

The [plant tests](../../tests/unit/test_plant.py) check its exact generated
content, 300-row count, labels, and 68-tag schema.

## CSV replay

Use the [Compose mode switch](running.md#choose-physics-or-csv-replay) for the
whole lab. For an isolated, bounded local check without changing the running
Compose state:

```powershell
python -m src.hil_physics.swat_plant --mode csv-replay --csv-file datasets\swat_sample_normal_and_attack.csv --db data\replay-check.sqlite3 --interval 1.0 --steps 2
```

The local database path is explicit so it does not accidentally start another
producer on the Compose volume. General CLI replay stops at end-of-file unless
`--loop` is supplied; the Compose Historian uses looping replay at 1 Hz.

The reader accepts canonical non-hyphenated tag columns and recognized
`.Pv`, `.Status`, and `.Alarm` suffixes from CSV workbook exports. Switch alarm
text `Active`/`Inactive` maps to the specified `2`/`1` states.
The input must be **CSV**, not an `.xlsx` workbook.

Partial files emit a warning identifying missing tags; those tags retain their
current values. Unrecognized columns do not manufacture new tags, and invalid
values/ambiguous tag mappings are rejected. Partial historical data must not
be described as a complete 68-tag recording.

## Offline synthetic PCAP generation

The [capture utility](../../src/tools/pcap_replayer.py) can generate a PLC1
request/response fixture without transmitting frames. With the lab running:

```powershell
docker compose exec -T attacker python -m src.tools.pcap_replayer --mode csv-to-pcap --csv-file /app/datasets/swat_sample_normal_and_attack.csv --out-pcap /app/verification/synthesized_swat.pcap
```

`/app/verification` maps to the host's ignored `verification/` directory.
The command above writes a file; it is not a traffic-injection workflow.
Alternatively run the same module locally, using Windows paths for input and
output files. The [supervisory tests](../../tests/unit/test_supervisory.py)
verify packet counts, timing, and reference payload sizes.

Only the **documented PLC1 CIP layout** is generated: a **54-byte request and
125-byte response** of TCP payload. This is not a full six-stage traffic trace,
and **no CIP write format exists** in the supplied specifications.

The utility also has raw-frame replay support, but transmitting captured frames
does **not** recreate a live established TCP session. It requires a suitable
interface and permissions in an authorized isolated lab; offline fixtures are
not proof that live replay works.

The attacker is **PCN-only** and has no access to the state volume or RIO.
Capture visibility is limited by the actual bridge/interface placement;
promiscuous mode alone does not guarantee visibility of every switched unicast
conversation. The **65 documented addresses are aliases on 10 containers**,
not separately captured devices. The optional Mininet wrapper remains
**untested in live Mininet**; see [known limitations](../known-limitations.md).
