"""Generator for docs/architecture.drawio (Gmail Read Later App).

Built with the drawio skill conventions: source-coloured arrows, reserved
lanes, light-dark() theme colours, grey/dashed future state. Regenerate the
diagram by running this script, then validate with the drawio skill's
scripts/validate.py.

Layout notes:
- Lane y=265 / y=275: manager -> Gmail API batched-read and bulk-write edges.
- Channel x=790 (gap right of the cache box): routes -> authenticator edge.
- Lane y=470 / y=485: OAuth edges into/out of the authenticator.
"""

import xml.etree.ElementTree as ET
from xml.dom import minidom

COLOR_PRIMARY_BLUE = "#0078d4"
COLOR_PRIMARY_BLUE_DARK = "#4da3ff"
COLOR_CONFIG_GOLD = "#bf8f00"
COLOR_CONFIG_GOLD_DARK = "#ffd966"
COLOR_ORCH_PURPLE = "#5b3fbf"
COLOR_ORCH_PURPLE_DARK = "#b59dff"
COLOR_FRONTEND_GREEN = "#34a853"
COLOR_DATASTORE_NAVY = "#003c71"
COLOR_DATASTORE_NAVY_DARK = "#7fb3e6"
COLOR_GATEWAY_ORANGE = "#d04a02"

W, H = 1240, 700

mxfile = ET.Element("mxfile", host="app.diagrams.net", type="device", version="24.0.0")
diagram = ET.SubElement(
    mxfile, "diagram", name="Architecture", id="gmail-read-later-arch"
)
graph = ET.SubElement(
    mxfile.find("diagram"),
    "mxGraphModel",
    dx="1422",
    dy="757",
    grid="0",
    gridSize="10",
    guides="1",
    tooltips="1",
    connect="1",
    arrows="1",
    fold="1",
    page="1",
    pageScale="1",
    pageWidth=str(W),
    pageHeight=str(H),
    math="0",
    shadow="0",
)
root = ET.SubElement(graph, "root")
ET.SubElement(root, "mxCell", id="0")
ET.SubElement(root, "mxCell", id="1", parent="0")
_next = [2]


def cell_id():
    cid = str(_next[0])
    _next[0] += 1
    return cid


def ld(light, dark=None):
    return f"light-dark({light},{dark})" if dark else light


def container(
    x,
    y,
    w,
    h,
    title,
    stroke,
    fill="none",
    fontColor=None,
    fontSize=14,
    fill_dark=None,
    stroke_dark=None,
    fontColor_dark=None,
):
    cid = cell_id()
    fillC = ld(fill, fill_dark)
    strokeC = ld(stroke, stroke_dark)
    fontC = ld(fontColor or stroke, fontColor_dark or stroke_dark)
    style = (
        f"rounded=0;whiteSpace=wrap;html=1;"
        f"fillColor={fillC};strokeColor={strokeC};strokeWidth=2;"
        f"dashed=1;verticalAlign=top;align=left;"
        f"fontColor={fontC};fontSize={fontSize};"
        f"fontStyle=1;spacingTop=8;spacingLeft=12;"
    )
    c = ET.SubElement(
        root, "mxCell", id=cid, value=title, style=style, vertex="1", parent="1"
    )
    ET.SubElement(
        c,
        "mxGeometry",
        x=str(x),
        y=str(y),
        width=str(w),
        height=str(h),
        **{"as": "geometry"},
    )
    return cid


def box(
    x,
    y,
    w,
    h,
    text,
    fill,
    stroke=None,
    fontColor="#ffffff",
    fontSize=12,
    bold=True,
    valign="middle",
    halign="center",
    dashed=False,
    fill_dark=None,
    stroke_dark=None,
    fontColor_dark=None,
):
    cid = cell_id()
    fillC = ld(fill, fill_dark)
    strokeC = ld(stroke or fill, stroke_dark or fill_dark)
    fontC = ld(fontColor, fontColor_dark)
    style = (
        f"rounded=1;whiteSpace=wrap;html=1;"
        f"fillColor={fillC};strokeColor={strokeC};strokeWidth=1;"
        f"{'dashed=1;' if dashed else ''}"
        f"fontColor={fontC};fontSize={fontSize};"
        f"fontStyle={1 if bold else 0};arcSize=10;"
        f"verticalAlign={valign};align={halign};"
        f"spacingTop=0;spacingLeft=0;"
    )
    c = ET.SubElement(
        root,
        "mxCell",
        id=cid,
        value=text.replace("\n", "<br>"),
        style=style,
        vertex="1",
        parent="1",
    )
    ET.SubElement(
        c,
        "mxGeometry",
        x=str(x),
        y=str(y),
        width=str(w),
        height=str(h),
        **{"as": "geometry"},
    )
    return cid


