"""Capture the public synthetic bracket edit using the in-process HTTP application."""

import argparse
from copy import deepcopy
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
import platform

from fastapi.testclient import TestClient

from objectdna.api import app


def capture(output):
    output.mkdir(parents=True, exist_ok=False)
    with TestClient(app) as client:
        initial = (
            client.post(
                "/api/reconstruct",
                json={"sample_id": "bracket", "ranking": "geometric", "candidate_mode": "dense"},
            )
            .raise_for_status()
            .json()
        )
        spec = deepcopy(initial["spec"])
        spec["parameters"]["width"] = 90
        edited = (
            client.post("/api/edit", json={"id": initial["id"], "spec": spec})
            .raise_for_status()
            .json()
        )
        url = f"/api/project/{edited['id']}"
        html = client.get(url + "/compare?format=html").raise_for_status().content
        report = client.get(url + "/compare").raise_for_status().json()
        saved = client.get(url).raise_for_status().content
        restored = (
            client.post("/api/project/open", files={"file": ("bracket.json", saved)})
            .raise_for_status()
            .json()
        )

    assert initial["source_points"] == edited["source_points"] == restored["source_points"]
    assert initial["candidates"] == edited["initial_candidates"]
    assert edited["candidates"] == [] and edited["runtime_seconds"] is None
    assert edited["metrics"]["accepted"] is False
    assert report == edited["surface_comparison"] == restored["surface_comparison"]
    root = Path(__file__).resolve().parents[1] / "objectdna"
    record = {
        "scope": "Local synthetic bracket reconstruction, width edit and reopen. API only.",
        "python": platform.python_version(),
        "packages": {name: version(name) for name in ("cadquery", "numpy", "scipy", "fastapi")},
        "source_sha256": {
            name: sha256((root / name).read_bytes()).hexdigest()
            for name in (
                "api.py",
                "cad.py",
                "geometry.py",
                "inference.py",
                "project.py",
                "revisions.py",
                "samples.py",
                "comparison.html",
            )
        },
        "html_sha256": sha256(html).hexdigest(),
        "initial_candidates_retained": len(edited["initial_candidates"]),
        "active_candidates_after_edit": edited["candidates"],
        "inference_seconds_after_edit": edited["runtime_seconds"],
        "accepted_after_edit": edited["metrics"]["accepted"],
        "reopened_comparison_identical": True,
        "comparison": report,
    }
    (output / "comparison.html").write_bytes(html)
    (output / "capture.json").write_text(json.dumps(record, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("new_directory", type=Path)
    capture(parser.parse_args().new_directory)
