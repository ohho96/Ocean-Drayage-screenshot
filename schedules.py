"""Read public empty-receiving schedules into receiving-board rows.

Each row is {"date": "YYYY-MM-DD", "shift": "1st"|"2nd", "line": <name>,
"size": "twenty"|"forty"|"forty_hc"|"forty_five",
"status": "receiving"|"dual_only"|"not_receiving"}, the same shape the
dashboard stores. ITS, TraPac and APM (its daily PDF) are read; other
terminals return []. eModal's Empty Return Instructions (signed in) covers
every eModal terminal at once; those rows also carry a "terminal" id.
"""

from __future__ import annotations

import re
import sys

# Line codes used on terminal schedules -> names used on the dashboard.
LINE_NAMES = {
    "ONE": "ONE",
    "YML": "Yang Ming",
    "HMM": "HMM",
    "ZIM": "ZIM",
    "WHL": "Wan Hai",
    "HAP": "Hapag-Lloyd",
    "HLC": "Hapag-Lloyd",
    "MSC": "MSC",
    "MAE": "Maersk",
    "MSK": "Maersk",
    "CMA": "CMA CGM",
    "COS": "COSCO",
    "EMC": "Evergreen",
    "EGL": "Evergreen",
    "PIL": "PIL",
    "SML": "SM Line",
    "MAT": "Matson",
}

SIZES = {
    "20'": "twenty",
    "40' st": "forty",
    "40'": "forty",
    "40' hc": "forty_hc",
    "45'": "forty_five",
}

STATUSES = {"yes": "receiving", "dual": "dual_only", "no": "not_receiving"}

DATE_RE = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")


def parse_its_grid(grid: list[list[tuple[str, int]]]) -> list[dict]:
    """Parse ITS table rows given as [(cell text, colspan), ...]."""
    rows: list[dict] = []
    date = ""
    sizes: list[str | None] = []
    shifts: list[str] = []
    for cells in grid:
        if not cells:
            continue
        first = " ".join(cells[0][0].split())
        found = DATE_RE.search(first)
        if "receiving" in first.lower() and found:
            month, day, year = found.groups()
            date = f"{year}-{int(month):02d}-{int(day):02d}"
            sizes, shifts = [], []
            continue
        if any(SIZES.get(" ".join(text.lower().split())) for text, _span in cells[1:]):
            sizes = []
            for text, span in cells[1:]:
                sizes.extend([SIZES.get(" ".join(text.lower().split()))] * max(span, 1))
            continue
        if first.lower() == "shift":
            shifts = [text.strip().lower() for text, _span in cells[1:]]
            continue
        line = LINE_NAMES.get(first.upper())
        if not (date and sizes and shifts and line):
            continue
        for index, (text, _span) in enumerate(cells[1:]):
            if index >= len(sizes) or index >= len(shifts):
                break
            size = sizes[index]
            shift = shifts[index]
            status = STATUSES.get(text.strip().lower())
            if size and status and shift in {"1st", "2nd"}:
                rows.append(
                    {"date": date, "shift": shift, "line": line, "size": size, "status": status}
                )
    return rows


TRAPAC_SIZES = {"20SD86": "twenty", "40SD86": "forty", "40SD96": "forty_hc", "45SD96": "forty_five"}
TRAPAC_HEADING = re.compile(r"FOR\s+\w+,\s+([A-Z]+)\s+(\d{1,2})\w*\s*-\s*SHIFT\s*(\d)", re.I)
MONTHS = {m: i for i, m in enumerate(
    ["JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE", "JULY", "AUGUST",
     "SEPTEMBER", "OCTOBER", "NOVEMBER", "DECEMBER"], start=1)}


def _year_for(month: int, today) -> int:
    # Headings carry no year; pick the one closest to today (handles Dec -> Jan).
    if month - today.month > 6:
        return today.year - 1
    if today.month - month > 6:
        return today.year + 1
    return today.year


