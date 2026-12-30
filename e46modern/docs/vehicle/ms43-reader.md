# MS43 reader and workshop card

The reader targets MS43 basic part number 7511570. Treat each decoded field as
provisional. A valid checksum establishes frame integrity. It cannot confirm
the meaning of the bytes.

## At home

Complete [setup](../../../README.md) in WSL and Windows. Use PowerShell 7
on Windows for the reader. These variables point to the installed interpreter
and WSL checkout. The final command only prints help.

~~~powershell
$base = "$env:LOCALAPPDATA\e46modern"
$py = "$base\runtime\cpython-3.14.10-windows-x86_64-none\python.exe"
$env:PYTHONPATH = "$base\pylib"
$t = (Get-Content -Raw "$base\dashboard\tools.txt").Trim()
& $py "$t\e46_ms43.py" --help
~~~

The [first contact](first-contact-checklist.md) is a separate human-only
procedure. Never use another vehicle's logs. To check a local record offline,
run `& $py "$t\e46_ms43.py" saved` in that same PowerShell window.

## Offline baseline

Run `& $py "$t\e46_baseline.py"` in PowerShell.
This offline report takes no arguments and writes no files. Keep the output private.

The report validates the latest first-contact attempt and looks for later
records under `%LOCALAPPDATA%\e46modern\sessions`. A new first contact
starts a new reporting period. A failed one blocks the report. The latest
attempt for each mode wins, even if it failed. Missing or incomplete reads
stay unknown. A recorded zero applies only to the fault memory sampled.
For an incomplete shadow read, a recorded frame length incompatible with
the expected format is reported separately when the step metadata checks
out. The report still exits 1. No count can be recovered from length alone.

### Swedish workshop CSV

Run `& $py "$t\e46_workshop.py"` in PowerShell to create a private report offline.
Each run creates a new UTF-8 CSV in `%LOCALAPPDATA%\e46modern\workshop\reports`
with Swedish labels, semicolons and decimal commas. The filename uses the
export time. Each dated row shows the UTC start of the corresponding attempt.
Never upload this report. Session records and earlier exports stay unchanged.

The report selects the latest attempt per mode since the latest first
contact. Save one before a new first contact to preserve the earlier view.
It can cover more than one visit. Use the timestamps to distinguish readings
from before and after maintenance. **Resultat okänt** means the attempt did
not complete. **Ej avläst** means no attempt was found in the period.
Only a completed fault read can report zero entries.

Exit 0 means the baseline was complete. Exit 1 can mean an incomplete CSV
was created, or no usable first contact was found. Check for the filename.
Exit 2 indicates a validation, usage or export failure. The export accepts
no paths and omits vehicle identifiers, raw replies, free text and saved
error strings.

### Battery voltage

