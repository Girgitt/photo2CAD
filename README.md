# Photo2CAD 0.1.4

Local-first photographic metrology prototype for manual CNC faceplate design. React 18 + FastAPI REST API, NumPy least-squares fitting, Pillow resampling. No LLM, cloud, or external image services. Python 3.11+ and Node.js 20+ recommended. Tested Python 3.13 and Node 22.

## Application preview

<!-- photo2cad-demo:start -->

![Photo2CAD calibration workspace with synthetic motherboard, reference measurements and calibrated SolidCraft export](docs/images/photo2cad-workspace.png)

*Actual application screenshot generated with Playwright using the synthetic demo image. Blue: X references; green: Y references; amber: independent checks. The output panel reports the full canvas width for SolidCraft.*

Regenerate this preview with `./scripts/generate-readme.sh` after installing the dependencies using `./scripts/setup.sh`. The generator uses a fresh temporary server and project store; it never loads private photos or projects. Commit the generated PNG together with README.md.

<!-- photo2cad-demo:end -->

## Run on Linux

```bash
./scripts/setup.sh
./scripts/verify.sh
./scripts/run.sh
```

Open http://127.0.0.1:8000 (API documentation: http://127.0.0.1:8000/docs). The setup installs Python dependencies and React 18 from npm, plus Playwright Chromium. If you have an ordinary local Chromium installation, set `CHROMIUM_PATH=/usr/bin/chromium` for setup and verification instead. `PORT=8080 ./scripts/run.sh` changes the listening port. `PYTHON=python3 ./scripts/verify.sh --unit-only` uses an existing Python environment and skips browser E2E. Do not expose this unauthenticated local prototype to untrusted networks.

The frontend is served by FastAPI (same origin), with native JavaScript modules and React components using `createElement` (no Vite or separate dev server needed). `npm install` copies pinned React/ReactDOM 18.3.1 UMD builds into `frontend/vendor/`. These are generated, not included in the repository. No internet access is needed at runtime after dependency installation.

## Workflow

1. Create a project and select Front. Upload a JPEG/PNG/WebP/AVIF/HEIC/HEIF/MPO (max 25 MiB, 40 megapixels; EXIF orientation is normalized, animations rejected, transparency is composited on white). MPO imports frame zero; HEIF imports the container primary image; the original container is retained and the detected format/frame count is displayed. Front, top, left, right, rear and bottom views each have separate images and calibrations. Original uploads are retained unchanged; normalized PNGs are used for clicks and transformation.
2. If necessary, rotate the source photograph with ±90° buttons or a custom angle (positive clockwise; Apply rotation or Enter). Use Edit crop to drag a rectangle, move it by dragging its interior, or resize it with eight handles. Finish crop editing returns to reference selection. Reset crop restores the complete image. Then select X for a measured horizontal distance, or Y for a measured vertical distance. Click endpoints A and B on the photograph. Zoom up to 1200%, scroll, and fine-tune source-pixel coordinates in the reference editor. Enter measured millimetres. Click Add pair. Reverse endpoint order is supported; axes refer to physical directions, not arbitrary oblique distances. Use the same physical plane for all fit pairs.
3. Add several fit pairs for each axis, ideally distributed throughout the image. Add independently measured **check** pairs (excluded from fitting). Edit distance/role directly or click Edit to change either endpoint, orientation, role, or distance; Apply changes keeps the original pair ID. Cancel edit leaves the original unchanged. Distances must be 0.001–10,000 mm. Save pairs or analyze/generate to persist settings. View/project changes discard unsaved calibration and draft points only after confirmation. The browser also requests confirmation on reload/close while unsaved changes exist (subject to browser behavior). An unapplied draft blocks saving and exporting.
4. Choose correction mode, tolerance (default 0.2 mm), and export resolution (default 20 pixels/mm). Analyze fit to review errors. A positive axial residual means the fitted distance is longer than the measured distance. Cross-axis error reveals alignment/skew or inaccurate selection; combined vector error drives the tolerance flag. Warnings flag missing independent checks on either axis and output pixel pitch larger than the chosen tolerance. Warnings are advisory, not a machining authorization.
5. Generate corrected PNG. Download the clean raster and calibration JSON. The JSON contains source geometry, input references, transformation, output reference positions, residuals, and full canvas size in millimetres. Editing a calibration invalidates the old preview. Export uses square physical pixels and embeds PNG DPI; it does not draw calibration marks over the image.
6. Import the PNG as a canvas into SolidCraft. Enter the value from **SolidCraft Canvas Width (mm)** in the Canvas Width field; use Copy width or select the field and copy manually. The height is derived from the image aspect ratio. The PNG filename encodes the complete exported raster width and height in mm. Do not use the faceplate width instead of the raster width. Verify independently along both axes before tracing holes/pockets and exporting DXF for Makera Studio. The canvas origin is the upper-left image boundary, not the physical motherboard datum. Establish the part datum in CAD. SolidCraft integration has not been tested with the actual application.

