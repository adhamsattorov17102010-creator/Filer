# SPDX-License-Identifier: AGPL-3.0-or-later
"""Local WGS84 viewports, GeoJSON annotations and approximate spherical distances."""

from tasks import F, f, file, require, pdf, report, output, io, json, math, re, rect
from pypdf import PdfReader
from structure import array, resolve
from dataclasses import dataclass

KEY = "FolioGeometry"


def validate(xy):
    require(
        isinstance(xy, (list, tuple)) and len(xy) >= 2, "Use longitude,latitude pairs."
    )
    x, y = map(float, xy[:2])
    require(
        -180 <= x <= 180 and -90 <= y <= 90,
        "Coordinates must use longitude from −180 to 180 and latitude from −90 to 90.",
    )
    return [x, y]


def parse(value):
    return [
        validate(pair.split(","))
        for pair in re.split(r"[\s;]+", re.sub(r"\s*,\s*", ",", value.strip()))
        if pair
    ]


def dist(a, b):
    x, y, u, v = map(math.radians, a + b)
    return 12742 * math.asin(
        min(
            1,
            math.sqrt(
                math.sin((v - y) / 2) ** 2
                + math.cos(y) * math.cos(v) * math.sin((u - x) / 2) ** 2
            ),
        )
    )


def feature(typ, coords, props=None):
    return {
        "type": "Feature",
        "geometry": {"type": typ, "coordinates": coords},
        "properties": props or {},
    }


def geographic(path):
    name = file(path)
    require(name.stat().st_size <= 16_000_000, "Choose a GeoJSON file below 16 MB.")
    obj = json.loads(name.read_text(encoding="utf-8-sig"))
    if obj.get("type") == "FeatureCollection":
        items = obj["features"]
    elif obj.get("type") == "Feature":
        items = [obj]
    else:
        items = [{"type": "Feature", "geometry": obj, "properties": {}}]
    total = 0
    for item in items:
        geom = item.get("geometry") or {}
        props = item.get("properties") or {}
        require(
            isinstance(props, dict),
            "Each feature must use an object for its properties.",
        )
        kind = geom.get("type", "")
        typ = kind.removeprefix("Multi")
        require(
            typ in ("Point", "LineString", "Polygon"),
            "Choose points, lines, polygons or multi-part versions of these geometries.",
        )
        coords = geom["coordinates"]
        for part in coords if kind.startswith("Multi") else [coords]:
            if typ == "Point":
                points = validate(part)
                total += 1
            elif typ == "LineString":
                points = [validate(p) for p in part]
                require(len(points) >= 2, "Each line needs at least two points.")
                total += len(points)
            else:
                points = [[validate(p) for p in ring] for ring in part]
                require(
                    points and all(len(r) >= 4 and r[0] == r[-1] for r in points),
                    "Use closed polygon rings.",
                )
                total += sum(map(len, points))
            require(total <= 50000, "Reduce this map to 50,000 vertices or fewer.")
            yield feature(typ, points, props)


def views(d, p):
    pg = PdfReader(io.BytesIO(F.snap(d)), strict=False).pages[p.number]
    result = []
    for vp in array(pg.get("/VP")):
        val = resolve(vp)
        m = resolve(val.get("/Measure"))
        if not isinstance(m, dict) or "/GPTS" not in m:
            continue
        gcs = resolve(m.get("/GCS", {}))
        pts = list(map(float, m["/GPTS"]))
        local = list(
            map(float, m.get("/LPTS") and m["/LPTS"] or [0, 0, 0, 1, 1, 1, 1, 0])
        )
        box = f.Rect(list(map(float, val["/BBox"]))) * p.transformation_matrix
        result.append(
            dict(
                name=str(val.get("/Name", "Map")),
                rectangle=list(box),
                epsg=int(gcs.get("/EPSG") or 0),
                projection=str(gcs.get("/Type", "")),
                local=[list(v) for v in zip(local[::2], local[1::2])],
                wgs84=[[x, y] for y, x in zip(pts[::2], pts[1::2])],
            )
        )
    return result