def parse_trapac_blocks(blocks: list[dict], today=None) -> list[dict]:
    """Parse TraPac tables given as [{"heading": str, "rows": [[cell, ...], ...]}]."""
    from datetime import date as _date

    today = today or _date.today()
    rows: list[dict] = []
    for block in blocks:
        found = TRAPAC_HEADING.search(" ".join(block.get("heading", "").split()))
        table = block.get("rows") or []
        if not found or len(table) < 2:
            continue
        month = MONTHS.get(found.group(1).upper())
        if not month:
            continue
        day = int(found.group(2))
        date = f"{_year_for(month, today)}-{month:02d}-{day:02d}"
        shift = {"1": "1st", "2": "2nd"}.get(found.group(3))
        if not shift:
            continue
        sizes = [TRAPAC_SIZES.get("".join(cell.split()).upper()) for cell in table[0][1:]]
        for cells in table[1:]:
            code = re.search(r"\(([A-Z]{2,4})\)", cells[0].upper()) if cells else None
            line = LINE_NAMES.get(code.group(1)) if code else None
            if not line:
                continue
            for size, cell in zip(sizes, cells[1:]):
                value = " ".join(cell.upper().split())
                if value.startswith("DUAL"):
                    status = "dual_only"
                elif value.startswith("YES"):
                    status = "receiving"
                elif value.startswith("NO"):
                    status = "not_receiving"
                else:
                    status = None
                if size and status:
                    rows.append({"date": date, "shift": shift, "line": line, "size": size, "status": status})
    return rows


def read_trapac(page) -> list[dict]:
    blocks = page.evaluate(
        """() => [...document.querySelectorAll('table')].map(t => {
            let heading = '', el = t;
            for (let i = 0; i < 6 && !heading; i++) {
              el = el.previousElementSibling || el.parentElement;
              if (!el) break;
              const tx = (el.innerText || '').trim();
              if (/RECEIVING/i.test(tx) && tx.length < 200) heading = tx;
            }
            return { heading, rows: [...t.rows].map(r => [...r.cells].map(c => c.innerText.trim())) };
        })"""
    )
    return parse_trapac_blocks(blocks)


# ---- APM: weekly grid PDF linked from the Empty Receivables page ----------

APM_LINES = (
    ("MAERSK", "Maersk"), ("HAPAG", "Hapag-Lloyd"), ("EVERGREEN", "Evergreen"),
    ("COSCO", "COSCO"), ("CMA", "CMA CGM"), ("WAN HAI", "Wan Hai"), ("HYUNDAI", "HMM"),
    ("HMM", "HMM"), ("YANG MING", "Yang Ming"), ("SM LINE", "SM Line"), ("ZIM", "ZIM"),
    ("MSC", "MSC"), ("MATSON", "Matson"), ("ONE", "ONE"),
)
APM_SIZES = {"20'": "twenty", "40' STD": "forty", "40' HC": "forty_hc", "45'": "forty_five"}
APM_STATUS = {"YES": "receiving", "YES-S": "receiving", "YES-D": "dual_only", "NO": "not_receiving"}


def _apm_line(label: str) -> str | None:
    text = " ".join(label.upper().split())
    for key, name in APM_LINES:
        if key == "ONE":
            if re.search(r"\bONE\b", text):
                return name
        elif key in text:
            return name
    return None


def _sideways_labels(chars: list[dict]) -> list[tuple[float, float, str]]:
    """Line names written sideways down the left: (top, bottom, text) per block."""
    side = sorted((c for c in chars if not c.get("upright", True)), key=lambda c: c["top"])
    groups: list[list[dict]] = []
    for c in side:
        if groups and c["top"] - max(x["bottom"] for x in groups[-1]) < 12:
            groups[-1].append(c)
        else:
            groups.append([c])
    labels = []
    for group in groups:
        # Several sideways columns can share a block ("CMA-CGM / + USL + ANL").
        columns: dict[int, list[dict]] = {}
        for c in group:
            columns.setdefault(round(c["x0"] / 3), []).append(c)
        parts = []
        for _x, cs in sorted(columns.items()):
            parts.append("".join(c["text"] for c in sorted(cs, key=lambda c: -c["top"])).strip())
        top = min(c["top"] for c in group)
        bottom = max(c["bottom"] for c in group)
        labels.append((top, bottom, " ".join(p for p in parts if p)))
    return labels


