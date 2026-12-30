"""Offline findings built from the same validated, current-period records as the CSV."""

from history_view import engine_snapshot, stamp

# Each position corresponds to cylinder 1 .. 6. MS43 ignition/injector codes are not sequential.
IGNITION = (29, 1, 30, 2, 31, 3)
INJECTION = (6, 5, 22, 24, 33, 23)


def associations(codes):
    """Only combine codes from the same completed stored read. Co-occurrence is not causation."""
    found = set(codes)
    notes = []
    for cyl, (spark, fuel) in enumerate(zip(IGNITION, INJECTION, strict=True), 1):
        if 237 + cyl not in found:
            continue
        for other, label in ((spark, "tändning"), (fuel, "insprutning")):
            if other in found:
                notes.append(
                    f"Cylinder {cyl} har koder för både misständning ({237 + cyl}) "
                    f"och {label} ({other}). Jämför när posterna sparades."
                )
    for left, right in ((202, 203), (227, 228), (235, 236)):
        if {left, right} <= found:
            notes.append(
                f"Kod {left} och {right} berör båda bankerna. Jämför bränsleanpassningen "
                "och be verkstaden kontrollera gemensamma orsaker som insugsläckage."
            )
    for side, sensor, related in (("avgas", 18, {19, 104, 106}), ("insugs", 65, {21, 103, 105})):
        if sensor in found and found & related:
            notes.append(
                f"På {side}sidan finns både givarkod {sensor} och VANOS-kod. "
                "Jämför signalen med kamaxelns börvärde innan du bedömer ventilen."
            )
    return notes


def assessment(baseline, history):
    """Caller first validates completed records via workshop_rows. Never search past a failure."""
    result = {}
    if history.latest:
        when, latest = max(history.latest.values(), key=lambda item: item[0])
        try:
            sample = baseline.voltage_sample(latest, history.ident, when)
        except (ValueError, KeyError, TypeError, IndexError, OverflowError):
            sample = None
        if sample is not None:
            result["power"] = {
                "stamp": stamp(when),
                "volts": sample[0],
                "partial": latest["state"] != "complete",
            }
    for mode, (_, data) in history.latest.items():
        if data.get("state") != "complete":
            continue
        fields = data["provisional_results"]
        if mode in ("faults", "shadow"):
            key = "provisional_stored_entries" if mode == "faults" else "provisional_shadow_entries"
            result[mode] = [entry["code"] for entry in fields.get(key, [])]
            if mode == "faults":
                result["links"] = associations(result[mode])
        elif mode == "snapshot":
            result["sample"] = engine_snapshot(fields)
        elif mode == "check" and baseline.since(data, "0.2.0"):
            engine = fields["engine"]
            result["cooling"] = [engine["coolant_C"], engine["coolant_outlet_C"]]
    return result