def calibrate(d, p, a, coords):
    require(
        len(coords) == 2,
        "Enter southwest then northeast corners as two longitude,latitude pairs.",
    )
    (west, south), (east, north) = coords
    require(
        west < east and south < north and east - west < 180,
        "Use a north-up region less than 180 degrees wide with increasing longitudes and latitudes.",
    )
    require(
        p.rotation == 0, "Calibrate a north-up page with page rotation set to zero."
    )
    box = rect(p, a, True)
    require(box.width >= 5 and box.height >= 5, "Draw a map rectangle.")
    bbox = " ".join(f"{v:.7f}" for v in box * ~p.transformation_matrix)
    points = " ".join(
        f"{v:.10f}" for v in (south, west, north, west, north, east, south, east)
    )
    wkt = 'GEOGCS["WGS 84",DATUM["WGS_1984",SPHEROID["WGS 84",6378137,298.257223563]],PRIMEM["Greenwich",0],UNIT["degree",0.0174532925199433],AUTHORITY["EPSG","4326"]]'
    ref = d.get_new_xref()
    d.update_object(
        ref,
        f"<< /Type /Viewport /Name (Filer map) /BBox [{bbox}] /Measure << /Type /Measure /Subtype /GEO /Bounds [0 0 0 1 1 1 1 0] /LPTS [0 0 0 1 1 1 1 0] /GPTS [{points}] /GCS << /Type /GEOGCS /EPSG 4326 /WKT {f.get_pdf_str(wkt)} >> >> >>",
    )
    kind, val = d.xref_get_key(p.xref, "VP")
    if kind == "xref":
        raw = d.xref_object(int(val.split()[0])).strip()
        if raw.startswith("["):
            val = raw
        else:
            val = "[" + val + "]"
    elif kind == "null":
        val = "[]"
    require(
        val.startswith("[") and val.endswith("]"),
        "Cannot extend the existing viewport dictionary.",
    )
    d.xref_set_key(p.xref, "VP", val[:-1] + f" {ref} 0 R]")
    return pdf(
        d,
        "Calibrated map.pdf",
        "A north-up WGS84 viewport was appended. Confirm reference corners and distances independently before use.",
        True,
    )


@dataclass
class Mapping:
    view: dict

    def __post_init__(self):
        info = self.view
        self.box = f.Rect(info["rectangle"])
        require(
            self.box.get_area()
            and info["epsg"] in (0, 4326, 3857)
            and (info["epsg"] or info["projection"] in ("", "/GEOGCS")),
            "This projection needs a GIS application. Use a WGS84 or Web Mercator viewport.",
        )
        local, world = info["local"], info["wgs84"]
        require(
            len(local) == len(world) and 3 <= len(local) <= 1000,
            "Expected at least three matched calibration points.",
        )
        self.mercator = info["epsg"] == 3857
        center = world[0][0]
        self.center = center
        values = [self.project(validate(pt)) for pt in world]
        origin = local[0]
        j = max(range(1, len(local)), key=lambda i: math.dist(origin, local[i]))

        def basis(index):
            a, b = local[index]
            return a - origin[0], b - origin[1]

        u, v = basis(j)
        k = max(
            range(1, len(local)), key=lambda i: abs(u * basis(i)[1] - v * basis(i)[0])
        )
        r, s = basis(k)
        det = u * s - r * v
        require(abs(det) > 1.0e-10, "Collinear map calibration points.")

        def fit(axis):
            first = values[0][axis]
            b, c = values[j][axis] - first, values[k][axis] - first
            x = (b * s - c * v) / det
            y = (u * c - r * b) / det
            return x, y, first - origin[0] * x - origin[1] * y

        self.a, self.b, self.c = fit(0)
        self.d, self.e, self.f = fit(1)
        self.det = self.a * self.e - self.b * self.d
        require(abs(self.det) > 1e-16, "This map has no usable geographic extent.")
        for xy, pt in zip(local, values):
            require(
                math.dist(xy, self.normal(pt)) < 0.003,
                "The map uses nonlinear control points. Confirm the projection in a GIS application.",
            )

    def project(self, pt):
        x, y = pt
        x = self.center + ((x - self.center + 180) % 360) - 180
        if self.mercator:
            require(abs(y) < 85.052, "Outside the Web Mercator latitude range.")
            y = math.degrees(math.asinh(math.tan(math.radians(y))))
        return x, y

    def normal(self, pt):
        x, y = pt[0] - self.c, pt[1] - self.f
        return (
            (x * self.e - y * self.b) / self.det,
            (self.a * y - self.d * x) / self.det,
        )

    def point(self, xy):
        u, v = self.normal(self.project(xy))
        require(
            -1e-6 <= u <= 1.000001 and -1e-6 <= v <= 1.000001,
            "A point is outside this viewport. Check the map number or narrow the input.",
        )
        return f.Point(
            self.box.x0 + u * self.box.width, self.box.y1 - v * self.box.height
        )

    def coordinates(self, p):
        u, v = (
            (p.x - self.box.x0) / self.box.width,
            (self.box.y1 - p.y) / self.box.height,
        )
        require(0 <= u <= 1 and 0 <= v <= 1, "Choose a point inside this map.")
        x = self.a * u + self.b * v + self.c
        y = self.d * u + self.e * v + self.f
        if self.mercator:
            y = math.degrees(math.atan(math.sinh(math.radians(y))))
        return validate([(x + 180) % 360 - 180, y])