For a fresh sample the human follows the [engine-off check](#first-workshop-test-human-only).
After the reader closes the port it displays DME supply and Terminal 15
from the initial ENGINE reply. This adds no requests. The existing 12–15 V
stop applies to DME supply. A value within the limits cannot guarantee
enough charge to start the car. Keep the existing power precautions.

For **saved readings only**, run
`& $py "$t\e46_baseline.py" --battery`. The time is the attempt start in UTC,
which can precede the reading while the operator confirms the prompt.
This command never opens a port or writes a session.

The report uses the latest MS43 attempt since the last validated first
contact. It checks matching IDENT and the recorded ENGINE step separately.
An incomplete attempt can still show the initial sample, for example if
shadow decoding later failed. A missing or unsuitable latest sample is
never replaced with an older one. Version 0.1.0 lacks Terminal 15.

The supply change is latest minus previous across the last two attempts,
even across modes, only for non-overlapping engine-off readings within the
reader limits on the same UTC day. Loads and battery support may differ.
Neither the readings nor the change measure charge percentage or capacity.
Exit 0 indicates a completed attempt and available sample, 1 indicates an
incomplete attempt or no usable sample, and 2 indicates a validation or
usage error. A failed mode remains failed even if its voltage is shown.

### Comparing stored faults after a workshop visit

Before a new first contact, review the earlier baseline report privately and
note its UTC time and stored codes. A new first contact resets the reporting
period. Compare across periods manually using the original private reports.
Keep the required identification checks in place.

Within one period, the report compares the last two `faults` attempts.
Both must pass the same checks, including matching the saved IDENT, and
the previous attempt must end before the latest one starts. Other modes
do not interrupt this sequence. A failed stored read blocks the comparison.
The report never searches further back for a better result. If the preceding
record loads but fails the comparison checks, the current result and exit
status stand on their own.

**Both**, **Previous only** and **Latest only** list unique BMW codes in
decimal and hexadecimal. The latest row still counts entries, including
duplicates. A code in both reads could have remained stored between them.
A code absent from the latest read does not prove a repair. Note any
intervening workshop clearing separately. Shadow memory is independent.

Version 0.3.0 records provisional operating hours from the existing
nine-byte stored fault header, even with no stored codes. The
[public field description](https://github.com/emdzej/ms43-wiki/blob/aaa1cb20855594ac24f6c693a78a776ee114900c/docs/communication/fault-codes.md)
gives bytes 4–5 at last clear and 6–7 at read time, big-endian in tenths
of an hour. Confirm these meanings independently. Withhold the difference
at zero or full scale, or if the counter decreases. Equal non-boundary
values give zero difference at this resolution. This cannot date a fault,
prove a reset or measure time since the fault occurred. Older records lack
the counters.

### Fault details

Version 0.4.0 keeps the rest of each ten-byte fault entry that the reader
already receives. No request was added or changed. The offsets are provisional
and have only been tested with synthetic replies.

| Entry byte | Field |
|---|---|
| 0 | BMW code |
| 1 | Fault type bits |
| 2 | Frequency |
| 3 | Logistic counter |
| 4–7 | Four condition values recorded with the fault |
| 8–9 | Operating hours recorded with the fault, big-endian in tenths of an hour |

The [MS43 job list](https://github.com/emdzej/ms43-wiki/blob/aaa1cb20855594ac24f6c693a78a776ee114900c/docs/communication/fault-codes.md)
names these results without their positions. The positions come from the
[sibling MS42 analysis](https://github.com/emdzej/ms42-wiki/blob/main/research/2026-11-30/comms/MS420DS0.scale.json),
which has the same field names and ten-byte step. The same author maintains both.

The recorded hours test this layout. The baseline and Swedish CSV only show
the provisional operating time between the entry and the read when both
header counters pass the checks above and the entry falls within that interval,
including either endpoint. Otherwise the time is unverified. This measures
engine operating hours, not elapsed calendar time. One consistent value
supports the layout without proving it. The
sources do not say whether the hours mark the first or the latest occurrence.

The baseline and CSV use the [public MS43 condition table and scales](https://github.com/emdzej/ms43-wiki/blob/aaa1cb20855594ac24f6c693a78a776ee114900c/docs/communication/fault-codes.md#environment-conditions-fumwelttexte)
for the following provisional fields. The recorded conditions belong to the
preceding code, even when two codes refer to different banks. These are
separate from the initial ENGINE sample. Unmapped codes retain their four
condition bytes privately. Older records without these bytes cannot supply them.

| BMW codes | Recorded fields in entry order |
|---|---|
| 18, 65, 83 | RPM, engine state (meaning unknown), oil temperature, supply |
| 19, 21 | Supply, engine state, oil temperature, intake temperature |
| 38 | RPM, coolant, intake temperature, supply |
| 103, 104 | Raw and reference angle for intake or exhaust cam, RPM, oil temperature |
| 105, 106 | RPM, oil temperature, actual and target angle for intake or exhaust cam |
| 168 | RPM, air mass per stroke, coolant at outlet, coolant |
| 202, 203 | RPM, coolant, pre-cat sensor resistance and voltage |
| 204 | RPM, throttle, idle valve, air mass per stroke |
| 211 | Air flow in kg/h, RPM, pedal angle, idle valve |
| 227, 228 | RPM, air mass per stroke, coolant, LAM_MV |
| 235, 236 | Pre-cat minimum and maximum voltage, CAT_DIAG, VLS cycle ratio |
| 238–243 | Coolant, N_32_TOL, MAF_TOL, MAF_BOL for cylinders 1–6 respectively |
| 244 | RPM, air mass per stroke, coolant, supply |

Cam angles use crankshaft degrees. The pre-cat fields use the documented
0.005 V step. The ratio uses 0.0039 per step as published. Extra displayed
decimals distinguish adjacent samples without establishing sensor accuracy.
Do not infer a diagnosis from a field label or a single stored condition.

### Offline shadow analysis

The [second public implementation](https://github.com/tooming/garagediag/blob/1f824bc0d9b53ad9a28886e04cc6490a069d5771/reference_ms43_ds2_commands.ts#L176-L189)
agrees on the shadow request but does not establish a matching reply
layout. Version 0.3.0 distinguishes a missing prefix, unsupported length,
count mismatch and invalid location in that order.

Since 0.4.0 a rejected shadow payload is kept as hex in the private session
record. Version 0.4.0 also printed it to the terminal. Use 0.4.2 for new reads.
An incomplete shadow read now prints a limited summary, even if saving fails.
The offline reports check the saved payload against the same parser before
reporting the failure reason. A disagreement leaves the result unknown.
Never share the raw reply or repeat a rejected shadow read.

With the reader paths set, use
`& $py "$t\e46_baseline.py" --shadow-layout`. This offline command takes the
latest shadow attempt since IDENT. It never requests a port or writes a file.

From 0.4.2 the reader keeps the received XOR check byte with a rejected
payload. The report checks IDENT, ordered steps, engine-off conditions,
frame length, check byte and the original rejection reason. The check byte
can reveal some accidental changes. It cannot authenticate a record.
Earlier files lack the check byte and skip the alternative format checks.

For a verified rejection due to unsupported length only, the report tests
three hypotheses with the first byte as a hypothetical count. Header sizes
include that byte. The header and entry sizes in bytes are (1, 11), (6, 10)
and (2, 9). These are competing arithmetic explanations of the observed length.
More than one may fit. Length and the fit result can imply a hypothetical
prefix value. Keep the output private. No entry, count or fault status is
accepted from this test. Only independent evidence could justify a decoder
change. The normal baseline and CSV omit hypotheses.

Exit 0 means an accepted provisional layout. Exit 1 covers missing or
unresolved results including every hypothetical fit. Exit 2 indicates
a usage or record validation error.

### Reading the report

| Row | What the report shows |
|---|---|
| IDENT | Basic part number from the validated first contact |
| check | Recorded supply voltage, RPM and speed |
| software | Program and calibration versions from the same completed read |
| assembly | Unconfirmed ZUSB candidate and software number from the same referenced UIF slot |
| faults and shadow | Separate counts, provisional BMW codes in decimal and hex, and checks to corroborate them |
| snapshot (optional) | VANOS angles, bank adaptations and the initial lambda integrators |
| idle (optional) | Switch flags with unconfirmed polarity and signed idle adaptations |
| oxygen (optional) | Four sequential ADC voltages in PRE1, PRE2, POST1, POST2 order |
| ron (optional) | [Knock adaptation factor](#ron-factor) and difference from the preceding valid consecutive RON attempt |

Version 0.2.0 adds nine provisional channels from the existing 45-byte
ENGINE reply. Check, ron and snapshot display coolant outlet temperature,
terminal 15 voltage, pressure and fan duty. A running snapshot also shows
the initial ignition angle, bank 1 injection time, air mass per stroke and
NL2/NL5 voltages. These voltages alone cannot establish knock. The private
record includes the fields even when the engine is off. Ignore running
values in that case. No extra ENGINE request is sent. Version 0.1.0 logs
remain readable without these fields.

The RON difference is latest minus previous within the same first-contact
period. An incomplete attempt breaks the comparison. A new first contact
starts a new period. Record the time and factor privately before starting
one. Compare similar conditions and keep differences descriptive.

The historical note
appears only for the specific assembly reviewed in this project. It says
nothing about which software belongs with it. Absence of the note for
another candidate has no diagnostic significance.

Use the code and memory together. The report uses local labels and never
infers present status from a bit. For stored 235 or 236, check the fault
conditions and software against BMW SI 11 01 03 with a qualified workshop.
That prompt does not apply to a shadow entry alone. Keep 203 and 228
separate from 236. An unmapped code needs independent identification.

Each snapshot, idle or oxygen row begins with that run's initial RPM, coolant temperature
and supply voltage. At zero RPM the report omits the cam comparison and
lambda integrators. Treat all engine-off results as static observations.
For a running sample, VANOS differences are **actual minus target** in
crankshaft degrees, retaining the exhaust sign. Fuel adaptation differences
are **bank 2 minus bank 1**, in milliseconds for additive values and
percentage points for multiplicative values. Compare only within the same
snapshot. The engine check, VANOS and fuel readings occur in sequence.
A single sample cannot show cam response time or oxygen sensor switching.

Check the UTC dates before comparing results. Matching indexes do not prove
the same vehicle or visit. Extended logs contain decoded values and step
metadata, so their raw responses cannot be revalidated offline. Cross-check
against workshop measurements. The report cannot determine update eligibility.

Exit 0 means all five core rows after IDENT are available and any optional
modes attempted have a complete latest result. Unattempted optional modes
do not affect the exit code. Exit 1 means a missing core result or a failed
or incomplete latest attempt. Exit 2 means an unreadable or inconsistent
record, environment error or invalid usage. Investigate locally. Never
upload the records or edit them to make a check pass.

## First workshop test, human only

1. Save a baseline **before maintenance or battery disconnection**. Park securely
   with the engine off. Arrange suitable workshop battery support for extended
   ignition-on work and plug the laptop into mains power. Check the battery
   independently. Stop if it is weak or the equipment is unsuitable.
2. Follow the [cable checklist](first-contact-checklist.md) for the switch and
   connector. Verify 7–8 continuity with the cable disconnected from both ends.
   Never change the switch on the car. Connect only one diagnostic interface.
3. Use the [setup for this laptop](#at-home). Confirm a successful saved
   first contact before continuing. With the ignition off, run
   `& $py "$t\e46_preflight.py"` and check which port belongs to the cable.
   Substitute that port for COM3 below. Close all other diagnostic software.
4. Run this one command while the ignition is **off**. Wait for the prompt.
   It creates a private record before any communication.

   ```powershell
   & $py "$t\e46_ms43.py" check --port COM3
   ```

5. Switch to position II, engine off. Type `READ ONLY CHECK` and press Enter.
   Switch the ignition off promptly on completion, failure or interruption.
   If a command stalls, switch off, cancel with Ctrl+C and investigate offline.
   The reader cannot switch the ignition off.
6. Compare the indicated voltage with a meter or workshop supply under the
   same conditions and check for plausible temperatures, zero speed and zero RPM.
   Stop on an error, a mismatch or an implausible value. Do not retry blindly.
   A single supply sample cannot measure battery capacity or guarantee starting.
7. Only after a successful check, run **one selected mode at a time** by replacing
   `check` in the same command. Each needs its own exact confirmation, displayed
   by the tool. Prioritise `software`, `assembly` and `faults`. Switch off between
   runs. At the end disconnect USB, then the OBD plug.

## Approved plans

Every live plan starts with IDENT and engine status. These count toward the
limits. The port is opened only on interactive Windows after exact confirmation
and an FTDI check. No command has an automatic retry.

| Mode | Additional reads after the two common checks | Maximum requests |
|---|---|---|
| `check` | None. Reports RPM, speed, temperatures, MAF, pedal, throttle, idle valve, lambda integrators and DME supply | 2 |
| `software` | Calibration version, program version and dataset name. Stops on disagreement | 5 |
| `assembly` | UIF reference and the software/assembly fields of its slot, then earlier slots in reverse order | 17 |
| `faults` | Stored fault count, then at most one details page if nonzero | 4 |
| `shadow` | One separate shadow fault response | 3 |
| `snapshot` | VANOS actual and target angles, additive and multiplicative mixture adaptations | 4 |
| `idle` | Switch bits including clutch and brake light, then idle adaptations | 4 |
| `oxygen` | Four sequential oxygen sensor ADC readings, PRE1/2 upstream and POST1/2 downstream | 6 |
| `ron` | One knock adaptation factor (STATUS_KR), engine off only | 3 |

All modes beyond `check` require a matching local first-contact record, including
hardware, software and change indexes. The original IDENT record must still be
the latest successful attempt. A later failed IDENT blocks those plans.

Initial verification is engine off. Only snapshot, idle and oxygen also accept
stationary running readings. Use these later at safe idle with a technician and
proper workshop exhaust extraction. Set the parking brake and select neutral or
Park. Keep off the throttle. Resolve any oil-pressure warning first.
An engine-off value cannot establish a running fault. A single oxygen sample
cannot establish sensor switching or mixture health. No road operation,
continuous polling, system checks, actuator tests, resets or programming.

### RON factor

The RON plan adds one fixed read. No other plan requests this field.
Use the [workshop procedure](#first-workshop-test-human-only) through the
independently checked engine-off `check`. Select `ron` with the actual port.
Confirm `READ ONLY RON` only when parked at ignition II, engine off.
Switch off promptly afterwards. Stop on any failure and review offline.

After matching IDENT and the stationary ENGINE checks, require zero RPM
and send the fixed [STATUS_KR](https://github.com/emdzej/ms43-wiki/blob/aaa1cb20855594ac24f6c693a78a776ee114900c/docs/communication/ds2.md#12-05-0b-93)
request `12 05 0B 93 8F` once. The provisional six-byte reply size follows
from the one documented field plus framing. A different length or a failed
frame check leaves the attempt incomplete. No fallback or automatic retry.
Decode FAC_RON_AD at frame bytes 3–4 as an unsigned big-endian word times
0.00001526. The published scale is approximate. At full scale it yields
1.000064 after rounding. Keep the result unitless and provisional.

This is a learned knock adaptation. The [MS43 reference ranges](https://charm.li/BMW/2001/330i%20Sedan%20%28E46%29%20L6-3.0L%20%28M54%29/Repair%20and%20Diagnosis/Powertrain%20Management/Description%20and%20Operation/Engine%20Management%20MS43%20%28DME%20Motor%20Electronics%20MS43%29/Symptoms/RON%20Factor%20For%20Determining%20Fuel%20Quality%20%28Desired%20Values%29/)
overlap and apply above 25 °C outside. Cold weather can lower the factor.
Intake temperature does not establish outdoor temperature. Keep the pump
grade, outside temperature and fill-to-fill consumption separately. Do not
infer octane, ethanol content, active knock or cost from a reading.

## Stop conditions and privacy

- The reader checks the FTDI identity, DSR, echo, address, length, status,
  checksum and response shape. DSR is an indicator only.
  Other cables may differ. The reader stops on busy, unexpected input or timeout.
- The serial exchange budget is ten seconds after opening and setup. This excludes
  time at the prompt, Windows driver delays and log handling. It does not cap
  how long the key stays on.
- After IDENT, one engine status sample gates all subsequent requests. Nonzero
  speed or a reported supply outside 12.0–15.0 V stops the plan. This conservative
  project policy requires independent checks. The three stationary modes
  also stop on nonzero RPM outside 500–1200. These are advisory checks using
  unverified field offsets. Check actual conditions independently. There is no
  continuous voltage monitor. Never use these cutoffs as charger settings.
- Completed and incomplete local records stay in
  `%LOCALAPPDATA%\e46modern\sessions`. New records contain selected fields and
  request names. No VIN, ECU production serial or tester ID are included. The
  only raw data are condition bytes from fault entries and a
  [rejected shadow payload](#offline-shadow-analysis) with its check byte. Never upload records. If stopped, report just the mode, last step,
  reply length and error. The original first-contact tool has its own record format.
- Exit 0 indicates the plan completed, 1 indicates a failed check, 2 indicates
  usage, cancellation, environment or logging failure. An incomplete report
  never establishes a fault-free condition.

## Evidence and limits

The [fixed requests and decoders](../../windows/tools/ms43_reads.py) use community
documentation from the [MS43 wiki](https://github.com/emdzej/ms43-wiki/tree/aaa1cb20855594ac24f6c693a78a776ee114900c/docs).
The [independent command test](../../tests/test_safety.py) checks every request,
including the exact metadata ranges. No address, byte count or payload can be
supplied on the command line.

- [DS2 field layouts](https://github.com/emdzej/ms43-wiki/blob/aaa1cb20855594ac24f6c693a78a776ee114900c/docs/communication/ds2.md)
  use zero-based frame offsets. Expected full frame lengths for engine, VANOS,
  trims, digital, idle and ADC are 45, 16, 13, 10, 30 and 6. These are assumptions
  derived from documented fields. Switch polarity and scaled values need comparison
  with the workshop scanner.
- [MS43 memory map](https://github.com/emdzej/ms43-wiki/blob/aaa1cb20855594ac24f6c693a78a776ee114900c/docs/layout/memory-map.md)
  describes later versions. Applying those layouts to early software is unverified.
  The two six-character version reads use calibration 0x70042 and program bus
  address 0xEFFBA (file offset 0x6FFBA). The eight-character dataset starts at
  0x70000. These fixed reads may be unavailable.
- UIF pointer bytes 63–65 must match one of 14 known slot starts at 0x3C40
  with stride 46. This only selects fixed requests for offsets 16–29 within each
  slot. Software and assembly numbers are provisionally decoded as big-endian
  unsigned integers at slot offsets 16 and 26. Other layouts or missing entries
  can stop the run. Slot order is an inference. No attempt is made to recover
  dates, mileage or a complete flash count. The referenced assembly remains a
  **candidate** until independently confirmed.
- [Fault layout](https://github.com/emdzej/ms43-wiki/blob/aaa1cb20855594ac24f6c693a78a776ee114900c/docs/communication/fault-codes.md)
  leaves entry offsets uncertain. Stored details require exactly the advertised
  number of ten-byte records, optionally prefixed by that count. Shadow parsing
  assumes an explicit count. Location byte 0 and present bit 6 of byte 1 are
  hypotheses. Never substitute these for a workshop report with freeze frames.
  No empty shadow reply, short page or busy status is interpreted as success.
  Misfire system checks remain excluded because starting one changes ECU state.