def parse_apm_pdf(source) -> list[dict]:
    """Parse APM's empty receivables PDF (path or bytes)."""
    import io

    import pdfplumber

    stream = io.BytesIO(source) if isinstance(source, (bytes, bytearray)) else source
    rows: list[dict] = []
    with pdfplumber.open(stream) as pdf:
        for page in pdf.pages:
            # Upright text only; the sideways line names are read separately.
            upright = page.filter(lambda obj: obj.get("object_type") != "char" or obj.get("upright", True))
            words = upright.extract_words(keep_blank_chars=False, use_text_flow=False)
            dates = sorted(
                (w for w in words if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{2,4}", w["text"])),
                key=lambda w: w["x0"],
            )
            shift_words = sorted((w for w in words if w["text"] in ("1st", "2nd", "3rd")), key=lambda w: w["x0"])
            if not dates or len(shift_words) < 3:
                continue
            header_y = max(w["bottom"] for w in shift_words)
            centers = [(w["x0"] + w["x1"]) / 2 for w in shift_words]
            date_x = [((d["x0"] + d["x1"]) / 2, d["text"]) for d in dates]

            def column_for(x: float) -> int:
                return min(range(len(centers)), key=lambda i: abs(centers[i] - x))

            def date_for(i: int) -> str:
                # The date heading nearest above this shift column.
                _x, text = min(date_x, key=lambda d: abs(d[0] - centers[i]))
                month, day, year = (int(v) for v in text.split("/"))
                year += 2000 if year < 100 else 0
                return f"{year}-{month:02d}-{day:02d}"

            labels = _sideways_labels(page.chars)
            first_column = min(w["x0"] for w in shift_words) - 6

            # Group words into rows; a label and its values can differ by a fraction of a point.
            body = sorted((w for w in words if w["top"] > header_y), key=lambda w: w["top"])
            grouped: list[list[dict]] = []
            for w in body:
                if grouped and abs(w["top"] - grouped[-1][0]["top"]) <= 3:
                    grouped[-1].append(w)
                else:
                    grouped.append([w])
            for items in grouped:
                y = sum(w["top"] for w in items) / len(items)
                label = " ".join(w["text"] for w in sorted(items, key=lambda w: w["x0"]) if w["x1"] < first_column)
                size = APM_SIZES.get(" ".join(label.upper().split()))
                if not size:
                    continue
                # Each line name is centred on its block of rows: take the nearest one.
                near = min(labels, key=lambda lab: abs((lab[0] + lab[1]) / 2 - y), default=None)
                line = _apm_line(near[2]) if near and abs((near[0] + near[1]) / 2 - y) < 60 else None
                if not line:
                    continue
                for w in items:
                    if w["x0"] < first_column:
                        continue
                    status = APM_STATUS.get(w["text"].upper())
                    i = column_for((w["x0"] + w["x1"]) / 2)
                    shift = shift_words[i]["text"]
                    if status and shift in ("1st", "2nd"):
                        rows.append({"date": date_for(i), "shift": shift, "line": line, "size": size, "status": status})
    return rows


def read_apm(page) -> list[dict]:
    """Find today's Empty Receivables PDF on the page, keep a copy, and parse it."""
    from datetime import datetime

    find_links = """() => [...document.querySelectorAll('a[href]')]
        .filter(a => /\\.pdf/i.test(a.href) && /empty/i.test(a.textContent || ''))
        .map(a => a.href)"""
    links: list[str] = []
    for _ in range(30):  # the link can appear a few seconds after load
        links = page.evaluate(find_links)
        if links:
            break
        page.wait_for_timeout(500)
    if not links:
        return []
    response = None
    for _ in range(2):
        try:
            response = page.context.request.get(links[0], timeout=60000)
            if response.ok:
                break
        except Exception:
            response = None
    if response is None or not response.ok:
        return []
    body = response.body()
    try:
        from desk_browser import SHOTS

        folder = SHOTS / "apm"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"empty_receivables_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf").write_bytes(body)
    except OSError:
        pass
    return parse_apm_pdf(body)


