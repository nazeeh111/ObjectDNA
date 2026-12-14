"""Compare design hypotheses on the same retained observations."""

from __future__ import annotations

from html import escape
from pathlib import Path
import json

import numpy as np

from .geometry import surface_distances


def measure(points, units, history, before=1, after=None):
    """Use one reference radius so a larger design cannot move the goalposts."""
    from .project import points_digest

    if after is None:
        after = len(history)
    if any(type(i) is not int or not 1 <= i <= len(history) for i in (before, after)):
        raise ValueError(f"Choose a revision from 1 through {len(history)}.")
    cloud = np.asarray(points, dtype=float)
    first = history[0]["spec"]["parameters"]
    diagonal = float(np.linalg.norm([first[k] for k in ("width", "depth", "height")]))
    radius = 0.012 * diagonal
    reference = history[before - 1]["spec"]
    current = history[after - 1]["spec"]
    old = surface_distances(cloud, reference)
    new = old if reference == current else surface_distances(cloud, current)
    # Ignore only differences on the order of arithmetic roundoff.
    epsilon = 64 * np.finfo(float).eps * diagonal
    change = new - old

    def summary(revision, spec, distances):
        return {
            "revision": revision,
            "spec": spec,
            "rms": float(np.sqrt(np.mean(distances**2))),
            "median": float(np.median(distances)),
            "p95": float(np.quantile(distances, 0.95)),
            "maximum": float(np.max(distances)),
            "within_radius": int(np.count_nonzero(distances < radius)),
        }

    # Matched counts, not just independent histograms. The default tick
    # must have exactly the same binary threshold as the main summary.
    sweep = []
    for tick in range(1, 25):
        limit = diagonal * (tick / 1000)
        a, b = old < limit, new < limit
        sweep.append([limit, int(a.sum()), int(b.sum()), int((a & ~b).sum()), int((~a & b).sum())])

    return {
        "schema": "objectdna.comparison/v1",
        "normalized_points_sha256": points_digest(cloud),
        "point_count": len(cloud),
        "units": units,
        "radius": radius,
        "support_sweep": sweep,
        "before": summary(before, reference, old),
        "after": summary(after, current, new),
        "closer": int(np.count_nonzero(change < -epsilon)),
        "farther": int(np.count_nonzero(change > epsilon)),
        "unchanged": int(np.count_nonzero(np.abs(change) <= epsilon)),
        "gained": int(np.count_nonzero((old >= radius) & (new < radius))),
        "lost": int(np.count_nonzero((old < radius) & (new >= radius))),
        "scope": (
            "Unsigned point-to-boundary distances. The fixed radius is 1.2% of the initial "
            "design diagonal. This comparison measures retained observations only, "
            "without estimating hidden geometry or manufacturing tolerance."
        ),
    }


def annotate(result):
    """Expose a consistent account in the workbench and exported evidence."""
    history = result.get("project_history") or [{"kind": "inferred", "spec": result["spec"]}]
    report = measure(result["source_points"], result["units"], history)
    result["surface_comparison"] = report
    a, b = report["before"], report["after"]
    unit = "mm" if result["units"] == "mm" else "relative units"
    detail = f"{report['point_count']:,} retained observations. "
    if len(history) > 1:
        detail += (
            f"From the initial design to revision {len(history)}, RMS distance changed from "
            f"{a['rms']:.4g} to {b['rms']:.4g} {unit}. At a fixed radius of "
            f"{report['radius']:.4g} {unit}, {report['lost']:,} points moved outside and "
            f"{report['gained']:,} moved inside. "
        )
    else:
        detail += f"RMS {b['rms']:.4g} {unit}. 95th percentile {b['p95']:.4g} {unit}. "
    detail += "Measured to the analytic boundary, separately from the approximate fitting residual."
    feature = "Distance to the design surface"
    entry = {"feature": feature, "status": "computed", "detail": detail}
    result["uncertainty"] = [entry] + [
        item for item in result["uncertainty"] if item["feature"] != feature
    ]
    return result


def _dimensions(spec):
    dims = dict(spec["parameters"])
    if spec["family"] == "block":
        dims.pop("thickness")

    # A validated block has disjoint bores and no persistent feature IDs.
    # Match a cross-section by its exact centre. A new centre is a separate
    # row, never an inferred translation of a feature at the same list index.
    def coordinate(value):
        return str(int(value)) if value == int(value) else repr(float(value))

    for hole in sorted(spec["holes"], key=lambda item: (item["x"], item["y"])):
        x, y = coordinate(hole["x"]), coordinate(hole["y"])
        dims[f"Bore ({x}, {y}) · radius"] = hole["radius"]
    return dims


def render_report(report):
    """Portable summary with aggregate threshold counts, without raw scan points."""
    from string import Template

    template = Template(Path(__file__).with_name("comparison.html").read_text(encoding="utf-8"))
    a, b = report["before"], report["after"]

    def fmt(value):
        return f"{value:.6g}" if value is not None else "—"

    da, db = _dimensions(a["spec"]), _dimensions(b["spec"])
    rows = []
    for name in dict.fromkeys([*da, *db]):
        x, y = da.get(name), db.get(name)
        changed = "changed" if x != y else ""
        delta = "—" if x is None or y is None else f"{y - x:+.6g}" if changed else "0"
        rows.append(
            f'<tr class="{changed}"><th scope="row">{escape(name.capitalize())}</th>'
            f"<td>{fmt(x)}</td><td>{fmt(y)}</td><td>{delta}</td></tr>"
        )
    measures = []
    for field, label in (
        ("rms", "RMS"),
        ("median", "Median"),
        ("p95", "95th percentile"),
        ("maximum", "Maximum"),
    ):
        measures.append(
            f'<tr><th scope="row">{label}</th><td>{fmt(a[field])}</td><td>{fmt(b[field])}</td></tr>'
        )
    # Sweep data contains numeric aggregates only. Escape script delimiters
    # even if future report versions add a text field.
    sweep = json.dumps(report["support_sweep"], allow_nan=False, separators=(",", ":"))
    return template.substitute(
        width_a=100 * a["within_radius"] / report["point_count"],
        width_b=100 * b["within_radius"] / report["point_count"],
        before=a["revision"],
        after=b["revision"],
        family_a=escape(a["spec"]["family"]),
        family_b=escape(b["spec"]["family"]),
        count=f"{report['point_count']:,}",
        unit="mm" if report["units"] == "mm" else "relative units",
        first=f"{a['within_radius']:,}",
        last=f"{b['within_radius']:,}",
        lost=report["lost"],
        gained=report["gained"],
        radius=fmt(report["radius"]),
        closer=report["closer"],
        farther=report["farther"],
        same=report["unchanged"],
        rows="".join(rows),
        bore_note=(
            "<p>Bores match only at the same (x, y) centre, regardless of list order. "
            "A dash means no matching centre. Separate rows do not imply movement.</p>"
            if a["spec"]["holes"] or b["spec"]["holes"]
            else ""
        ),
        measures="".join(measures),
        sweep=sweep.replace("<", "\\u003c").replace(">", "\\u003e"),
    ).encode("utf-8")
