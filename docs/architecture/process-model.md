# Water-process model

The physical model is specified by the
[master context](../../specs/00_PROJECT_MASTER_CONTEXT.md) and
[process graph](../../specs/03_physical_process_graph.yaml), and implemented in
the [HIL engine](../../src/hil_physics/swat_plant.py).

## Six treatment stages

| Stage | Controller | Modeled purpose |
|---|---|---|
| P1 | PLC1 | Raw-water inlet, storage, and transfer |
| P2 | PLC2 | Chemical dosing and transfer to the UF feed tank |
| P3 | PLC3 | Ultrafiltration, RO-feed transfer, and backwash trigger |
| P4 | PLC4 | Dechlorination and RO-feed supply |
| P5 | PLC5 | Reverse osmosis, permeate/concentrate split, and recirculation |
| P6 | PLC6 | Permeate recycle, UF backwash, and cleaning-tank withdrawal |

PLC7 represents the documented P7/SIS network role only. No independent safety
logic or tag map is supplied; this is not a validated safety system.

## Physics mode

The default time step is `1.0` second. Tank updates follow the specified
mass balance, converting flow in cubic metres per hour to litres per step
and bounding storage between zero and capacity. Pump and valve states gate
the documented transfers.

- Continuous tank levels are computed from stored volume and specified height.
- Chemical dosing consumes the specified tank volumes at equipment rates.
- RO uses the specified 55% permeate / 45% concentrate split.
- P1 and P3 transfers require the corresponding outlet valves.
- UF backwash requires `MV-301`; RO needs an open route on each output branch.

There are **no supplied chemistry or pressure equations**. Analyzer and pressure
readings therefore retain their current values in physics mode; the engine
does not calculate new chemical concentrations or membrane pressures.
CSV replay can provide those readings.

Feed not passed into RO, rejected output, and overflow are outside the modeled
storage network. No independent drain-valve flow is invented. This is a
simplified coursework process model, not a calibrated hydraulic model.

## Initial state and control

The [register map](../../specs/02_plc_register_map.json) defines the 68 initial
tag values. The [state store](../../src/hil_physics/state.py) initializes
volumes using these explicit simulation assumptions:

- Level-transmitter tanks use the specified initial reading and tank height.
- Chemical tanks start full.
- Switch-only tanks start at their specified high/low threshold, or halfway
  between those thresholds for a normal switch state.

Those volumes are assumptions, not measured iTrust starting volumes.
The persistent state starts in Auto mode with automatic control **not running**.
The API's `Start` command enables control; merely choosing Auto does not start it.

Only the supplied closed-loop interlocks are implemented. They include
hysteresis on tank levels, cross-PLC Modbus reads, and fail-closed/stopped
actions when a required peer measurement is unavailable. The UF high-pressure
trigger latches backwash; the specifications do not define its completion
sequence. Automatic control is not a complete plant operating procedure.

`Reset` stops equipment and clears the IDS flag and initial `FIT-502` HH latch.
It **does not reset tank volumes**. Restarting containers also retains the
named state volume; see [persistence](../operations/running.md#state-and-output).

## CSV replay and observations

CSV replay is an alternative to physics, not a second concurrent engine.
The bundled sample is **synthetic**, with 300 rows and all 68 mapped columns.
Real workbook exports may be partial; missing tags are reported and retain
their current values. See [dataset handling](../operations/datasets-and-captures.md).

HMI observations are stored separately from physical tags and tank volumes.
Alarms in the dashboard API are based on the observed readings, their initial
alarm state, and documented latches/thresholds. Always display data quality
alongside the value; a retained value after a failed poll is not a fresh reading.

For network fidelity, CIP support, and deployment caveats, read the
[architecture](overview.md) and [known limitations](../known-limitations.md).