def read_its(page) -> list[dict]:
    grid = page.evaluate(
        """() => [...document.querySelectorAll('table tr')].map(r =>
            [...r.children].map(c => [c.innerText, c.colSpan || 1]))"""
    )
    return parse_its_grid([[(text, int(span)) for text, span in row] for row in grid])


# ---- eModal: Empty Return Instructions (all eModal terminals at once) --------
# availability.emodal.com/ViewEmptyReturnInst, signed in. One panel per line
# ("LineName_<CODE>" heading, "Line_div<CODE>" body); in each, a table with a
# size header row (each size spans a 1st and 2nd shift column), a shift row,
# then one row per terminal with OPEN / CLOSED / DUAL ... per cell.

EMODAL_RETURN_URL = "https://availability.emodal.com/ViewEmptyReturnInst"

# Line codes eModal shows -> dashboard names. Unknown codes are kept as typed.
EMODAL_LINES = {
    **LINE_NAMES,
    "MSCU": "MSC", "MEDU": "MSC", "MAEU": "Maersk", "SEAU": "Maersk", "SUDU": "Maersk",
    "CMDU": "CMA CGM", "APLU": "CMA CGM", "ANNU": "CMA CGM", "COSU": "COSCO", "OOLU": "OOCL",
    "EISU": "Evergreen", "EVG": "Evergreen", "HLCU": "Hapag-Lloyd", "HDMU": "HMM",
    "ONEY": "ONE", "YMLU": "Yang Ming", "ZIMU": "ZIM", "WHLC": "Wan Hai", "SMLM": "SM Line",
    "MATS": "Matson",
}

# eModal terminal names -> desk terminal ids (first match wins).
EMODAL_TERMINALS = (
    ("TOTAL TERMINAL", "tti"), ("TTI", "tti"),
    ("PACIFIC CONTAINER", "pct"), ("PCT", "pct"),
    ("PIER A", "piera"), ("PIERA", "piera"), ("SSA", "piera"),
    ("EVERPORT", "ets"), ("ETS", "ets"),
    ("TRAPAC", "trapac"),
    ("ITS", "its"), ("INTERNATIONAL TRANSPORTATION", "its"),
    ("YUSEN", "yti"), ("YTI", "yti"),
    ("FENIX", "fenix"), ("WBCT", "wbct"), ("WEST BASIN", "wbct"),
    ("LBCT", "lbct"), ("APM", "apm"),
)

EMODAL_SIZES = {"20' STD": "twenty", "40' STD": "forty", "40' HC": "forty_hc", "45' HC": "forty_five"}

READ_EMODAL_JS = """() => [...document.querySelectorAll('[id^="LineName_"]')].map(head => {
    const code = head.id.slice('LineName_'.length);
    const body = document.getElementById('Line_div' + code);
    const tables = body ? [...body.querySelectorAll('table')] : [];
    return {
        line: code,
        tables: tables.map(t => [...t.rows].map(r => [...r.cells].map(c =>
            [(c.innerText || c.textContent || '').replace(/\\s+/g, ' ').trim(), c.colSpan || 1]))),
    };
})"""


def emodal_terminal(cell: str) -> str | None:
    """Desk terminal id for an eModal terminal cell ("ITSITS Shift Legend: ..." -> "its")."""
    name = " ".join(cell.split("Shift Legend")[0].split()).upper()
    half = len(name) // 2
    if len(name) % 2 == 0 and name[:half] == name[half:]:
        name = name[:half]  # name and its tooltip title run together
    for key, terminal_id in EMODAL_TERMINALS:
        if name == key or name.startswith(key + " ") or name.startswith(key + "-") or (len(key) > 4 and key in name):
            return terminal_id
    return None