### Try the synthetic example

Generate the synthetic image with `.venv/bin/python scripts/make_demo.py` if it does not exist (the generator refuses to overwrite an existing file). Upload `examples/synthetic-front.png` (1200 × 300 pixels). Its red crosses are at X=100, 600, 1100 and Y=70, 230. Treat the long horizontal span (100,70)→(1100,70) as **200 mm**, and the vertical span (100,70)→(100,230) as **24 mm**. Use (100,230)→(1100,230) as an independent horizontal check of 200 mm. At 5 px/mm the exact solution produces 1200 × 225 pixels (240 × 45 mm). At 20 px/mm the output is 4800 × 900 pixels. Click rounding may introduce a pixel or two of difference; fine-tune the coordinates for an exact test. This fixture is synthetic, not a real motherboard image.

## Calibration model

Image coordinates: x to the right, y downward, in normalized original-image pixel coordinates. Distances are mm, resolution is pixels/mm. All fit pairs are equally weighted by their absolute distance residual; long baselines naturally constrain scale more strongly. No automatic outlier removal.

**Independent X/Y scaling (default):** for each orientation, let `p_i` be the positive projected pixel displacement and `d_i` the measured physical distance. Fit `s = Σ(p_i d_i) / Σ(p_i²)` in mm/pixel. The transformation is `diag(sx,sy)`. A single calibrated axis is permitted as an explicitly warned uniform-scale fallback; use both axes for real anisotropic correction. Cross-axis displacement is not silently discarded in diagnostics.

**Affine (optional):** canonicalize X pairs left-to-right and Y pairs top-to-bottom. Fit a 2×2 matrix `M` by least squares such that `M Δp ≈ [d,0]` or `[0,d]`. This corrects linear rotation, shear and scaling; rejects nearly collinear references or ill-conditioned/reflected solutions. Intended for photos approximately aligned to the desired orientation (not arbitrary 90° rotations). Both axes required. One pair per axis can determine the matrix but cannot independently validate it.

Transform all four raster boundaries, translate by negative minimum transformed coordinate, and resample once by the inverse affine mapping using bicubic interpolation. Output size is ceil(physical extent × pixels/mm), so there can be subpixel padding on the right/bottom. Max output 40 MP and 20,000 px per side. Increasing export resolution does not improve optical detail or measurement accuracy. Physical mapping and transformed reference positions are retained in the sidecar. Affine mode is not a projective homography; neither mode corrects radial lens distortion or parallax from connector depth differences. Acquire a nearly orthogonal, sufficiently distant photograph and measure references on the faceplate plane. Independent validation remains mandatory for the proposed 0.2 mm target.

## REST API

