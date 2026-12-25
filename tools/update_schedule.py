#!/usr/bin/env python3
"""Turn AdeptiCon's schedule spreadsheet into the planner's built-in schedule.

    python3 tools/update_schedule.py schedule.xlsx --date 2027-01-09 --dry-run
    python3 tools/update_schedule.py schedule.xlsx --date 2027-01-09

--date is the "updated" date AdeptiCon gives for the spreadsheet. The script checks the
whole spreadsheet, prints what changed, then rewrites events.json and the schedule date in
index.html. If anything looks wrong it writes nothing. Standard library only.

The column matching mirrors readXlsx() in index.html; keep the two in step.
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DAY = 1440
START = dt.datetime(2027, 4, 7)  # Wednesday; event times are minutes from this midnight
START_SERIAL = (START - dt.datetime(1899, 12, 30)).days  # the same day as an Excel date
CODE = re.compile(r"[A-Z]{3}-\d+")
FIELDS = ["code", "name", "type", "game", "start", "end", "cost", "capacity",
          "experience", "materials", "instructor", "format", "skill"]
# field -> words its column heading must contain
HEADINGS = {
    "code": ("session", "code"), "name": ("session", "name"), "type": ("event", "type"),
    "game": ("category",), "start": ("start",), "cost": ("cost",), "capacity": ("capacity",),
    "experience": ("experienc",), "materials": ("materia",), "instructor": ("instructor",),
    "format": ("seminar",), "skill": ("skill",),
}


class ScheduleError(Exception):
    pass


# ------------------------------------------------------------------ spreadsheet

def local(el):
    return el.tag.rsplit("}", 1)[-1]


def text_of(el):
    return "".join(t.text or "" for t in el.iter() if local(t) == "t")


def column(ref):
    n = 0
    for ch in re.sub(r"\d", "", ref):
        n = n * 26 + ord(ch) - 64
    return n - 1


def read_sheets(path):
    """Yield (sheet file, rows) for each worksheet; a row is {column index: text}."""
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        shared = []
        if "xl/sharedStrings.xml" in names:
            shared = [text_of(e) for e in ET.fromstring(z.read("xl/sharedStrings.xml")) if local(e) == "si"]
        for sheet in sorted(n for n in names if re.fullmatch(r"xl/worksheets/[^/]+\.xml", n)):
            rows = []
            for row in (e for e in ET.fromstring(z.read(sheet)).iter() if local(e) == "row"):
                cells = {}
                for i, c in enumerate(e for e in row if local(e) == "c"):
                    value = next((v.text or "" for v in c if local(v) == "v"), "")
                    kind = c.get("t")
                    if kind == "s" and value:
                        value = shared[int(value)]
                    elif kind == "inlineStr":
                        value = text_of(c)
                    cells[column(c.get("r")) if c.get("r") else i] = value.strip()
                rows.append(cells)
            yield sheet, rows


def find_table(path):
    """Return (column index by field, data rows) from the sheet that has a Session Code column."""
    for _, rows in read_sheets(path):
        for i, row in enumerate(rows):
            if not any("session code" in v.lower() for v in row.values()):
                continue
            heads = {k: v.lower() for k, v in sorted(row.items())}
            cols = {f: next((k for k, h in heads.items() if all(w in h for w in words)), None)
                    for f, words in HEADINGS.items()}
            cols["end"] = next((k for k, h in heads.items() if h.startswith("end")), None)
            missing = [f for f in FIELDS if cols[f] is None]
            if missing:
                raise ScheduleError(f"no column found for: {', '.join(missing)}. "
                                    f"Headings are: {', '.join(row[k] for k in sorted(row))}")
            return cols, rows[i + 1:]
    raise ScheduleError("no sheet has a 'Session Code' heading")


# ------------------------------------------------------------------ values

def minutes(value):
    """A spreadsheet date, or a date written as text, in minutes from START. Blank is None."""
    if not value:
        return None
    try:
        return int((float(value) - START_SERIAL) * DAY + 0.5) if float(value) >= START_SERIAL else -1
    except ValueError:
        pass
    m = re.search(r"(\d+)/(\d+)/(\d+)\s+(\d+):(\d+)(?::\d+)?\s*([AP])", value, re.I)
    if m:
        month, day, year, hour, minute = map(int, m.groups()[:5])
        when = dt.datetime(year % 100 + 2000, month, day, hour % 12 + (12 if m[6].upper() == "P" else 0), minute)
    else:
        when = dt.datetime.fromisoformat(value).replace(tzinfo=None)
    return round((when - START).total_seconds() / 60)


def number(value):
    digits = re.sub(r"[^\d.]", "", value)
    if not digits:
        return None
    n = float(digits)
    return int(n) if n.is_integer() else n


def convert(path):
    """Return (event rows, notes). Raises ScheduleError listing every problem found."""
    cols, rows = find_table(path)
    events, problems, notes, seen, skipped = [], [], [], set(), 0
    for row in rows:
        r = {f: row.get(cols[f], "") for f in FIELDS}
        if not CODE.match(r["code"]):
            skipped += any(row.values())
            continue
        code = r["code"]
        if code in seen:
            problems.append(f"{code}: listed more than once")
        seen.add(code)
        try:
            start, end = minutes(r["start"]), minutes(r["end"])
            cost, capacity = number(r["cost"]) or 0, number(r["capacity"])
        except ValueError:
            problems.append(f"{code}: cannot read start {r['start']!r}, end {r['end']!r}, "
                            f"cost {r['cost']!r} or capacity {r['capacity']!r}")
            continue
        if start is None or end is None:
            if start is not end:
                notes.append(f"{code} has only one of start and end, so it is listed as all weekend")
            start = end = None
        elif not 0 <= start <= end <= 7 * DAY:
            problems.append(f"{code}: times are outside the convention or end before they start "
                            f"({r['start']} to {r['end']})")
        if not r["name"]:
            problems.append(f"{code}: no name")
        skill = "" if r["skill"] == "TBD" else r["skill"]
        events.append([code, r["name"], r["type"], r["game"], start, end, cost, capacity,
                       r["experience"], r["materials"], r["instructor"], r["format"], skill])
    if len(events) < 50:
        problems.append(f"only {len(events)} events found; this does not look like the full schedule")
    if problems:
        more = f"\n  and {len(problems) - 20} more" if len(problems) > 20 else ""
        raise ScheduleError("\n  ".join(["problems in the spreadsheet:", *problems[:20]]) + more)
    if skipped:
        notes.append(f"skipped {skipped} rows without a session code")
    return events, notes


# ------------------------------------------------------------------ report and write

def clock(m):
    return "all weekend" if m is None else (START + dt.timedelta(minutes=m)).strftime("%a %H:%M")


def report(old, new, limit):
    a, b = {e[0]: e for e in old}, {e[0]: e for e in new}
    groups = {
        "Added": [f"{c} {b[c][1]}, {clock(b[c][4])}" for c in b if c not in a],
        "Removed": [f"{c} {a[c][1]}, {clock(a[c][4])}" for c in a if c not in b],
        "Moved": [f"{c} {b[c][1]}: {clock(a[c][4])} to {clock(a[c][5])}, now {clock(b[c][4])} to {clock(b[c][5])}"
                  for c in b if c in a and a[c][4:6] != b[c][4:6]],
        "Other changes": [f"{c} {b[c][1]}: " + "; ".join(
            f"{FIELDS[i]} {a[c][i]!r}, now {b[c][i]!r}" for i in range(13) if i not in (4, 5) and a[c][i] != b[c][i])
            for c in b if c in a and any(a[c][i] != b[c][i] for i in range(13) if i not in (4, 5))],
    }
    print(f"{len(old):,} events before, {len(new):,} now")
    for title, lines in groups.items():
        print(f"\n{title}: {len(lines)}")
        for line in lines[:limit]:
            print("  " + line)
        if len(lines) > limit:
            print(f"  and {len(lines) - limit} more (use --all to list them)")


def dump(events):
    return "[\n" + ",\n".join(json.dumps(e, ensure_ascii=False, separators=(",", ":")) for e in events) + "\n]\n"


def replace_once(text, pattern, new):
    text, n = re.subn(pattern, lambda m: m[1] + new + m[2], text)
    if n != 1:
        raise ScheduleError(f"index.html: expected one match for {pattern!r}, found {n}; update it by hand")
    return text


def write(path, text):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def main():
    p = argparse.ArgumentParser(description="Update the planner's built-in schedule from AdeptiCon's spreadsheet.")
    p.add_argument("xlsx", type=Path)
    p.add_argument("--date", required=True, type=dt.date.fromisoformat, help="the spreadsheet's date, YYYY-MM-DD")
    p.add_argument("--dry-run", action="store_true", help="show the changes without writing anything")
    p.add_argument("--all", action="store_true", help="list every change instead of the first 15 of each kind")
    args = p.parse_args()

    data, page = ROOT / "events.json", ROOT / "index.html"
    try:
        new, notes = convert(args.xlsx)
        old = json.loads(data.read_text(encoding="utf-8"))
        html = page.read_text(encoding="utf-8")
        current = re.search(r"DATA_V='([^']*)'", html)
        html = replace_once(html, r"(DATA_V=')[^']*(')", args.date.isoformat())
        html = replace_once(html, r"(preview schedule updated )[A-Z][a-z]+ \d+(\.)", f"{args.date:%B} {args.date.day}")
    except (ScheduleError, OSError, zipfile.BadZipFile, ET.ParseError) as e:
        sys.exit(f"Nothing was changed. {e}")

    report(old, new, None if args.all else 15)
    if args.date.isoformat() < current[1]:
        notes.append(f"{args.date} is older than the current schedule date, {current[1]}")
    elif args.date.isoformat() == current[1] and new != old:
        notes.append("the date is unchanged, so visitors who loaded their own spreadsheet will keep seeing that one")
    for n in notes:
        print(f"\nNote: {n}")
    if args.dry_run:
        print("\nDry run: nothing was written.")
        return
    write(data, dump(new))
    write(page, html)
    print("\nUpdated events.json and index.html. Review with git diff, then commit.")


if __name__ == "__main__":
    main()
