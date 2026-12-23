"""A state-diagram generator for AscEE.

The diagram is described as objects (boxes on a column / row grid, edges
between box borders, free text, legend lines, attribute lines) and rendered
to an ASCII drawing that `ascee` turns into a PNG or SVG.  Nothing is placed
in absolute character coordinates by the author: every position is given
relative to a box, so the layout follows the box size, which is computed
from the text once every box is known.

    from fsm_diagram import Diagram

    d = Diagram("My machine")
    d.box("IDLE", col=0, row=0, lines=["IDLE", "0", "flags 00"])
    d.box("RUN",  col=1, row=0, lines=["RUN", "1"], attr="{hl}")
    d.arrow("IDLE", "RUN", "go")                    # neighbours in a row
    d.edge(["RUN.bottom", "y:RUN.bottom+2", "x:IDLE.cx", "IDLE.bottom"],
           label=("done", "x:IDLE.cx+3", "y:IDLE.bottom+1"))
    d.note("A legend line under the drawing.")
    d.attr("{:BOX blend cC0C0FF cE0E0FF text cBLK border cBLK radius 8}")
    d.write("my_machine.txt")

Boxes
-----
A box sits at a grid position (col, row); columns are `box width + col_gap`
apart and rows `box height + row_gap`.  All boxes share one size: the width
is the longest text line plus two spaces of margin on each side and the
border, the height is the most lines plus the border (three lines at
least).  A box's `lines` are its visible text, centred; a box with two lines
in a three-line box gets them on the bottom two lines wrapped in '^' (AscEE
raises such text by half a line, so the pair sits centred), and the width
allows for the '^'.  A box with one line shows it in the middle.  `attr` is
an AscEE tag such as "{hl}" that styles the box and does not show; it goes
on a free line, or after the shortest line when there is none.

Anchors and expressions
-----------------------
A border anchor is "NAME.side" or "NAME.side+n" / "NAME.side-n" with side
one of top, bottom (n shifts along the side from the centre column) or
left, right (n shifts from the centre row).  It names the border cell an
edge leaves or reaches.

A coordinate expression is "NAME.cx", "NAME.cy", "NAME.left", "NAME.right",
"NAME.top" or "NAME.bottom", optionally "+n" / "-n": the centre column or
row, or the border column or row, of a box.  Positions are written as a
pair of expressions ("x:...", "y:..."), and an edge corner may give only
the coordinate that changes.

Edges
-----
An edge is an orthogonal polyline: the first and last items of its path are
border anchors, the items between are corners.  A corner "x:EXPR" keeps the
previous point's row and moves to that column, "y:EXPR" keeps the column
and moves to that row, so consecutive points always share a row or a
column.  The end with `head` (the last point by default) gets an arrow head
in the cell just outside the border and leaves the border alone; an end
without a head turns the border cell into '+' so the line is drawn right up
to the box.  Where a horizontal line crosses a vertical one the '|' is kept
(AscEE's non-connected crossing).  Two edges may not otherwise share a
cell, and text may not overlap anything: both are errors, so a layout that
renders is a layout with nothing hidden.

Labels
------
A plain string label is centred above the edge's longest horizontal
segment (`label_pos="below"` puts it under it).  A tuple
(text, "x:EXPR", "y:EXPR") places the text's first character there.

Output
------
`write(path)` produces the drawing with an optional <h2> title on top, the
legend lines (`note`) under the drawing, and the attribute lines (`attr`)
last, at the first column; `render(path)` also runs `ascee` on it.
"""

import re
import subprocess

# The AscEE box border: rounded corners, '-' top and bottom, '|' sides.
CORNERS = ("/", "\\", "\\", "/")              # top-left, top-right, bottom-left, bottom-right

# The arrow head for the direction a segment travels in.
HEADS = {(1, 0): ">", (-1, 0): "<", (0, 1): "v", (0, -1): "^"}

_ANCHOR = re.compile(r"^(\w+)\.(top|bottom|left|right)([+-]\d+)?$")
_EXPR = re.compile(r"^(\w+)\.(cx|cy|left|right|top|bottom)([+-]\d+)?$")


