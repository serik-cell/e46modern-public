"""Export an offline, private MS43 workshop CSV from local sessions only."""

import argparse
import csv
import os
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

import e46_baseline as baseline
import e46_ms43 as reader
from ms43_reads import ReadError, Results

CONDITIONS = {
    "speed_rpm": ("Varvtal när felet sparades", "varv/min", 0),
    "engine_state_raw": ("Motorläge när felet sparades, råvärde", "", 0),
    "oil_C": ("Olja när felet sparades", "°C", 1),
    "intake_C": ("Insugsluft när felet sparades", "°C", 1),
    "supply_V": ("Spänning när felet sparades", "V", 2),
    "coolant_C": ("Kylvätska när felet sparades", "°C", 2),
    "coolant_outlet_C": ("Kylvätska vid utlopp när felet sparades", "°C", 2),
    "air_mg_stroke": ("Luftmassa när felet sparades", "mg/slag", 2),
    "air_kg_h": ("Luftflöde när felet sparades", "kg/h", 2),
    "throttle_deg": ("Spjällvinkel när felet sparades", "° TPS", 2),
    "pedal_deg": ("Pedalvinkel när felet sparades", "° TPS", 2),
    "idle_pct": ("Tomgångsventil när felet sparades", "%", 2),
    "precat_ohm": ("Sondresistans före katalysator när felet sparades", "ohm", 0),
    "precat_V": ("Sondspänning före katalysator när felet sparades", "V", 3),
    "precat_min_V": ("Minsta sondspänning före katalysator när felet sparades", "V", 3),
    "precat_max_V": ("Högsta sondspänning före katalysator när felet sparades", "V", 3),
    "cat_diag": ("CAT_DIAG när felet sparades", "", 2),
    "cycle_ratio": ("VLS-cykelkvot när felet sparades", "", 4),
    "lambda_mean_pct": ("LAM_MV när felet sparades", "%", 2),
    "n_tol_rpm": ("N_32_TOL när felet sparades", "varv/min", 0),
    "maf_tol_mg_stroke": ("MAF_TOL när felet sparades", "mg/slag", 2),
    "maf_bol_mg_stroke": ("MAF_BOL när felet sparades", "mg/slag", 2),
    "intake_raw_deg": ("Insugskam, råvinkel när felet sparades", "° vevaxel", 2),
    "intake_ref_deg": ("Insugskam, referens när felet sparades", "° vevaxel", 2),
    "intake_actual_deg": ("Insugskam, ärvärde när felet sparades", "° vevaxel", 2),
    "intake_target_deg": ("Insugskam, börvärde när felet sparades", "° vevaxel", 2),
    "exhaust_raw_deg": ("Avgaskam, råvinkel när felet sparades", "° vevaxel", 2),
    "exhaust_ref_deg": ("Avgaskam, referens när felet sparades", "° vevaxel", 2),
    "exhaust_actual_deg": ("Avgaskam, ärvärde när felet sparades", "° vevaxel", 2),
    "exhaust_target_deg": ("Avgaskam, börvärde när felet sparades", "° vevaxel", 2),
}

type Row = tuple[str, str, str, str, str]
LABELS = {
    "check": "Motor",
    "software": "Programvara",
    "assembly": "Styrenhet",
    "faults": "Lagrade fel",
    "shadow": "Skuggminne",
    "snapshot": "VANOS och bränsle",
    "idle": "Tomgång",
    "oxygen": "Lambdasonder",
    "ron": "Knackreglering",
}