def parts(obj):
    g = obj["geometry"]
    data = g["coordinates"]
    if g["type"] == "Polygon":
        return data
    if g["type"] == "Point":
        return [[data]]
    return [data]


def existing(page):
    for annot in page.annots():
        kind, raw = page.parent.xref_get_key(annot.xref, KEY)
        if kind == "string" and len(raw) <= 1_000_000:
            obj = json.loads(raw)
            if isinstance(obj, dict) and obj.get("type") == "Feature":
                yield obj


def work(d, a):
    page = d[a["i"]]
    mode = a["mode"]
    if mode == "Calibrate map":
        return calibrate(d, page, a, parse(a["coordinates"]))
    options = views(d, page)
    if mode == "Read viewport":
        return report(
            json.dumps(options, ensure_ascii=False, indent=2)
            if options
            else "No geographic viewports on this page."
        )
    n = int(a.get("viewport", 1)) - 1
    info = options[n] if 0 <= n < len(options) else None
    if mode == "Read point":
        require(info, "Choose a valid map number.")
        box = rect(page, a)
        require(box, "Draw a small rectangle around the map point to read.")
        x, y = Mapping(info).coordinates((box.tl + box.br) * 0.5)
        return report(
            f"Longitude   {x:.7f}°\nLatitude   {y:.7f}°\n\nGeoJSON pair   [{x:.7f}, {y:.7f}]\nApproximate center of the selected area."
        )
    coords = parse(a["coordinates"])
    values = list(geographic(a["path"])) if a["path"] else []
    if coords:
        if mode in ("Draw route", "Measure") and len(coords) > 1:
            values.insert(0, feature("LineString", coords))
        else:
            values.extend(feature("Point", pt) for pt in coords)
    if not values and mode in ("Measure", "Export GeoJSON"):
        values = list(existing(page))
        if not values and info:
            values = [feature("Point", pt) for pt in info["wgs84"]]
    require(values, "Enter coordinates or choose a GeoJSON file.")
    if mode == "Export GeoJSON":
        return output(
            json.dumps(
                dict(type="FeatureCollection", features=values),
                ensure_ascii=False,
                indent=2,
                allow_nan=False,
            ).encode("utf8"),
            "Locations.geojson",
        )
    if mode == "Measure":
        points = [p[0] for value in values for p in parts(value) if len(p) == 1]
        routes = [p for value in values for p in parts(value) if len(p) > 1]
        if len(points) > 1:
            routes.append(points)
        require(routes, "Use two or more points, lines or polygon boundaries.")
        distances = [sum(dist(a, b) for a, b in zip(line, line[1:])) for line in routes]
        length = sum(distances)
        return report(
            f"Great-circle path    {length:.4f} km\n{length * 1000:,.1f} m     {length / 1.609344:,.3f} mi\n\n"
            + "\n".join(f"Path {i}    {x:.4f} km" for i, x in enumerate(distances, 1))
            + "\n\nApproximate spherical distances. Polygon rings are measured separately."
        )
    require(info, "Choose a calibrated map on this page.")
    mapper = Mapping(info)
    require(len(values) <= 3000, "Plot up to 3,000 features at a time.")
    for obj in values:
        data = json.dumps(
            obj, separators=(",", ":"), ensure_ascii=True, allow_nan=False
        )
        require(len(data) < 1_000_000, "Simplify large paths before plotting.")
        kind = obj["geometry"]["type"]
        for i, line in enumerate(parts(obj)):
            shape = [mapper.point(p) for p in line]
            if kind == "Point":
                an = page.add_text_annot(shape[0], "", icon="Circle")
            elif kind == "LineString":
                an = page.add_polyline_annot(shape)
            else:
                an = page.add_polygon_annot(shape[:-1])
            name = str(obj["properties"].get("name", ""))[:200]
            caption = (
                f"{line[0][0]:.7f}, {line[0][1]:.7f}"
                if kind == "Point"
                else f"{len(line)} vertices"
            )
            an.set_info(
                title="Filer", subject=kind, content=(name + "\n" + caption).strip()
            )
            an.set_colors(stroke=(0.06, 0.38, 0.72))
            an.update()
            if i == 0:
                d.xref_set_key(an.xref, KEY, f.get_pdf_str(data))
    return pdf(
        d,
        "Map overlay.pdf",
        "Coordinates stay with the imported features as a snapshot. Moving an annotation does not change its saved coordinates.",
        copy=True,
    )
