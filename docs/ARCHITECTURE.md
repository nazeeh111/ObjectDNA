# Architecture

ObjectDNA keeps observations, reconstruction hypotheses, and user design intent distinct.

```mermaid
flowchart LR
  A[Point cloud or mesh] --> B[Validate / units / calibration]
  P[Optional external VGGT photo stage] -. relative points .-> B
  B --> C[Robust bounds / optional PCA]
  C --> D[Geometric feature and bore evidence]
  C --> N[Learned thickness network]
  N --> E[Bounded CAD candidates]
  D --> E
  E --> R[Geometry and silhouette evidence]
  R --> L[Inspectable pairwise ranker or fixed score]
  L --> F[Bounded signed-distance refinement]
  F --> K[Exact CadQuery solid validation]
  K --> W[3D workbench / dimension edits]
  W --> X[STEP + STL + editable source + evidence]
  W --> M[Analytic boundary distances]
  M --> P[Matched revision comparison]
```

## Modules and contracts

- `geometry.py`: analytic fitting geometry, independently tested against exact kernel occupancy and faces; procedural shapes and noisy/missing-side acquisition.
- `proposal.py`: 102-feature coordinate-histogram neural network, two hidden layers, one bounded wall-thickness output, numeric JSON weights. It proposes parameters for each candidate family, not a measured truth or unrestricted CAD program.
- `inference.py`: candidate generation; normalized surface, coverage, orthographic-raster and complexity features; pairwise linear ranking; bounded robust least-squares refinement; heuristic support gate and explicit unknowns.
- `cad.py`: finite numeric schema, constrained authored CAD operations, exact valid single-solid construction, mesh tessellation and export. Generated Python is authored from validated values. Uploaded programs are never executed.
- `io.py`: bounded data-only imports, checked NPY header before allocation, finite XYZ validation, mesh sampling and parser error normalization.
- `api.py`: loopback-only FastAPI workbench, same-origin mutation checks, 24 immutable session results in memory, serialized exact-kernel work, bounded imports and temporary downloads.
- `web/`: local Vite/Three.js workbench, actual point/mesh overlays, live parameter edits and diagnostics. No runtime CDN or account is needed.

## Coordinate convention

Millimeters for known units or explicitly supplied calibration. A canonical lower corner anchors X width, Y depth and Z height. Bracket's rear upright occupies Y=0..thickness. The enclosure has uniform walls and bottom, open at +Z. Drilled-block bores run along Z. Default inputs should be aligned to this frame. Optional PCA alignment is approximate and may swap or flip axes. The evidence manifest retains the source-to-canonical transform.

Unknown-unit scans are normalized to a 100-unit maximum extent for preview. STEP/STL/Python metric export remains blocked until the user supplies known units or a reference maximum extent. A reference is a bounding-box extent, not an arbitrary distance between picked points.

## Evidence is separate from validity

A valid CAD solid establishes that the modeled operations form a valid solid. It does not establish that the selected shape matches the physical object. Fit support and reverse coverage are heuristics, not calibrated probability or tolerances. Inference's hybrid surface discrepancy is approximate analytic CSG fitting residual plus sampled reverse distance; published benchmark Chamfer uses independent sampled surfaces and states its convention and sample floor.

Outer surfaces have observational support. Template choice, wall uniformity, and through-bore completion are inferred. Unseen cavities, threads, fillets, materials, functional interfaces, loads and manufacturing tolerances are unknown. Editing a dimension supplies design intent and recomputes residuals; it does not create a new measurement.

## Local runtime and boundaries

No paid APIs, remote inference, uploads, telemetry, credential storage or model-generated code execution. This is a local workstation tool, not a hardened multi-tenant service. Do not expose the server publicly. Maximum import size is 25 MiB, input point count 200,000, fitting points 6,000, holes 16 and session history 24 results. Exact operations are serialized because kernel behavior across concurrent requests must not be assumed safe.

STEP preserves analytic geometry; CadQuery/Python and parameter JSON preserve editable construction intent. Fresh-process STEP readback uses the same kernel and is not an independent CAD-system interoperability result.

## Revision evidence

The original fitting function combines signed residuals with minimum and maximum operators. This preserves the selection and training behavior used by the historical studies. Near a cut or inside corner, the magnitude can underestimate Euclidean distance. The new comparison computes a second quantity after fitting. It uses every retained point in the same coordinate frame for each chosen design.

For brackets and enclosures, project each point onto every finite face rectangle by clamping all three coordinates to its bounds. One axis is constant on each patch. Take the smallest distance. For blocks, test the four exterior walls and both end caps. Discard cap projections inside a bore. A bore with radius `r` and height `h` contributes squared distance `(radial_distance - r)² + (z - clamp(z, 0, h))²`. The endpoints include both rims. Validation confines disjoint bores to the block interior.

[OpenCascade shape distance](https://dev.opencascade.org/doc/refman/html/class_b_rep_extrema___dist_shape_shape.html) provides a separate numerical check against compounds of actual CAD faces. [Open3D distance queries](https://www.open3d.org/docs/release/tutorial/geometry/distance_queries.html) support broader triangle-mesh workflows. [Fusion mesh conversion](https://help.autodesk.com/view/fusion360/ENU/?contextId=MESH-CONVERT-TO-SOLID) covers additional modeling choices. The three supported templates permit direct measurements without choosing a tessellation density. These measurements are one-sided. Excellent distances on a visible face do not constrain the unseen back.

`GET /api/project/{id}/compare?before=1&after=2` and `project-compare` return `objectdna.comparison/v1`. Omit `after` to inspect the last revision. Add `format=html` on the API or `--html FILE` at the command line for a self-contained summary. Each `support_sweep` row gives the cutoff, before and after counts strictly below it, then lost and gained counts. The 24 levels span 0.1% to 2.4% of the initial design diagonal. The original inference support heuristic uses its candidate’s own diagonal. Pointwise changes within 64 binary64 machine epsilons times the initial diagonal are grouped as unchanged. The cutoff is an exploratory display scale.

Relative projects retain relative units. For these results only, `volume_mm3` and `bounds_mm` are now null. Consumers should read `volume_relative3` and `bounds_relative` instead. Saved project v1 history and normalized coordinates are unchanged. Original rankings accompany edits as `initial_candidates`, with no active inferred selection.

The preview measures and tessellates the same validated solid. STEP publication stages a new file and reads it back through the same kernel. It checks one valid solid, all six bounds within 0.00001 mm absolute or 1e-9 relative, and volume within 1e-7 relative. Matching bounds and volume cannot certify every feature or interoperability with another CAD system. [CadQuery’s interchange guide](https://cadquery.readthedocs.io/en/latest/importexport.html) explains why editable construction parameters travel separately in the project and generated Python.


### Bore correspondence

The project format stores through-bores as center coordinates and radius, without persistent feature IDs. A valid block cannot contain two bores at one center. The comparison table keys each radius by its exact stored `(x, y)` pair. Reordering is immaterial. A changed radius at the same center has a numeric difference. Unmatched centers receive separate rows with a dash for the absent value. The reader does not infer a translation from list position or proximity. The JSON retains both original parameter lists.