Base `/api/projects/{pid}/views/{view}`. View is one of `front`, `top`, `left`, `right`, `rear`, `bottom`.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/health` | Health check |
| GET/POST | `/api/projects` | List/create projects (`{"name":"Board"}`) |
| GET | `/api/projects/{pid}` | Read project |
| PUT | `/image` | Multipart `file`; replace view and reset its calibration |
| GET | `/image?image_id=…` | Normalized original image; optional image ID rejects stale requests |
| PUT | `/calibration?image_id=…` | Save calibration (may be incomplete) |
| POST | `/calibration/solve?image_id=…` | Solve without modifying calibration |
| POST | `/export?image_id=…` | Generate PNG |
| POST | `/export/metadata?image_id=…` | Generate JSON sidecar |

Calibration body example:

```json
{
  "mode": "axis", "pixels_per_mm": 20, "tolerance_mm": 0.2,
  "pairs": [
    {"id":"x1","axis":"X","a":{"x":100,"y":70},"b":{"x":1100,"y":70},"distance_mm":200,"role":"fit"},
    {"id":"y1","axis":"Y","a":{"x":100,"y":70},"b":{"x":100,"y":230},"distance_mm":24,"role":"fit"}
  ]
}
```

`image_id` is returned from the view upload/project endpoint; stale versioned image reads and calibration/export operations against a replaced image return 409. Invalid points, unusable geometry and oversized output return 422. Projects stored in `data/<uuid>/project.json` with immutable source files (set `PHOTO2CAD_DATA` to relocate). Single process/single-user prototype: thread lock + atomic JSON replacement, no database, no simultaneous-edit revision tracking beyond image ID, no delete/history UI, no auth, no backup or garbage collection. Replacing an image leaves older source files on disk.

## Structure and tests

```
backend/calibration.py    numerical fit, validation, resampling
backend/main.py           FastAPI, REST, persistence, static frontend
frontend/app.js           React workspace
frontend/model.js         pure coordinate/pair helpers, REST client
frontend/style.css        workspace layout
tests/test_calibration.py numerical unit tests
tests/test_api.py         API integration, persistence and invalid inputs
tests/frontend.test.mjs   Node built-in test runner for JS helpers
tests/test_browser.py     Playwright Chromium full workflow against live FastAPI
examples/                 local example photos (ignored by Git)
scripts/                  setup, launch and verify
```

## Review and validation (0.1.1)

See `REVIEW.md` for findings, regression coverage, and remaining limitations. All 22 backend/API tests and six frontend helper tests passed, with JavaScript syntax checked. The expanded Playwright test was attempted; managed Chromium blocked localhost navigation (`ERR_BLOCKED_BY_ADMINISTRATOR`) before interaction. npm dependency installation also failed with `EAI_AGAIN`. The test must pass against the actual React 18.3.1 runtime on your machine before browser acceptance. No substitute React runtime is included. No real-photo accuracy, SolidCraft import or CNC trial has been performed.

This version uses the same on-disk project format as 0.1.0. Stop any running server before upgrading and back up the `data` directory (or your configured `PHOTO2CAD_DATA`). Do not copy generated `frontend/vendor` from an unrelated installation; run setup. The only stricter calibration data rule is a minimum reference distance of 0.001 mm; any smaller old values must be corrected before saving/exporting.

## Next increments

- M1.1: reference point dragging, magnified cursor/inset, edge snap, measured feature verification, physical datum, crop/ROI and improved fit diagnostics.
- M2: calibrated lens model, projective homography from four or more known coplanar coordinate correspondences (not just arbitrary pair distances), optional robust fitting, plane-depth compensation.
- M3: manual faceplate geometry annotations and DXF export (circle, rectangle, rounded rectangle, drill center; coordinate system and machining offsets explicit).
- M4: classical CV shape proposals: Canny/contours, Hough lines/circles, polygon approximation, connected components, optional template matching; human acceptance and dimensional checks. No LLM dependency.
- M5: shared multi-view mechanical datum and feature correspondence, component bounding boxes from orthogonal views, connector STEP model library, parametric 3D assembly export. Independent planar images do not themselves establish full 3D correspondence or depth; use mechanical reference measurements and calibrated views.

## 0.1.2 — photograph import compatibility

Pillow identifies images by content, not filename or HTTP MIME type. AVIF and MPO are now accepted; install `pillow-heif` for HEIC/HEIF (included in requirements). The application can still start without that optional runtime codec, and reports a specific error for recognized HEIF brands. Install dependencies again when upgrading: `.venv/bin/python -m pip install -r requirements-dev.txt`. Restart the server. Existing projects need no migration. The 25 MiB and 40 MP limits are unchanged; multi-frame PNG/WebP/AVIF remain rejected. MPO uses its first JPEG and HEIF uses the designated primary image; HDR gain maps and other auxiliary images are not used in calibration. Normalized images are still RGB PNGs.

The attached JPEG from the reported issue was accepted by 0.1.1 and 0.1.2; the exact original rejected bytes were not available, so the precise original format is not confirmed. The HEIF decoder could not be installed in the review environment; its codec integration test is skipped when absent. Full browser execution is not revalidated here.

## 0.1.3 — nondestructive rotation and crop, SolidCraft export

Upgrade from 0.1.2 using the incremental patch from the repository root (`git apply --check` then `git apply`). Stop the server and back up your project data first. No additional dependencies or data migration. Existing calibration objects without the new fields use `rotation_deg=0` and `crop=null`.

New optional calibration properties:

```json
{"rotation_deg": -1.25, "crop": {"x": 120, "y": 45, "width": 1000, "height": 230}}
```

- Rotation is applied before calibration: positive angles rotate clockwise in the y-down pixel coordinate system. Stored points are always in EXIF-normalized original image pixel coordinates. Axis labels describe the desired physical axes after rotation; the UI swaps X/Y labels (including an open draft) on exact quarter turns relative to the applied angle, keeping the endpoints, measurements, roles and IDs. For other angles, review the labels if necessary. API callers send the desired axis labels explicitly. If a changed orientation makes a reference invalid, solve reports the invalid reference. Affine fitting may cancel fine manual rotation because the measured reference axes determine the output orientation; choose independent X/Y scaling for explicit rotation. An uncommitted angle hides the previous result and blocks save/export until applied or restored. You can save the incomplete configuration and correct it later.
- Crop bounds are pixel-boundary coordinates in the rotated source frame (not output pixels). Crop is optional; all references, including those outside the crop, remain available and participate in calibration according to their fit/check roles. The full source image is still displayed with the excluded area dimmed. Rotation changes reset the crop only after confirmation, since the crop coordinates are defined in the previous orientation. Reference coordinates and distances are retained. The API accepts rotation and crop together and validates the crop against the resulting frame, rejecting a crop entirely in the empty padding of a rotated photo. Changing either invalidates generated previews.
- The backend composes rotation and calibration into one source-to-mm matrix, then computes the export bounding box from the selected crop or full source. PNG generation resamples once from the normalized original; for an affine crop, pixels outside the transformed crop polygon are white. Raster size is rounded up; width and height always describe the actual output raster, not its unrounded geometric extent. JSON includes rotation, crop, the rotated frame size, output crop polygon, and the composed transformation. The sidecar can contain negative or out-of-image transformed point coordinates when those references lie outside the ROI.
- Output filename: `front_W240.000000mm_H45.000000mm.png` (example). The CAD width field is provided to six decimal places, not a claim of micrometre accuracy. SolidCraft may round its input/display; validate dimensions independently. Manual pixels/mm remains the resolution control. There is no separate post-calibration rectangular crop or automatic resolution mode yet.

New tests cover exact right-angle raster rotation, fine-angle correction, coordinate round trips, crop bounds and masking, preserved outside-ROI references, persistence and backwards compatibility, PNG/metadata consistency, and crop handle geometry. The additional Playwright workflow covers rotated source clicks, interactive crop and handle resizing, generated dimensions, reload, and rotation reset confirmation. See `scripts/verify.sh` for execution.

## 0.1.4 — axis lock and two-point straightening

Incremental upgrade from **0.1.3 R2**. No schema or dependency changes.

- Before measuring, choose **Straighten by two points**. Click two points on a physically horizontal or vertical straight edge. The guide previews the line as the mouse moves. Choose **Straighten to horizontal/vertical left/right**. The four choices show the relative rotation magnitude; positive is clockwise, negative counterclockwise. Since a line has no direction, solutions differ by 180 degrees; choose the small angle to preserve orientation, or the other direction to deliberately turn the photograph upside down. Reversing endpoint order produces the same options. The resulting angle is composed with the applied rotation, normalized, and stored by the existing calibration API. No new interpolation pass. A coincident/subpixel line is rejected. Cancel or clear the line without changing the existing calibration.
- Independent X/Y scaling now locks the second point to the first point's Y (X measurements) or X (Y measurements) **in the rotated viewer**. The mouse guide shows the projected endpoint before clicking. Coordinates still refer to the original photograph. If projection falls outside the source photo, the click is rejected. Numeric source-pixel edits are validated before adding/applying; use **Align B to axis** to project B explicitly, or reselect both endpoints. Affine mode deliberately keeps free endpoints because oblique reference vectors are needed to infer rotation and shear.
- Existing reference coordinates are never silently moved. Changing the rotation or switching from affine to independent X/Y can leave saved references off-axis: a warning invites review. Legacy and direct REST API references retain their previous projection/residual semantics, so existing saved projects remain readable. An axis-locked new reference cannot independently diagnose cross-axis error; check true physical alignment with the straightening tool or affine references.
- The straightening tool is independent of the measurement draft. While active, save, solve, download and copy-width actions are blocked, and an existing preview is hidden. Crop editing and straightening are mutually exclusive. Rotation retains existing measurements and still confirms crop reset.
- Rotate first, crop second, then choose calibration points on the same physical plane. If the photo has noticeable perspective or shear, a single rotation cannot correct all edges.

### 0.1.4 R2 — review corrections

- A second click closer than one source pixel (or less than one pixel along the selected measurement axis) is rejected with a specific message, preserving point A. Explicit alignment of an invalid or too-short draft also leaves the original endpoints intact.
- Apply or reset a pending typed rotation before starting straightening. While straightening, manual rotation and calibration reference controls are disabled; the two-point operation still uses the original rotation/crop confirmation logic. Rejecting that confirmation preserves the selected line, crop and previously computed result.
- The complete CAD result, including the manually selectable width, is hidden whenever a reference draft or image tool is active, a rotation is pending, or the source image is unavailable. PNG and metadata download and clipboard handlers check the same availability rule. Cancelling an operation without changing configuration restores a valid existing preview.
- The backend continues to accept legacy and directly submitted off-axis measurement pairs and report their cross-axis residuals. The strict axis lock applies to new and edited pairs in the web interface, not to the existing REST schema. Real photographs still require independent geometric verification.

### Publishing the repository safely

`data/`, `examples/`, `patches/`, Python caches and virtual environments, generated frontend dependencies and local configuration are ignored by Git. Browser tests generate their own synthetic image in a temporary directory, so no local photographs are required after cloning. `scripts/make_demo.py --output /path/to/demo.png` can generate a separate demo without overwriting existing files.

Ignore rules do not untrack already staged or committed files. Before the first push, inspect `git ls-files` and `git status --short --ignored`. If local data or examples are already tracked, use `git rm -r --cached --ignore-unmatch -- data examples` (keeps files on disk). If private files were previously committed, removing them from the index does not remove them from history; review and clean the history before pushing.