def edge(
    src,
    dst,
    color,
    width=2,
    style="solid",
    label=None,
    waypoints=None,
    exitX=None,
    exitY=None,
    entryX=None,
    entryY=None,
    label_x=None,
    label_y=None,
    color_dark=None,
    jump=False,
    bidirectional=False,
):
    cid = cell_id()
    dash = "dashed=1;" if style == "dashed" else ""
    exit_str = (
        f"exitX={exitX};exitY={exitY};exitDx=0;exitDy=0;" if exitX is not None else ""
    )
    entry_str = (
        f"entryX={entryX};entryY={entryY};entryDx=0;entryDy=0;"
        if entryX is not None
        else ""
    )
    strokeC = ld(color, color_dark)
    start_str = "startArrow=classic;startFill=1;" if bidirectional else ""
    style_str = (
        f"edgeStyle=orthogonalEdgeStyle;rounded=0;orthogonalLoop=0;"
        f"jettySize=auto;html=1;{exit_str}{entry_str}"
        f"strokeColor={strokeC};strokeWidth={width};"
        f"{dash}{'jumpStyle=gap;' if jump else ''}{start_str}"
        f"endArrow=classic;endFill=1;startSize=2;endSize=2;fontSize=10;"
        f"fontColor={strokeC};labelBackgroundColor=#ffffff;"
    )
    value = label or ""
    if label and color_dark:
        value = f'<font color="light-dark(#000000,{color_dark})">{label}</font>'
    c = ET.SubElement(
        root,
        "mxCell",
        id=cid,
        value=value,
        style=style_str,
        edge="1",
        parent="1",
        source=src,
        target=dst,
    )
    geom = ET.SubElement(c, "mxGeometry", relative="1", **{"as": "geometry"})
    if waypoints:
        arr = ET.SubElement(geom, "Array", **{"as": "points"})
        for x, y in waypoints:
            ET.SubElement(arr, "mxPoint", x=str(x), y=str(y))
    if label and (label_x is not None or label_y is not None):
        ET.SubElement(
            geom,
            "mxPoint",
            x=str(label_x or 0),
            y=str(label_y or 0),
            **{"as": "offset"},
        )
    return cid


def desc(text, size=11):
    return f"<span style='font-weight:normal;font-size:{size}px'>" f"{text}</span>"


# --- Title ------------------------------------------------------------------
box(
    40,
    20,
    W - 80,
    46,
    "Gmail Read Later App — Architecture",
    fill="#1f3864",
    fill_dark="#2d4f86",
    fontSize=17,
)

# --- Zones ------------------------------------------------------------------
container(40, 80, 220, 200, "Client", stroke=COLOR_FRONTEND_GREEN)
container(
    320,
    80,
    480,
    460,
    "Flask App — gunicorn on Cloud Run / localhost dev",
    stroke=COLOR_ORCH_PURPLE,
    stroke_dark=COLOR_ORCH_PURPLE_DARK,
)
container(
    880,
    80,
    320,
    460,
    "Google",
    stroke=COLOR_PRIMARY_BLUE,
    stroke_dark=COLOR_PRIMARY_BLUE_DARK,
)

# --- Boxes ------------------------------------------------------------------
browser = box(
    70,
    140,
    160,
    100,
    "<b>Browser</b><br>"
    + desc(
        "Jinja pages + message-management.js (bulk ops, DOM updates); "
        "email body in a sandboxed srcdoc iframe"
    ),
    fill=COLOR_FRONTEND_GREEN,
    bold=False,
)

routes = box(
    410,
    140,
    180,
    90,
    "<b>app.py</b><br>" + desc("Flask routes + JSON API, CSRF, error handling"),
    fill=COLOR_GATEWAY_ORANGE,
    bold=False,
)

manager = box(
    410,
    300,
    180,
    100,
    "<b>gmail_manager.py</b><br>"
    + desc("GmailManager: batching, retries, sanitization"),
    fill=COLOR_ORCH_PURPLE,
    fill_dark=COLOR_ORCH_PURPLE_DARK,
    fontColor_dark="#1a1033",
    bold=False,
)

cache = box(
    630,
    300,
    150,
    100,
    "<b>CacheStore ×3</b><br>"
    + desc("messages / summaries / label counts (TTL, in-memory)"),
    fill=COLOR_DATASTORE_NAVY,
    fill_dark=COLOR_DATASTORE_NAVY_DARK,
    fontColor_dark="#0b2239",
    bold=False,
)

auth = box(
    410,
    440,
    180,
    80,
    "<b>gmail_auth.py</b><br>"
    + desc("OAuth flow, token refresh, token.json / credentials.json"),
    fill=COLOR_CONFIG_GOLD,
    fill_dark=COLOR_CONFIG_GOLD_DARK,
    fontColor_dark="#3d2e00",
    bold=False,
)

gmail_api = box(
    920,
    140,
    240,
    100,
    "<b>Gmail API</b><br>"
    + desc("messages.get / labels.get (batch endpoint), " "batchModify, trash"),
    fill=COLOR_PRIMARY_BLUE,
    bold=False,
)

