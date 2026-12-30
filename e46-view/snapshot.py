"""One-way offline adapter. Only approved report rows leave this process."""

import hashlib
import json
import os
import re
import sys
from pathlib import Path


def snapshot(workshop, export=None):
    base = Path(os.environ["LOCALAPPDATA"]) / "e46modern"
    sessions = base / "sessions"
    if sessions.resolve() != sessions or workshop.reader.sessions() != sessions:
        raise ValueError
    history = workshop.baseline.history()
    if history is None:
        return {"state": "empty"}
    rows, status = workshop.workshop_rows(history)
    if any(
        cell.lstrip().startswith(("=", "+", "-", "@"))
        and not re.fullmatch(r"-[0-9]+(?:,[0-9]+)?", cell)
        for row in rows
        for cell in row
    ):
        raise ValueError
    token = hashlib.sha256(json.dumps(rows).encode()).hexdigest()
    groups = []
    for mode, label in {"ident": "IDENT", **workshop.LABELS}.items():
        fields = [[name, value, unit] for _, area, name, value, unit in rows if area == label]
        if mode == "ident":
            stamp, state = history.contact, "complete"
        elif mode not in history.latest:
            stamp, state = None, "missing"
        else:
            stamp, data = history.latest[mode]
            state = "complete" if data.get("state") == "complete" else "incomplete"
        groups.append(
            dict(
                mode=mode,
                label=label,
                fields=fields,
                attempt=stamp.strftime("%Y%m%d%H%M%S%f") if stamp else None,
                stamp=stamp.strftime("%Y-%m-%d   %H:%M:%S") if stamp else "",
                state=state,
            )
        )
    if export is not None:
        if export != token:
            return {"state": "changed"}
        return {"state": "saved", "file": workshop.save(rows).name, "partial": bool(status)}
    from history_view import windows
    from motor_report import assessment

    return dict(
        state="ok",
        groups=groups,
        token=token,
        partial=bool(status),
        history=windows(workshop, sessions, history),
        analysis=assessment(workshop.baseline, history),
    )


if __name__ == "__main__":
    try:
        # The installer supplies the reader directory, never a user-selectable path.
        tools = Path(__file__).with_name("tools.txt").read_text(encoding="utf-8").strip()
        sys.path[:0] = [str(Path(__file__).parent), tools]
        import e46_workshop

        args = sys.argv[1:]
        if args and (len(args) != 1 or not re.fullmatch("[a-f0-9]{64}", args[0])):
            raise ValueError
        print(json.dumps(snapshot(e46_workshop, *args), ensure_ascii=True, allow_nan=False))
    except Exception:
        print('{"state":"error"}')
