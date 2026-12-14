"""Distance, history and publication checks for supported analytic designs."""

from pathlib import Path
from unittest.mock import patch

import cadquery as cq
from fastapi.testclient import TestClient
import numpy as np
import pytest

from objectdna.api import app
from objectdna import cad
from objectdna.geometry import sdf, surface_distances
from objectdna.project import decode_project
from objectdna.revisions import measure, render_report

EXAMPLE = Path(__file__).resolve().parents[1] / "docs/presentation/edited-project.json"


def spec(family):
    return {
        "family": family,
        "parameters": {"width": 60, "depth": 40, "height": 30, "thickness": 4},
        "holes": [{"x": 20, "y": 15, "radius": 5}, {"x": 45, "y": 17, "radius": 7}]
        if family == "block"
        else [],
    }


@pytest.mark.parametrize(
    "family,point,expected",
    [
        ("bracket", (32, 3, 3), np.sqrt(2)),
        ("enclosure", (3, 3, 3), np.sqrt(3)),
        ("block", (24, 15, 31), np.sqrt(2)),
    ],
)
def test_distances_match_face_compound_at_edges_and_in_material(family, point, expected):
    design = spec(family)
    points = np.vstack(
        [point, np.random.default_rng(2557).uniform([-5] * 3, [65, 45, 35], (60, 3))]
    )
    boundary = cq.Compound.makeCompound(cad.build_shape(design).val().Faces())
    distances = surface_distances(points, design)
    reference = [boundary.distance(cq.Vertex.makeVertex(*p)) for p in points]
    assert distances[0] == pytest.approx(expected)
    assert abs(sdf(points, design)[0]) == pytest.approx(1)  # keep the original fitting metric
    np.testing.assert_allclose(distances, reference, atol=1e-6, rtol=0)


def test_saved_comparison_is_reversible_and_uses_one_reference_scale():
    project = decode_project(EXAMPLE.read_bytes())
    args = project["normalized_points"], project["units"], project["history"]
    forward = measure(*args)
    reverse = measure(*args, before=2, after=1)
    assert forward["normalized_points_sha256"] == project["normalized_points_sha256"]
    assert forward["point_count"] == 2392
    assert forward["radius"] == reverse["radius"]
    assert forward["before"] == reverse["after"]
    assert forward["gained"] == reverse["lost"]
    assert forward["farther"] > 0
    assert sum(forward[k] for k in ("closer", "farther", "unchanged")) == 2392
    assert forward["support_sweep"][11] == [
        forward["radius"],
        forward["before"]["within_radius"],
        forward["after"]["within_radius"],
        forward["lost"],
        forward["gained"],
    ]
    assert forward["after"]["rms"] > forward["before"]["rms"]
    assert measure(*args, before=2, after=2)["unchanged"] == 2392
    for index in (0, -1, 3, False, 1.0):
        with pytest.raises(ValueError, match="revision"):
            measure(*args, before=index)
    page = render_report(forward).decode()
    assert "2,392" in page and forward["normalized_points_sha256"] not in page
    assert "normalized_points" not in page and "source_name" not in page


def test_one_kernel_build_per_reopen_and_per_edit():
    client = TestClient(app)
    with patch.object(cad, "_build_clean", wraps=cad._build_clean) as builds:
        result = client.post(
            "/api/project/open", files={"file": ("saved.json", EXAMPLE.read_bytes())}
        ).json()
        assert builds.call_count == 1
        old_digest = result["surface_comparison"]["normalized_points_sha256"]
        counts = []
        for n, width in enumerate((82, 84, 86), 2):
            design = result["spec"]
            design["parameters"]["width"] = width
            result = client.post("/api/edit", json={"id": result["id"], "spec": design}).json()
            assert builds.call_count == n
            assert result["metrics"]["accepted"] is False
            assert result["surface_comparison"]["normalized_points_sha256"] == old_digest
            counts.append((len(result["uncertainty"]), len(result["warnings"])))
        assert len(set(counts)) == 1
        base = f"/api/project/{result['id']}/compare"
        assert client.get(base).json() == result["surface_comparison"]
        assert client.get(base + "?before=0").status_code == 422
        assert client.get(base + "?before=2&after=3").json()["after"]["revision"] == 3
        assert client.get(base + "?format=html").content == render_report(
            result["surface_comparison"]
        )
        assert builds.call_count == 4