class Box:
    """A state: its grid position, its text lines and an optional tag."""

    def __init__(self, name, col, row, lines, attr=None):
        self.name = name
        self.col = col
        self.row = row
        self.lines = [s for s in lines if s]
        self.attr = attr
        self.x = self.y = None                 # the top-left border cell, set by the layout

    def text_width(self):
        """The width the box needs inside its border for this text."""
        pair = len(self.lines) == 2            # the two-line case adds '^' on both sides
        w = max((len(s) + (2 if pair else 0) for s in self.lines), default=0) + 4
        if self.attr and len(self.lines) >= 3:
            # the tag shares the shortest line: text, a space, the tag, inside the margins
            w = max(w, min(len(s) for s in self.lines) + 1 + len(self.attr) + 4)
        return w


class Edge:
    """A transition: a path of anchors and corners, the arrow-head end, a label."""

    def __init__(self, path, head="end", label=None, label_pos="above"):
        assert len(path) >= 2, "an edge needs a start and an end anchor"
        assert head in ("end", "start", "both", None)
        self.path = path
        self.head = head
        self.label = label
        self.label_pos = label_pos


class Diagram:
    """The drawing: boxes on a grid, edges, text, legend and attribute lines."""

    def __init__(self, title=None, col_gap=11, row_gap=4, min_box_width=0):
        self.title = title
        self.col_gap = col_gap                 # cells between two boxes of a row
        self.row_gap = row_gap                 # lines between two rows of boxes
        self.min_box_width = min_box_width
        self.boxes = {}
        self.edges = []
        self.texts = []                        # (xexpr, yexpr, string)
        self.notes = []                        # legend lines under the drawing
        self.attrs = []                        # attribute lines at the very end
        self.bw = self.bh = None

    # ---- the description -------------------------------------------------

    def box(self, name, col, row, lines, attr=None):
        assert name not in self.boxes, f"box {name} defined twice"
        self.boxes[name] = Box(name, col, row, lines, attr)

    def edge(self, path, head="end", label=None, label_pos="above"):
        self.edges.append(Edge(path, head, label, label_pos))

    def arrow(self, src, dst, label=None):
        """A straight arrow between two boxes of one row, next to each other."""
        a, b = self.boxes[src], self.boxes[dst]
        assert a.row == b.row and abs(a.col - b.col) == 1, f"{src} -> {dst} are not row neighbours"
        if a.col < b.col:
            self.edge([f"{src}.right", f"{dst}.left"], label=label)
        else:
            self.edge([f"{src}.left", f"{dst}.right"], label=label)

    def text(self, xexpr, yexpr, s):
        """Free text with its first character at the position given."""
        self.texts.append((xexpr, yexpr, s))

    def note(self, s):
        self.notes.append(s)

    def attr(self, s):
        self.attrs.append(s)

    # ---- the layout --------------------------------------------------------

    def _layout(self):
        """The box size from the text, then every box's top-left cell."""
        boxes = self.boxes.values()
        self.bw = max(max((b.text_width() for b in boxes), default=0) + 2, self.min_box_width)
        self.bh = max(max((len(b.lines) for b in boxes), default=1), 3) + 2
        for b in boxes:
            b.x = b.col * (self.bw + self.col_gap)
            b.y = b.row * (self.bh + self.row_gap)

    def _coord(self, expr):
        """A coordinate expression (or an int) to a grid column or row."""
        if isinstance(expr, int):
            return expr
        expr = expr.strip()
        if expr[:2] in ("x:", "y:"):           # the prefix of a position pair is allowed here
            expr = expr[2:]
        m = _EXPR.match(expr.strip())
        assert m, f"bad coordinate expression {expr!r}"
        b = self.boxes[m.group(1)]
        off = int(m.group(3) or 0)
        base = {"cx": b.x + self.bw // 2, "cy": b.y + self.bh // 2,
                "left": b.x, "right": b.x + self.bw - 1,
                "top": b.y, "bottom": b.y + self.bh - 1}[m.group(2)]
        return base + off

    def _anchor(self, spec):
        """A border anchor to (x, y, outward direction)."""
        m = _ANCHOR.match(spec.strip())
        assert m, f"bad anchor {spec!r}"
        b = self.boxes[m.group(1)]
        side, off = m.group(2), int(m.group(3) or 0)
        cx, cy = b.x + self.bw // 2, b.y + self.bh // 2
        if side == "top":
            return cx + off, b.y, (0, -1)
        if side == "bottom":
            return cx + off, b.y + self.bh - 1, (0, 1)
        if side == "left":
            return b.x, cy + off, (-1, 0)
        return b.x + self.bw - 1, cy + off, (1, 0)

    def _points(self, edge):
        """An edge's path resolved to absolute points, orthogonal by construction."""
        x0, y0, _ = self._anchor(edge.path[0])
        pts = [(x0, y0)]
        for item in edge.path[1:-1]:
            kind, _, expr = item.partition(":")
            x, y = pts[-1]
            if kind.strip() == "x":
                pts.append((self._coord(expr), y))
            elif kind.strip() == "y":
                pts.append((x, self._coord(expr)))
            else:
                raise AssertionError(f"a corner is 'x:EXPR' or 'y:EXPR', not {item!r}")
        xe, ye, _ = self._anchor(edge.path[-1])
        xl, yl = pts[-1]
        if xl != xe and yl != ye:
            raise AssertionError(f"edge {edge.path}: the last corner ({xl},{yl}) is not in line with {edge.path[-1]}")
        pts.append((xe, ye))
        for (xa, ya), (xb, yb) in zip(pts, pts[1:]):
            assert xa == xb or ya == yb, f"edge {edge.path}: ({xa},{ya}) -> ({xb},{yb}) is not orthogonal"
            assert (xa, ya) != (xb, yb), f"edge {edge.path}: a zero-length segment"
        return pts

    # ---- the rendering -----------------------------------------------------

    def render_lines(self):
        """The drawing as a list of strings (without title, notes and attributes)."""
        self._layout()
        ops = []                               # (x, y, char, kind): kind = box | line | corner | head | text

        for b in self.boxes.values():
            ops += self._box_ops(b)
        for e in self.edges:
            ops += self._edge_ops(e)
        for xexpr, yexpr, s in self.texts:
            x, y = self._coord(xexpr), self._coord(yexpr)
            ops += [(x + i, y, ch, "text") for i, ch in enumerate(s)]

        # The canvas: everything shifted so that the drawing starts at column 0,
        # line 0, with one empty column and line of margin.
        minx = min(x for x, _, _, _ in ops)
        miny = min(y for _, y, _, _ in ops)
        maxx = max(x for x, _, _, _ in ops)
        maxy = max(y for _, y, _, _ in ops)
        W, H = maxx - minx + 3, maxy - miny + 3
        C = [[" "] * W for _ in range(H)]
        kinds = [[None] * W for _ in range(H)]

        def put(x, y, ch, kind):
            x, y = x - minx + 1, y - miny + 1
            old, oldkind = C[y][x], kinds[y][x]
            if old == " ":
                C[y][x], kinds[y][x] = ch, kind
                return
            if kind == "line" and oldkind == "line" and {old, ch} == {"-", "|"}:
                C[y][x] = "|"                  # a crossing: the vertical line shows through
                return
            if kind in ("corner", "head") and oldkind == "box":
                if kind == "corner" and old in "-|":
                    C[y][x], kinds[y][x] = "+", "corner"  # a line meets the border
                    return
            raise SystemExit(f"collision at column {x}, line {y}: {old!r} ({oldkind}) under {ch!r} ({kind})")

        # Boxes first, then the lines (their ends change border cells), text last so
        # that any overlap with a line is reported.
        for kind_order in ("box", "corner", "line", "head", "text"):
            for x, y, ch, kind in ops:
                if kind == kind_order:
                    put(x, y, ch, kind)
        return ["".join(r).rstrip() for r in C]

    def _box_ops(self, b):
        """The border and the text of one box."""
        bw, bh = self.bw, self.bh
        ops = []
        ops.append((b.x, b.y, CORNERS[0], "box"))
        ops.append((b.x + bw - 1, b.y, CORNERS[1], "box"))
        ops.append((b.x, b.y + bh - 1, CORNERS[2], "box"))
        ops.append((b.x + bw - 1, b.y + bh - 1, CORNERS[3], "box"))
        for i in range(1, bw - 1):
            ops.append((b.x + i, b.y, "-", "box"))
            ops.append((b.x + i, b.y + bh - 1, "-", "box"))
        for k in range(1, bh - 1):
            ops.append((b.x, b.y + k, "|", "box"))
            ops.append((b.x + bw - 1, b.y + k, "|", "box"))

        inner_lines = bh - 2
        inner = bw - 2
        lines = list(b.lines)
        rows = {}                               # inner line index -> text
        if len(lines) == 2 and inner_lines == 3:
            rows[1] = "^" + lines[0] + "^"      # the bottom two lines, raised half a line each
            rows[2] = "^" + lines[1] + "^"
        else:
            first = (inner_lines - len(lines)) // 2
            for i, s in enumerate(lines):
                rows[first + i] = s
        if b.attr:
            free = [k for k in range(inner_lines) if k not in rows]
            if free:
                rows[free[0]] = b.attr
            else:
                k = min(rows, key=lambda k: len(rows[k]))
                rows[k] = rows[k] + " " + b.attr
        for k, s in rows.items():
            pad = (inner - len(s)) // 2
            for i, ch in enumerate(s):
                ops.append((b.x + 1 + pad + i, b.y + 1 + k, ch, "box"))
        return ops

    def _edge_ops(self, e):
        """The segments, corners, heads and label of one edge."""
        pts = self._points(e)
        ops = []
        n = len(pts)
        head_start = e.head in ("start", "both")
        head_end = e.head in ("end", "both")

        # The ends: a '+' on the border for a plain end, an arrow head just outside
        # the border for a head.  The head cell is the segment cell next to the
        # border, so that segment is drawn one cell short.
        def step(a, b):
            dx, dy = b[0] - a[0], b[1] - a[1]
            return (dx > 0) - (dx < 0), (dy > 0) - (dy < 0)

        trims = [[0, 0] for _ in range(n - 1)]  # cells to leave off each segment's (start, end)
        if head_start:
            d = step(pts[0], pts[1])
            ops.append((pts[0][0] + d[0], pts[0][1] + d[1], HEADS[(-d[0], -d[1])], "head"))
            trims[0][0] = 1
        else:
            ops.append((pts[0][0], pts[0][1], "+", "corner"))
        if head_end:
            d = step(pts[-2], pts[-1])
            ops.append((pts[-1][0] - d[0], pts[-1][1] - d[1], HEADS[d], "head"))
            trims[-1][1] = 1
        else:
            ops.append((pts[-1][0], pts[-1][1], "+", "corner"))
        for p in pts[1:-1]:
            ops.append((p[0], p[1], "+", "corner"))

        # The segments, without their end points (anchors, corners or heads).
        for i, (a, b) in enumerate(zip(pts, pts[1:])):
            dx, dy = step(a, b)
            ch = "-" if dy == 0 else "|"
            length = abs(b[0] - a[0]) + abs(b[1] - a[1])
            for k in range(1 + trims[i][0], length - trims[i][1]):
                ops.append((a[0] + k * dx, a[1] + k * dy, ch, "line"))

        # The label.
        if e.label is not None:
            if isinstance(e.label, tuple):
                s, xexpr, yexpr = e.label
                x, y = self._coord(xexpr), self._coord(yexpr)
            else:
                s = e.label
                # the longest horizontal segment, the text centred over its interior
                best = None
                for a, b in zip(pts, pts[1:]):
                    if a[1] == b[1] and (best is None or abs(b[0] - a[0]) > abs(best[1][0] - best[0][0])):
                        best = (a, b)
                assert best is not None, f"edge {e.path}: a plain label needs a horizontal segment"
                x0, x1 = sorted((best[0][0], best[1][0]))
                x = x0 + 1 + (x1 - x0 - 1 - len(s)) // 2
                y = best[0][1] + (-1 if e.label_pos == "above" else 1)
            if s:
                ops += [(x + i, y, ch, "text") for i, ch in enumerate(s)]
        return ops

    # ---- the output --------------------------------------------------------

    def write(self, path):
        """The AscEE text file: title, drawing, legend, attributes."""
        out = []
        if self.title:
            out += ["", f"  <h2>{self.title}</h2>"]
        out += self.render_lines()
        if self.notes:
            out += [""] + ["  " + s for s in self.notes]
        if self.attrs:
            out += [""] + list(self.attrs)
        open(path, "w").write("\n".join(out) + "\n")
        return path

    def render(self, path, theme="light"):
        """write(), then ascee: the PNG lands next to the text file."""
        self.write(path)
        subprocess.run(["ascee", "-t", theme, path], check=True)