def emodal_status(text: str) -> str | None:
    value = " ".join(text.upper().split())
    if "DUAL" in value:
        return "dual_only"
    if value.startswith("OPEN") or value.startswith("YES"):
        return "receiving"
    if value.startswith("CLOSED") or value.startswith("NO"):
        return "not_receiving"
    return None


def parse_emodal_returns(blocks: list[dict], date: str) -> list[dict]:
    """Rows for the receiving board, each with its "terminal" id."""
    rows: list[dict] = []
    for block in blocks:
        code = str(block.get("line", "")).strip().upper()
        line = EMODAL_LINES.get(code, code)
        if not line:
            continue
        for table in block.get("tables") or []:
            header = next((r for r in table if any(EMODAL_SIZES.get(" ".join(str(c[0]).upper().split())) or "STD" in str(c[0]).upper() for c in r)), None)
            shifts_row = next((r for r in table if r and str(r[0][0]).strip().lower() == "terminal"), None)
            if not header or not shifts_row:
                continue
            shifts = [" ".join(str(c[0]).split()).lower() for c in shifts_row[1:]]
            sizes: list[str | None] = []
            for text, span in header[1:]:
                sizes.extend([EMODAL_SIZES.get(" ".join(str(text).upper().split()))] * max(int(span), 1))
            if len(sizes) != len(shifts):  # colspans not reported: each size has two shifts
                sizes = []
                for text, _span in header[1:]:
                    sizes.extend([EMODAL_SIZES.get(" ".join(str(text).upper().split()))] * 2)
            start = table.index(shifts_row) + 1
            for cells in table[start:]:
                if not cells:
                    continue
                terminal_id = emodal_terminal(str(cells[0][0]))
                if not terminal_id:
                    continue
                for index, (text, _span) in enumerate(cells[1:]):
                    if index >= len(sizes) or index >= len(shifts):
                        break
                    shift = "1st" if shifts[index].startswith("1st") else "2nd" if shifts[index].startswith("2nd") else None
                    status = emodal_status(str(text))
                    if sizes[index] and shift and status:
                        rows.append({"date": date, "shift": shift, "line": line, "size": sizes[index],
                                     "status": status, "terminal": terminal_id})
    return rows


def _emodal_date(page) -> str:
    from datetime import datetime as _dt

    try:
        shown = page.locator('input[name="date"]').first.input_value(timeout=3000)
        return _dt.strptime(shown.strip(), "%m/%d/%Y").strftime("%Y-%m-%d")
    except Exception:
        return ""


def _emodal_wait_for_day(page, log) -> str:
    """Wait until the day's answer is on screen: line sections, or eModal's
    "No Instructions Available". Returns "lines" or "none"."""
    lines = page.locator('[id^="LineName_"]')
    empty = page.get_by_text("No Instructions Available", exact=False)
    for _ in range(90):  # up to 45 s
        try:
            if lines.count() > 0:
                return "lines"
            if empty.first.is_visible():
                return "none"
        except Exception:
            pass
        page.wait_for_timeout(500)
    log(f"empty return instructions: no answer at {(page.url or '').split('?', 1)[0]} ({page.title()!r})")
    raise RuntimeError("Empty Return Instructions showed neither lines nor 'No Instructions Available'")