def test_relative_design_does_not_advertise_metric_bounds():
    design = spec("block")
    result = cad.shape_stats(design, "relative")
    assert result["volume_mm3"] is result["bounds_mm"] is None
    assert result["volume_relative3"] > 0
    assert result["bounds_relative"]["size"] == pytest.approx([60, 40, 30])
    report = measure([[0, 0, 0]], "relative", [{"spec": design}])
    assert b"relative units" in render_report(report)


def test_bad_step_readback_leaves_a_reusable_path(tmp_path):
    target = tmp_path / "design.step"
    with patch.object(
        cad.cq.importers, "importStep", return_value=cad.build_shape(spec("enclosure"))
    ):
        with pytest.raises(ValueError, match="STEP readback"):
            cad.export_file(spec("bracket"), target, "STEP")
    assert not target.exists()
    cad.export_file(spec("bracket"), target, "STEP")
    assert cq.importers.importStep(str(target)).val().isValid()


def test_late_publication_collision_preserves_first_writer(tmp_path):
    target = tmp_path / "chosen.step"
    original = cad.cq.exporters.export

    def late(*args, **kwargs):
        original(*args, **kwargs)
        target.write_bytes(b"other writer")

    with patch.object(cad.cq.exporters, "export", side_effect=late), pytest.raises(FileExistsError):
        cad.export_file(spec("bracket"), target, "STEP")
    assert target.read_bytes() == b"other writer"


def test_bore_report_matches_exact_centers_without_inferred_motion():
    import copy
    import re

    points = decode_project(EXAMPLE.read_bytes())["normalized_points"]
    initial = spec("block")
    other = copy.deepcopy(initial)
    other["holes"].reverse()

    def review():
        report = measure(points, "mm", [{"spec": initial}, {"spec": other}])
        page = render_report(report).decode()
        assert "regardless of list order" in page
        return report, re.findall(r'<tr class="changed">(.+?)</tr>', page)

    reordered, changes = review()
    assert reordered["unchanged"] == 2392
    assert changes == []
    first = cad.build_shape(initial).val()
    second = cad.build_shape(other).val()
    assert second.Volume() == pytest.approx(first.Volume())
    other["holes"].pop()
    _, changes = review()
    assert changes == ['<th scope="row">Bore (20, 15) · radius</th><td>5</td><td>—</td><td>—</td>']
    assert cad.build_shape(other).val().Volume() - first.Volume() == pytest.approx(30 * np.pi * 25)
    other["holes"][0]["radius"] = 8
    _, changes = review()
    assert len(changes) == 2
    assert "Bore (45, 17)" in changes[1] and "<td>+1</td>" in changes[1]
    other["holes"][0]["x"] = 45.00000001
    _, changes = review()
    assert len(changes) == 3
    assert "45.00000001" in changes[-1]
    assert all(row.endswith("<td>—</td>") for row in changes)


def test_retained_api_capture_matches_the_saved_bracket():
    import hashlib
    import json

    folder = EXAMPLE.parent / "revision"
    evidence = json.loads((folder / "capture.json").read_bytes())
    page = (folder / "comparison.html").read_bytes()
    assert hashlib.sha256(page).hexdigest() == evidence["html_sha256"]
    assert evidence["active_candidates_after_edit"] == []
    assert evidence["inference_seconds_after_edit"] is None
    assert evidence["initial_candidates_retained"] > 0
    assert evidence["accepted_after_edit"] is False
    assert evidence["reopened_comparison_identical"]
    project = decode_project(EXAMPLE.read_bytes())
    report = measure(project["normalized_points"], project["units"], project["history"])
    assert evidence["comparison"]["normalized_points_sha256"] == report["normalized_points_sha256"]
    for side in ("before", "after"):
        assert evidence["comparison"][side]["spec"] == report[side]["spec"]
        assert evidence["comparison"][side]["rms"] == pytest.approx(report[side]["rms"])
