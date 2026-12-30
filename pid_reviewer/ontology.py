"""Ontology graph (Drawing, LineRun, Equipment, Instrument, Valve, Nozzle, OPC) and the checks built on it."""
from __future__ import annotations

import math
import re
from collections import defaultdict
from pathlib import Path

from .rules_engine import Finding, sheet_unit

C1, C2 = "1. Connectivity & routing", "2. Tagging & numbering"
C3, C4 = "3. Piping & spec", "4. Control & safety"
TOL = 4.0      # pt: end points closer than this are joined (also bridges dashed signals)
REACH = 30.0   # pt: how close a symbol or label must be to count as attached


def _d(x, y, s):
    x0, y0, x1, y1 = s
    dx, dy = x1 - x0, y1 - y0
    t = max(0, min(1, ((x - x0) * dx + (y - y0) * dy) / (dx * dx + dy * dy or 1)))
    return math.hypot(x - x0 - t * dx, y - y0 - t * dy)


def _norm(s):
    return re.sub(r"[^A-Z0-9]", "", s.upper())


class Net:
    """Connected line work of one sheet. Crossing lines are not joined; in-line valves are bridged."""

    def __init__(self, sh):
        w, h = sh.width, sh.height
        self.segs = [s for s in (sh.index.segs if sh.index else [])
                     if abs(s[2] - s[0]) < .8 * w and abs(s[3] - s[1]) < .8 * h]  # drop the frame
        parent = list(range(len(self.segs)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        grid = defaultdict(list)
        for i, (x0, y0, x1, y1) in enumerate(self.segs):
            for gx in range(int(min(x0, x1) - TOL) // 40, int(max(x0, x1) + TOL) // 40 + 1):
                for gy in range(int(min(y0, y1) - TOL) // 40, int(max(y0, y1) + TOL) // 40 + 1):
                    grid[gx, gy].append(i)
        self.free = []  # (x, y, segment) ends that touch nothing
        for i, s in enumerate(self.segs):
            for x, y in (s[:2], s[2:]):
                hit = [j for j in grid[int(x) // 40, int(y) // 40] if j != i and _d(x, y, self.segs[j]) <= TOL]
                for j in hit:
                    parent[find(i)] = find(j)
                if not hit:
                    self.free.append((x, y, i))
        for vx, vy, vw, vh in sh.valves:
            near = [i for i, s in enumerate(self.segs) if _d(vx, vy, s) <= max(vw, vh) / 2 + TOL]
            for i in near[1:]:
                parent[find(i)] = find(near[0])
        self.of = [find(i) for i in range(len(self.segs))]

    def at(self, x, y, reach=REACH):
        best = min(((_d(x, y, s), i) for i, s in enumerate(self.segs)), default=(reach + 1, 0))
        return self.of[best[1]] if best[0] <= reach else None


def analyse(sheets) -> tuple[list[Finding], list[list[str]]]:
    out, triples = [], []
    sheets = [s for s in sheets if s.has_text]

    def add(sh, rule, group, sev, tag, msg, ev=""):
        out.append(Finding(rule, group, sev, sh.sheet_id, sh.file, sh.page, tag, msg, ev))

    tags = defaultdict(list)  # (kind, unit, tag) -> sheets
    for sh in sheets:
        net = Net(sh)

        def near(x, y, rx, reach=REACH):
            return any(re.search(rx, t.text.upper()) and math.hypot(t.cx - x, t.cy - y) <= reach for t in sh.lines)

        runs = defaultdict(list)  # net id -> line numbers
        for ln in sh.line_nos:
            n = net.at(ln.x, ln.y, 20)
            if n is not None:
                runs[n].append(ln)

        def run_name(n):
            return "/".join(sorted({l.key for l in runs.get(n, [])})) or f"run@{n}"

        items = ([("Equipment", e.tag, e.x, e.y) for e in sh.equipment] +
                 [("Instrument", i.tag, i.x, i.y) for i in sh.instruments] +
                 [("Nozzle", z.tag, z.x, z.y) for z in sh.nozzles] +
                 [("OPC", f"{o.direction} {o.ref}", o.x, o.y) for o in sh.offpage] +
                 [("Valve", f"valve@{v[0]:.0f},{v[1]:.0f}", v[0], v[1]) for v in sh.valves])
        members = defaultdict(list)
        for kind, tag, x, y in items:
            triples.append([sh.sheet_id, "contains", f"{kind}:{tag}"])
            n = net.at(x, y)
            if n is not None:
                members[n].append((kind, tag, x, y))
                triples.append([f"{sh.sheet_id}:{kind}:{tag}", "connectedTo", f"{sh.sheet_id}:{run_name(n)}"])
            if kind in ("Equipment", "Instrument") and not (kind == "Equipment" and re.match(r"(TO|FROM)\b", tag)):
                tags[kind, sheet_unit(sh) if kind == "Instrument" else "", tag].append(sh)

        # 1. orphans, dangling ends, flow arrows
        for it in sh.instruments:
            n = net.at(it.x, it.y)
            if n is None or (not runs.get(n) and len(members[n]) < 2):
                add(sh, "INSTRUMENT_NOT_CONNECTED", C1, "Review", it.tag, "No path from this instrument to a pipe, vessel or loop.")
        ends = [(x, y) for _, _, x, y in items]
        for x, y, i in net.free:
            n = net.of[i]
            if runs.get(n) and not any(math.hypot(x - a, y - b) <= REACH for a, b in ends) \
                    and not any(math.hypot(x - o.x, y - o.y) <= 80 for o in sh.offpage) \
                    and not near(x, y, r"CAP|BLIND|PLUG|DRAIN|VENT|ATM|SEWER|FUNNEL", 45):
                add(sh, "DANGLING_LINE", C1, "Medium", run_name(n), "Line end has no nozzle, cap, drain, vent or connector.", f"at ({x:.0f},{y:.0f})")
        for n, lns in runs.items():
            arrows = [(x, y, dx, dy) for x, y, dx, dy in sh.arrows if net.at(x, y, 6) == n]
            if not arrows:
                add(sh, "NO_FLOW_ARROW", C1, "Low", run_name(n), "No flow arrow found on this line run.", lns[0].raw)
            tee = any(k != "Valve" for k, *_ in members[n])
            for k, (x, y, dx, dy) in enumerate(arrows):
                for a, b, ex, ey in arrows[k + 1:]:
                    collinear = abs((a - x) * dy - (b - y) * dx) < 3
                    if collinear and dx * ex + dy * ey < -.9 and not tee:
                        add(sh, "OPPOSING_FLOW_ARROWS", C1, "Medium", run_name(n), "Arrows point in opposite directions on one run.", f"({x:.0f},{y:.0f}) / ({a:.0f},{b:.0f})")

        # 3. spec breaks and reducers
        for n, lns in runs.items():
            brk = any(net.at(t.cx, t.cy) == n and re.search(r"SPEC\s*BREAK|\bSB\b", t.text.upper()) for t in sh.lines)
            for attr, label in (("spec", "piping class"), ("fluid", "fluid service")):
                vals = {getattr(l, attr) for l in lns if getattr(l, attr)}
                if len(vals) > 1 and not brk:
                    add(sh, f"UNMARKED_{attr.upper()}_BREAK", C3, "High", run_name(n), f"Connected run changes {label} with no spec break flag.", ", ".join(sorted(vals)))
            sizes = {l.size for l in lns}
            red = any(net.at(t.cx, t.cy) == n and re.search(r"\bRED\b|\d\s*\"?\s*X\s*\d", t.text.upper()) for t in sh.lines)
            if len(sizes) > 1 and not red:
                add(sh, "SIZE_CHANGE_NO_REDUCER", C3, "Review", run_name(n), "Connected run changes size; no reducer label found (symbol shapes are not recognised).", ", ".join(sorted(sizes)))

        # 3/4. valve positions, fail action, relief path, drains and vents
        pos = r"\b(NO|NC|LO|LC|CSO|CSC)\b"
        for vx, vy, *_ in sh.valves:
            if near(vx, vy, r"DRAIN|VENT|BY-?PASS", 50) and not near(vx, vy, pos):
                add(sh, "VALVE_POSITION_MISSING", C3, "Medium", "-", "Drain, vent or bypass valve has no NO/NC/LO/LC label.", f"at ({vx:.0f},{vy:.0f})")
        for it in sh.instruments:
            if re.fullmatch(r"(FV|LV|PV|TV|XV|HV|SDV|BDV|[FLPT]CV)", it.func) and it.func != "HV" \
                    and not near(it.x, it.y, r"\b(FO|FC|FL)\b|FAIL", 45):
                add(sh, "FAIL_POSITION_MISSING", C4, "High", it.tag, "Automated valve has no FO/FC/FL indicator.")
            if it.func in ("PSV", "PRV", "TSV"):
                n = net.at(it.x, it.y)
                for k, tag, x, y in members.get(n, []):
                    if k == "Valve" and math.hypot(x - it.x, y - it.y) < 150 and not near(x, y, r"\b(LO|CSO)\b"):
                        add(sh, "RELIEF_PATH_NOT_LOCKED_OPEN", C4, "High", it.tag, "Valve near the relief device on the same run is not marked LO/CSO.", tag)
        for t in sh.lines:
            if len(t.text) < 20 and re.search(r"\b(DRAIN|VENT)\b", t.text.upper()):
                missing = [name for name, ok in (
                    ("valve", any(math.hypot(v[0] - t.cx, v[1] - t.cy) < 60 for v in sh.valves)),
                    ("blind/plug/cap", near(t.cx, t.cy, r"BLIND|PLUG|CAP", 60))) if not ok]
                if missing:
                    add(sh, "DRAIN_VENT_INCOMPLETE", C4, "Review", t.text, f"Drain/vent detail: no {' or '.join(missing)} found nearby (verify if closed drain).")

        # 2. loop numbers and function letters
        loops = defaultdict(set)
        for i in sh.instruments:
            loops[i.func[0], i.num].add(i.func)
        for i in sh.instruments:
            f, mine = i.func, loops[i.func[0], i.num]
            if len(f) > 1 and f.endswith("T") and len(mine) == 1:
                for (first, num), others in loops.items():
                    if first == f[0] and num != i.num and any("C" in o for o in others) and not any(o.endswith("T") for o in others):
                        add(sh, "LOOP_NUMBER_MISMATCH", C2, "Medium", i.tag, f"Possible loop mismatch with controller number {num}.", ", ".join(sorted(others)))
                if f == "PT":
                    add(sh, "CHECK_ISA_LETTERS", C2, "Review", i.tag, "PT with no receiver in its loop. If it is a local gauge use PI/PG.")
        funcs = {i.func for i in sh.instruments}
        for f in "FLPT":
            if {f + "V", f + "CV"} <= funcs:
                add(sh, "VALVE_LETTERS_INCONSISTENT", C2, "Low", f + "V", f"Both {f}V and {f}CV are used; check the legend.")

    # 2. duplicates
    for (kind, _, tag), where in tags.items():
        if len(where) > 1:
            add(where[0], "DUPLICATE_TAG", C2, "High" if len({s.sheet_id for s in where}) == 1 else "Review", tag,
                f"{kind} tag appears {len(where)} times.", ", ".join(s.sheet_id for s in where))

    # 1. off-page connectors, matched sheet to sheet (works inside one multi-page PDF too)
    def is_sheet(ref, s):
        r, stem = _norm(ref), _norm(Path(s.file).stem)
        return r == _norm(s.sheet_id) or r == stem or r in _norm(s.titleblock)

    for sh in sheets:
        for op in sh.offpage:
            targets = [t for t in sheets if t is not sh and is_sheet(op.ref, t)]
            if not targets:
                add(sh, "OPC_TARGET_SHEET_MISSING", C1, "Medium", op.ref, "Referenced sheet is not in this batch.", op.text)
                continue
            back = [(t, o) for t in targets for o in t.offpage if is_sheet(o.ref, sh) and o.direction != op.direction]
            if not back:
                add(sh, "OPC_NO_MATCH", C1, "High", op.ref, "No matching connector on the target sheet points back here.", op.text)
                continue
            triples.append([f"{sh.sheet_id}:{op.text}", "continuesOn", back[0][0].sheet_id])
            key = op.near_line_key
            if key and all(o.near_line_key != key for _, o in back):
                add(sh, "OPC_LINE_OR_SERVICE_MISMATCH", C1, "High", key, "Matching connector carries a different line number or service.",
                    ", ".join(str(o.near_line_key) for _, o in back))
            elif key:
                a = {l.size for l in sh.line_nos if l.key == key}
                b = {l.size for t, _ in back for l in t.line_nos if l.key == key}
                if a != b:
                    add(sh, "OPC_SIZE_MISMATCH", C1, "High", key, "Line size differs across the connector.", f"{sorted(a)} / {sorted(b)}")
    return out, triples