def read_emodal_returns(page, log=print, days: int = 2, on_day=None) -> list[tuple[str, list[dict]]]:
    """Open Empty Return Instructions for Port of LALB on `page` and read the
    date shown plus the following days (eModal's next-day arrow).

    Returns [(date, rows)] per day; a day eModal shows as "No Instructions
    Available" has no rows. `on_day(date, count)` is called while each day is
    on screen (for a screenshot). eModal may pass through its sign-in
    (sso.emodal.com / sso.cargosprint.com) on the way, so wait for the address
    to come back. `log` gets progress lines (no values typed by the user).
    """

    def where() -> str:
        return (page.url or "").split("?", 1)[0]

    if "ViewEmptyReturnInst" not in (page.url or ""):
        page.goto(EMODAL_RETURN_URL, wait_until="domcontentloaded", timeout=60000)
    try:
        page.wait_for_url("**/ViewEmptyReturnInst**", timeout=45000)
    except Exception:
        log(f"empty return instructions: still at {where()} ({page.title()!r})")
        raise RuntimeError(f"eModal did not open Empty Return Instructions (at {where()})")
    try:
        page.wait_for_load_state("networkidle", timeout=20000)
    except Exception:
        page.wait_for_timeout(2000)
    port = page.locator("select").filter(has=page.locator("option", has_text="Port of LALB")).first
    try:
        port.wait_for(state="attached", timeout=20000)
        chosen = port.evaluate("s => s.options[s.selectedIndex] ? s.options[s.selectedIndex].text : ''") or ""
        if "LALB" not in chosen:
            log(f"empty return instructions: port was {chosen!r}, choosing Port of LALB")
            port.select_option(label="Port of LALB")
            page.wait_for_timeout(3000)
    except Exception as exc:
        log(f"empty return instructions: no port list ({str(exc).splitlines()[0]})")

    out: list[tuple[str, list[dict]]] = []
    for day in range(max(days, 1)):
        if day:
            before = _emodal_date(page)
            page.get_by_text("chevron_right", exact=True).first.click(timeout=10000)
            for _ in range(40):  # the date box changes, then the data reloads
                if _emodal_date(page) != before:
                    break
                page.wait_for_timeout(250)
            page.wait_for_timeout(1500)
        answer = _emodal_wait_for_day(page, log)
        date = _emodal_date(page)
        if not date:
            from datetime import datetime as _dt

            date = _dt.now().strftime("%Y-%m-%d")
        rows = parse_emodal_returns(page.evaluate(READ_EMODAL_JS), date) if answer == "lines" else []
        log(f"empty return instructions: {date}, " + (f"{len(rows)} rows" if answer == "lines" else "no instructions posted"))
        if on_day is not None:
            on_day(date, len(rows) if answer == "lines" else None)
        out.append((date, rows))
    return out


READERS = {"its": read_its, "trapac": read_trapac, "apm": read_apm}


def read_schedule(page, terminal_id: str) -> list[dict]:
    reader = READERS.get(terminal_id)
    return reader(page) if reader else []


def _self_test() -> None:
    grid = [
        [("Empty Receiving 11/12/2026 (Subject to Change)", 11)],
        [("Size", 1), ("20'", 2), ("40' ST", 2), ("40' HC", 2), ("45'", 2), ("Special Eqp'", 2)],
        [("Shift", 1)] + [(s, 1) for s in ["1st", "2nd"] * 5],
        [("YML", 1)] + [(v, 1) for v in ["Yes", "Dual", "No", "Dual", "Yes", "Dual", "Yes", "Dual", "No", "No"]],
        [("XYZ", 1)] + [("Yes", 1)] * 10,
    ]
    rows = parse_its_grid(grid)
    assert len(rows) == 8, rows  # 4 sizes x 2 shifts; special eqp and unknown line skipped
    assert rows[0] == {
        "date": "2026-11-12", "shift": "1st", "line": "Yang Ming", "size": "twenty", "status": "receiving",
    }, rows[0]
    assert rows[1]["status"] == "dual_only" and rows[1]["shift"] == "2nd"
    assert rows[2] == {
        "date": "2026-11-12", "shift": "1st", "line": "Yang Ming", "size": "forty", "status": "not_receiving",
    }, rows[2]
    assert rows[7]["size"] == "forty_five"

    from datetime import date as _date

    blocks = [
        {
            "heading": "LAX EMPTY RECEIVING FOR THURSDAY, NOVEMBER 12TH - SHIFT 2",
            "rows": [
                ["SS LINE", "20SD86", "40SD86", "40SD96", "45SD96", "20RF & 40RF"],
                ["OCEAN NETWORK EXPRESS (ONE)", "DUAL TRANSACTIONS ONLY", "YES", "NO", "YES", "YES"],
                ["SOMEONE ELSE (XXX)", "YES", "YES", "YES", "YES", "YES"],
            ],
        },
        {"heading": "Cookies", "rows": [["Google", "x"]]},
    ]
    rows = parse_trapac_blocks(blocks, today=_date(2026, 11, 12))
    assert len(rows) == 4, rows
    assert rows[0] == {"date": "2026-11-12", "shift": "2nd", "line": "ONE", "size": "twenty", "status": "dual_only"}
    assert rows[2]["size"] == "forty_hc" and rows[2]["status"] == "not_receiving"
    # A January heading seen in December belongs to next year.
    jan = [{"heading": "EMPTY RECEIVING FOR FRIDAY, JANUARY 2ND - SHIFT 1", "rows": blocks[0]["rows"][:2]}]
    assert parse_trapac_blocks(jan, today=_date(2026, 12, 30))[0]["date"] == "2027-01-02"