def measurements(mode: str, data: Results) -> list[tuple[str, str, str]]:
    """Only fields validated by baseline.summarize. Never copy a saved description."""
    result = data["provisional_results"]
    engine = result["engine"]
    rows: list[tuple[str, str, str]] = []

    def add(name: str, value: str, unit: str = "") -> None:
        rows.append((name, value, unit))

    def metric(name: str, value: float, unit: str, places: int = 2) -> None:
        add(name, f"{value:.{places}f}".replace(".", ","), unit)

    if mode == "check":
        metric("DME-spänning", engine["supply_V"], "V")
        metric("Kylvätska", engine["coolant_C"], "°C")
        metric("Insugsluft", engine["intake_C"], "°C")
        metric("Olja", engine["oil_C"], "°C", 1)
        if data["version"] != "0.1.0":
            metric("Kylvätska vid utlopp", engine["coolant_outlet_C"], "°C")
            metric("Terminal 15", engine["terminal15_V"], "V")
    elif mode == "software":
        add("Programversion", result["program_version"])
        add("Kalibreringsversion", result["calibration_version"])
    elif mode == "assembly":
        slot = result["records_newest_first"][0]
        add("ZUSB-kandidat, obekräftad", str(slot["assembly_candidate"]))
        add("Programvarunummer i UIF, obekräftat", str(slot["software_number"]))
    elif mode in ("faults", "shadow"):
        key = "provisional_stored_entries" if mode == "faults" else "provisional_shadow_entries"
        entries = result.get(key, [])
        add("Antal poster", str(len(entries)))
        for entry in entries:
            code = entry["code"]
            add("BMW-kod, aktiv status okänd", f"{code} (0x{code:02X})")
            if baseline.since(data, "0.4.0"):
                details = baseline.fault_details(entry)
                add("Frekvens, preliminär", str(details.frequency))
                metric("Drifttid när felet sparades, preliminär", details.hours, "h", 1)
                if mode == "faults":
                    age = baseline.fault_age(details.hours, result)
                    if age is None:
                        add("Kontroll av feltiden", "Kan inte bekräftas med räknarna")
                    else:
                        metric("Drifttid från felpost till avläsning, preliminär", age, "h", 1)
                for name, value in details.conditions.items():
                    label, unit, places = CONDITIONS[name]
                    metric(label, value, unit, places)
        if mode == "faults":
            if baseline.since(data, "0.3.0"):
                last, now, delta = baseline.operating_hours(result)
                metric("Drifttid vid senaste radering", last, "h", 1)
                metric("Drifttid vid avläsning", now, "h", 1)
                if delta is not None:
                    metric("Skillnad i drifttid", delta, "h", 1)
                else:
                    add("Skillnad i drifttid", "Kan inte bedömas")
            else:
                add("Drifttid", "Saknas i äldre logg")
    elif mode == "ron":
        metric("RON-faktor, bränslekvalitet okänd", result["ron_factor"], "", 6)
    else:
        add("Varvtal vid inledande kontroll", str(engine["rpm"]), "varv/min")
        metric("Kylvätska", engine["coolant_C"], "°C")
        if mode == "snapshot":
            if engine["rpm"]:
                cams = result["vanos_crank_degrees"]
                for side, label in (("intake", "Insug"), ("exhaust", "Avgas")):
                    metric(label + " faktiskt", cams[side + "_actual"], "° vevaxel", 3)
                    metric(label + " börvärde", cams[side + "_target"], "° vevaxel", 3)
            trims = result["adaptations"]
            for bank in (1, 2):
                metric(f"Additiv bank {bank}", trims[f"additive_bank{bank}_ms"], "ms", 3)
                metric(f"Multiplikativ bank {bank}", trims[f"multiplicative_bank{bank}_pct"], "%")
        elif mode == "idle":
            for key, label in (("base", "Grundvärde"), ("drive", "Drift"), ("ac", "AC")):
                metric(label, result["idle_adaptation_pct"][key], "%", 3)
        elif mode == "oxygen":
            for sensor, _ in baseline.OPTIONAL_STEPS["oxygen"]:
                metric(sensor, result["sequential_oxygen_adc_V"][sensor], "V", 3)
    return rows


def workshop_rows(records: baseline.History) -> tuple[list[Row], int]:
    def stamp(when: datetime) -> str:
        return when.strftime("%Y-%m-%d %H:%M:%S")

    rows: list[Row] = [
        ("Start UTC", "Område", "Uppgift", "Värde", "Enhet"),
        ("", "MS43", "Underlag", "Sparade avläsningar, preliminära värden", ""),
        ("", "MS43", "Avgränsning", "Olika mättillfällen kan förekomma", ""),
        (stamp(records.contact), "IDENT", "BMW-grundnummer", records.ident["bmw_part"], ""),
    ]
    status = 0
    for mode in baseline.MODES:
        label = LABELS[mode]
        if mode not in records.latest:
            optional = mode not in baseline.CORE_MODES
            state = "Ej avläst (valfri)" if optional else "Ej avläst"
            rows.append(("", label, "Status", state, ""))
            if not optional:
                status = 1
            continue
        when, data = records.latest[mode]
        if data.get("state") != "complete":
            status = 1
            rows.append((stamp(when), label, "Ofullständig avläsning", "Resultat okänt", ""))
            failure = baseline.shadow_failure(data, records.ident)
            if failure:
                reason_label = {
                    "missing_prefix": "Antal saknas",
                    "count_mismatch": "Antal och svarslängd stämmer inte överens",
                    "unsupported_length": "Okänt svarsformat",
                    "invalid_location": "Ogiltig felkod",
                }[failure.issue]
                rows.append((stamp(when), label, reason_label, str(failure.length), "byte"))
                if failure.saved:
                    rows.append((stamp(when), label, "Råsvar", "Sparat privat för avkodning", ""))
            continue
        baseline.require(baseline.timestamp(data["utc_end"]) >= when)
        baseline.summarize(data, records.ident)
        for field, value, unit in measurements(mode, data):
            rows.append((stamp(when), label, field, value, unit))
    return rows, status


def save(rows: list[Row]) -> Path:
    root = Path(os.environ["LOCALAPPDATA"])
    folder = root / "e46modern" / "workshop" / "reports"
    baseline.require(root.is_absolute() and folder.resolve() == folder)
    baseline.require(not folder.is_relative_to(Path(__file__).resolve().parents[2]))
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"MS43-{datetime.now(UTC):%Y%m%dT%H%M%S.%fZ}.csv"
    with NamedTemporaryFile(
        mode="w", dir=folder, encoding="utf-8-sig", newline="", delete_on_close=False
    ) as temp:
        csv.writer(temp, delimiter=";").writerows(rows)
        temp.flush()
        os.fsync(temp.fileno())
        temp.close()
        os.link(temp.name, target)
    return target


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__, allow_abbrev=False).parse_args(argv)
    try:
        root = Path(os.environ["LOCALAPPDATA"])
        baseline.require(reader.sessions() == root / "e46modern" / "sessions")
        records = baseline.history()
        if records is None:
            print("No first contact. No CSV created.")
            return 1
        rows, status = workshop_rows(records)
        path = save(rows)
    except ReadError:
        print("Latest first contact failed validation. No CSV created.")
        return 1
    except (OSError, ValueError, TypeError, LookupError, RuntimeError, OverflowError):
        print("Could not validate or export the records. Review privately.")
        return 2
    print(r"Private report in %LOCALAPPDATA%\e46modern\workshop\reports")
    print(path.name)
    if status:
        print("Incomplete baseline. See unknown or missing readings in the report.")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
