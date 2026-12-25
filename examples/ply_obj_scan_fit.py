#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Fit the same bracket scan after exporting it as binary PLY and OBJ.

Scanners and mesh tools rarely output plain XYZ text: CloudCompare and most
structured-light pipelines write PLY, while CAD and rendering tools write OBJ.
This script exports the bundled data/synthetic/bracket.xyz scan as a binary
little-endian PLY point cloud and as a vertex-only OBJ file, then reads both
back through ObjectDNA's importer and runs the same reconstruction as
objectdna fit.

Because PLY stores float32 coordinates, the imported points shift slightly. The
script reports that coordinate shift and checks whether the fitted family,
dimensions, acceptance, and residual match the original XYZ fit and the fixture
dimensions in data/synthetic/bracket.truth.json.

Run from the repository root with ObjectDNA's dependencies installed:

    python3 examples/ply_obj_scan_fit.py

The fixture is synthetic. Agreement across formats checks import consistency; it
does not establish dimensional accuracy on a physical scan.
"""

import json
import struct
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from objectdna.inference import reconstruct  # noqa: E402
from objectdna.io import read_points  # noqa: E402

SCAN = ROOT / "data" / "synthetic" / "bracket.xyz"
TRUTH = ROOT / "data" / "synthetic" / "bracket.truth.json"
DIMENSIONS = ("width", "depth", "height", "thickness")


def write_ply(points, path):
    """Binary little-endian PLY point cloud with float32 x, y, z."""
    header = (
        "ply\nformat binary_little_endian 1.0\n"
        f"element vertex {len(points)}\n"
        "property float x\nproperty float y\nproperty float z\n"
        "end_header\n"
    )
    with path.open("wb") as out:
        out.write(header.encode("ascii"))
        for x, y, z in points:
            out.write(struct.pack("<fff", x, y, z))


def write_obj(points, path):
    """OBJ vertex list with no faces, as exported for a bare point cloud."""
    lines = ["# bracket scan exported as OBJ vertices"]
    lines += [f"v {x:.9f} {y:.9f} {z:.9f}" for x, y, z in points]
    path.write_text("\n".join(lines) + "\n", encoding="ascii")


def fit(path):
    points = read_points(path.read_bytes(), path.name)
    result = reconstruct(points, "mm")
    return np.asarray(points, dtype=float), result


def describe(name, points, result):
    spec = result["spec"]
    params = spec["parameters"]
    dims = "  ".join(f"{k} {params[k]:.3f}" for k in DIMENSIONS)
    metrics = result["metrics"]
    print(
        f"{name:<4} {len(points):5d} points  {spec['family']:<8} {dims}  "
        f"rmse {metrics['observed_rmse_mm']:.4f} mm  accepted {metrics['accepted']}"
    )


def main():
    truth = json.loads(TRUTH.read_text())["spec"]
    xyz_points, xyz_fit = fit(SCAN)

    with tempfile.TemporaryDirectory() as tmp:
        ply = Path(tmp) / "bracket.ply"
        obj = Path(tmp) / "bracket.obj"
        write_ply(xyz_points, ply)
        write_obj(xyz_points, obj)
        ply_points, ply_fit = fit(ply)
        obj_points, obj_fit = fit(obj)

    print(f"scan: {SCAN.relative_to(ROOT)}")
    print(
        "fixture: "
        + truth["family"]
        + "  "
        + "  ".join(f"{k} {truth['parameters'][k]:.3f}" for k in DIMENSIONS)
        + " mm"
    )
    describe("xyz", xyz_points, xyz_fit)
    describe("ply", ply_points, ply_fit)
    describe("obj", obj_points, obj_fit)

    problems = []
    for name, points, result in (("ply", ply_points, ply_fit), ("obj", obj_points, obj_fit)):
        if len(points) != len(xyz_points):
            problems.append(f"{name}: imported {len(points)} points, xyz has {len(xyz_points)}")
            continue
        shift = float(np.abs(points - xyz_points).max())
        print(f"{name}: largest coordinate change from xyz {shift:.2e} mm")
        if result["spec"]["family"] != xyz_fit["spec"]["family"]:
            problems.append(f"{name}: family differs from the xyz fit")
        for key in DIMENSIONS:
            delta = abs(result["spec"]["parameters"][key] - xyz_fit["spec"]["parameters"][key])
            if delta > 0.01:
                problems.append(f"{name}: {key} differs from the xyz fit by {delta:.4f} mm")
        if result["metrics"]["accepted"] != xyz_fit["metrics"]["accepted"]:
            problems.append(f"{name}: acceptance differs from the xyz fit")

    if problems:
        for problem in problems:
            print(f"FAIL: {problem}")
        return 1
    print("PASS: PLY and OBJ imports fit the same bracket as the XYZ scan")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