def _self_test_emodal() -> None:
    assert emodal_terminal("ITSITS Shift Legend: 1st Shift: 07:00 - 17:00") == "its"
    assert emodal_terminal("Total Terminals Intl LLC") == "tti"
    assert emodal_terminal("PIER A") == "piera"
    assert emodal_terminal("Pacific Container Terminal") == "pct"
    assert emodal_terminal("TraPac LLC-Los Angeles") == "trapac"
    assert emodal_terminal("Everport Terminal Services") == "ets"
    assert emodal_terminal("Unknown Place") is None
    sizes = ["20' RF", "20' STD", "40' STD", "40' HC", "45' HC"]
    table = [
        [["", 1]] + [[s, 2] for s in sizes] + [["NOTES", 1]],
        [["Terminal", 1]] + [[x, 1] for x in ["1st Shift", "2nd Shift"] * len(sizes)],
        [["ITSITS Shift Legend: 1st Shift: 07:00 - 17:00", 1]]
        + [[v, 1] for v in ["CLOSED", "CLOSED", "OPEN", "CLOSED", "DUAL ONLY", "OPEN", "CLOSED", "CLOSED", "OPEN", "OPEN"]],
        [["Nowhere", 1]] + [["OPEN", 1]] * 10,
    ]
    rows = parse_emodal_returns([{"line": "CMDU", "tables": [table]}], "2026-11-14")
    assert len(rows) == 8, rows  # reefer skipped, unknown terminal skipped
    assert rows[0] == {"date": "2026-11-14", "shift": "1st", "line": "CMA CGM", "size": "twenty",
                       "status": "receiving", "terminal": "its"}, rows[0]
    assert rows[2]["status"] == "dual_only" and rows[2]["size"] == "forty"
    assert rows[-1]["size"] == "forty_five" and rows[-1]["shift"] == "2nd"
    # Same table without colspans: sizes still line up two shifts each.
    flat = [[[c[0], 1] for c in r] for r in table]
    assert parse_emodal_returns([{"line": "CMDU", "tables": [flat]}], "2026-11-14") == rows
    # Unknown line codes are kept as shown.
    assert parse_emodal_returns([{"line": "BAL", "tables": [table]}], "2026-11-14")[0]["line"] == "BAL"


def _self_test_apm() -> None:
    assert _apm_line("CMA-CGM + USL+ ANL") == "CMA CGM"
    assert _apm_line("MAERSK LINE") == "Maersk"
    assert _apm_line("HYUNDAI") == "HMM"
    assert _apm_line("ONE") == "ONE"
    assert _apm_line("SM LINE") == "SM Line"
    assert _apm_line("PHONE") is None
    assert APM_STATUS["YES-D"] == "dual_only" and APM_STATUS["YES-S"] == "receiving"


if __name__ == "__main__":
    _self_test_apm()
    _self_test_emodal()
    _self_test()
    print("ok")
    sys.exit(0)
