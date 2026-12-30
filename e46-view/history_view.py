"""Private log history. No writes, raw payloads or fallback to an earlier result."""

import re
from datetime import UTC, datetime

WINDOW_LIMIT = 3
ATTEMPT_LIMIT = 40


def stamp(when):
    return when.strftime("%Y-%m-%d   %H:%M:%S")


def engine_snapshot(result):
    """Project only a completed and validated snapshot. Keep each pair together."""
    engine = result["engine"]
    trims = result["adaptations"]
    fields = {
        "rpm": engine["rpm"],
        "coolant": engine["coolant_C"],
        "additive": [trims[f"additive_bank{n}_ms"] for n in (1, 2)],
        "multiplicative": [trims[f"multiplicative_bank{n}_pct"] for n in (1, 2)],
    }
    if engine["rpm"]:
        fields["integrators"] = [engine[f"lambda_integrator_bank{n}_pct"] for n in (1, 2)]
        cams = result["vanos_crank_degrees"]
        for side in ("intake", "exhaust"):
            fields[side] = [cams[f"{side}_{k}"] for k in ("actual", "target")]
    return fields


def project(workshop, when, data, ident):
    b = workshop.baseline
    mode = data["mode"]
    b.require(mode in b.MODES and data["version"] in b.VERSIONS)
    b.require(data["tool"] == workshop.reader.TOOL and b.timestamp(data["utc_start"]) == when)
    b.require(data["state"] in ("complete", "incomplete"))
    done = data["state"] == "complete"
    if "utc_end" not in data:
        # The reader persists an empty record before confirmation. It may still be running.
        b.require(
            not done
            and set(data)
            == {
                "tool",
                "version",
                "mode",
                "port",
                "utc_start",
                "steps",
                "provisional_results",
                "state",
                "warning",
            }
            and data["steps"] == []
            and data["provisional_results"] == {}
            and isinstance(data["warning"], str)
            and re.fullmatch(r"COM[1-9][0-9]*", data["port"]) is not None
        )
        return dict(stamp=stamp(when), mode=mode, state="unfinished")
    row = dict(stamp=stamp(when), mode=mode, state="complete" if done else "incomplete")
    if done:
        # Validates IDENT, expected steps, data types, ranges and status.
        _, codes = b.summarize(data, ident)
        result = data["provisional_results"]
        if mode == "faults":
            row.update(codes=sorted(codes), count=result["stored_count"])
        elif mode == "ron":
            row["ron"] = result["ron_factor"]
        elif mode == "snapshot":
            row["snapshot"] = engine_snapshot(result)
    else:
        status = b.number(data["exit_code"], 1, 2)
        if status == 2:
            row["state"] = "stopped"
        results = data["provisional_results"]
        b.require(isinstance(results, dict))
        if "ident" in results:
            b.require(results["ident"] == ident)
        if len(data["steps"]) < 2:
            return row
    try:
        sample = b.voltage_sample(data, ident, when)
    except (ValueError, KeyError, TypeError, IndexError, OverflowError):
        if done:
            raise
        return row
    if sample is not None:
        row["volts"] = sample[0]
        engine = data["provisional_results"]["engine"]
        try:
            row["temperatures"] = [
                b.reading(engine["coolant_C"], -48, 143.25),
                b.reading(engine["oil_C"], -48, 155),
                b.reading(engine["intake_C"], -48, 143.25),
            ]
        except (ValueError, KeyError, TypeError, OverflowError):
            # A missing optional field never erases an independently validated voltage.
            pass
    return row


def reference_time(sessions, pattern):
    """Read only the private UTC marker. Never use its contents as a path."""
    path = sessions.parent / "fault-reference.txt"
    try:
        if path.is_symlink() or not path.is_file() or path.resolve().parent != sessions.parent:
            return None
        with path.open("rb") as stream:
            key = stream.read(40).decode("ascii").strip()
        when = datetime.strptime(key, pattern).replace(tzinfo=UTC)
        if when.strftime(pattern) == key and path.stat().st_size < 40:
            return when
    except (OSError, ValueError, RuntimeError):
        pass
    return None


def windows(workshop, sessions, current):
    """Stop before a suspect period. Primary report and export remain independent."""
    b = workshop.baseline
    result = {"periods": [], "limited": False}
    try:
        reference = reference_time(sessions, b.STAMP)
        files = {}
        contacts = []
        for path in sessions.iterdir():
            if not path.name.endswith(("-e46_first_contact.json", "-e46_ms43.json")):
                continue
            key, suffix = path.name.split("-", 1)
            when = datetime.strptime(key, b.STAMP).replace(tzinfo=UTC)
            b.require(key == when.strftime(b.STAMP) and when <= datetime.now(UTC))
            b.require(when not in files and suffix in ("e46_first_contact.json", "e46_ms43.json"))
            files[when] = path
            if suffix == "e46_first_contact.json":
                contacts.append(when)
        contacts.sort(reverse=True)
        b.require(contacts[0] == current.contact)
        result["limited"] = len(contacts) > WINDOW_LIMIT
        until = datetime.now(UTC)
        for start in contacts[:WINDOW_LIMIT]:
            first = b.load(files[start])
            ident = workshop.reader.validate_saved_ident(first)["ident"]
            b.require("error" not in first and ident == current.ident)
            b.number(first["exit_code"], 0, 0)
            end = b.timestamp(first["utc_end"])
            begin = b.timestamp(first["utc_start"])
            b.require(begin <= start <= end < until)
            times = sorted((t for t in files if start < t < until), reverse=True)
            attempts = []
            next_time = until
            seen = set()
            for when in times[:ATTEMPT_LIMIT]:
                data = b.load(files[when])
                b.require(end < when < next_time)
                if "utc_end" in data:
                    b.require(when <= b.timestamp(data["utc_end"]) < next_time)
                row = project(workshop, when, data, ident)
                mode = row["mode"]
                if (
                    when == reference
                    and mode == "faults"
                    and row.get("count") == 1
                    and row.get("codes") == [18]
                ):
                    row["original"] = True
                if start == current.contact and mode not in seen:
                    # A second pass must never combine an old summary with newer attempts.
                    b.require(current.latest[mode] == (when, data))
                    seen.add(mode)
                attempts.append(row)
                next_time = when
            if start == current.contact and len(times) <= ATTEMPT_LIMIT:
                b.require(seen == set(current.latest))
            result["periods"].append(dict(start=stamp(start), attempts=attempts))
            if len(times) > ATTEMPT_LIMIT:
                result["limited"] = True
                break
            until = begin
            # A record starting during the IDENT exchange cannot fall into a gap.
            b.require(not any(begin <= t < start for t in files))
    except (OSError, ValueError, LookupError, TypeError, RuntimeError, OverflowError, b.ReadError):
        result["limited"] = True
    uncertain = False
    for period in reversed(result["periods"]):
        for row in reversed(period["attempts"]):
            if row["state"] == "unfinished":
                uncertain = True
            elif uncertain:
                row["order_uncertain"] = True
    return result