oauth = box(
    920,
    440,
    240,
    80,
    "<b>Google OAuth 2.0</b><br>" + desc("consent + token endpoints"),
    fill=COLOR_PRIMARY_BLUE,
    bold=False,
)

storage = box(
    920,
    290,
    240,
    90,
    "<b>GCS + Secret Manager</b><br>"
    + desc(
        "token.json in bucket (read/write); client JSON mounted "
        "read-only (deployed only)"
    ),
    fill=COLOR_CONFIG_GOLD,
    fill_dark=COLOR_CONFIG_GOLD_DARK,
    fontColor_dark="#3d2e00",
    bold=False,
)

# --- Future state (unwired; legend carries the meaning) ----------------------
box(
    40,
    580,
    1160,
    56,
    desc(
        "Deferred — Firestore-backed sync worker (Cloud Scheduler + Gmail "
        "history API), sanitized bodies prefetched, FastAPI port. Reasoning "
        'in CLAUDE.md, "Decisions taken and not taken".',
        size=11,
    ),
    fill="#e0e0e0",
    stroke="#9e9e9e",
    fontColor="#555555",
    dashed=True,
    bold=False,
)

# --- Edges (emitted after boxes) ---------------------------------------------
# Browser -> routes, straight lane y=185
edge(
    browser,
    routes,
    color=COLOR_FRONTEND_GREEN,
    label="Browse /<div>bulk actions</div>",
    exitX=1,
    exitY=0.5,
    entryX=0,
    entryY=0.5,
)

# routes -> manager, vertical x=500
edge(
    routes,
    manager,
    color=COLOR_GATEWAY_ORANGE,
    label="Fetch /<div>modify</div>",
    exitX=0.5,
    exitY=1,
    entryX=0.5,
    entryY=0,
)

# manager -> Gmail API: batched reads, lane y=265
edge(
    manager,
    gmail_api,
    color=COLOR_ORCH_PURPLE,
    color_dark=COLOR_ORCH_PURPLE_DARK,
    label="Batched reads (≤10 per call)",
    waypoints=[(450, 265), (1000, 265)],
    exitX=0.222,
    exitY=0,
    entryX=0.333,
    entryY=1,
    jump=True,
    label_x=-100,
)

# manager -> Gmail API: bulk writes, lane y=275
edge(
    manager,
    gmail_api,
    color=COLOR_ORCH_PURPLE,
    color_dark=COLOR_ORCH_PURPLE_DARK,
    label="batchModify / batched trash",
    waypoints=[(530, 275), (1100, 275)],
    exitX=0.667,
    exitY=0,
    entryX=0.75,
    entryY=1,
    label_x=100,
)

# manager <-> cache, lane y=350
edge(
    manager,
    cache,
    color=COLOR_ORCH_PURPLE,
    color_dark=COLOR_ORCH_PURPLE_DARK,
    exitX=1,
    exitY=0.5,
    entryX=0,
    entryY=0.5,
    bidirectional=True,
)

# routes -> auth via channel x=790 (right of cache)
edge(
    routes,
    auth,
    color=COLOR_GATEWAY_ORANGE,
    label="Init Gmail<div>service</div>",
    waypoints=[(790, 210), (790, 485)],
    exitX=1,
    exitY=0.778,
    entryX=1,
    entryY=0.5625,
    label_x=-100,
    label_y=-137,
    jump=True,
)

# auth -> OAuth, lane y=470
edge(
    auth,
    oauth,
    color=COLOR_CONFIG_GOLD,
    color_dark=COLOR_CONFIG_GOLD_DARK,
    label="Exchange / refresh tokens",
    exitX=1,
    exitY=0.375,
    entryX=0,
    entryY=0.375,
)

# auth <-> token/secret storage via lane y=420 (below manager, above auth)
edge(
    auth,
    storage,
    color=COLOR_CONFIG_GOLD,
    color_dark=COLOR_CONFIG_GOLD_DARK,
    label="Load / save token",
    waypoints=[(500, 420), (1040, 420)],
    exitX=0.5,
    exitY=0,
    entryX=0.5,
    entryY=1,
    bidirectional=True,
    jump=True,
)

# --- Legend -------------------------------------------------------------------
box(
    40,
    650,
    340,
    22,
    desc("Legend: grey/dashed = planned future state", 10),
    fill="none",
    stroke="none",
    fontColor="#666666",
    fontColor_dark="#aaaaaa",
    bold=False,
    halign="left",
)

# --- Write -------------------------------------------------------------------
xml_bytes = ET.tostring(mxfile, encoding="utf-8")
pretty = minidom.parseString(xml_bytes).toprettyxml(indent="  ")
import os

out_path = os.path.join(os.path.dirname(__file__), "architecture.drawio")
with open(out_path, "w") as f:
    f.write(pretty)
print(f"Wrote {out_path}")
print(f"Cells: {_next[0] - 2}")
