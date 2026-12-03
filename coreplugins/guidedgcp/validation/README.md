# Projection validation (2026-12-03)

These scripts are not part of the WebODM test suite. They were run once, against real
LS6 output, to verify the camera-projection conventions used by `gcp_service.project_world_point`
before enabling projected marks. Re-run them if ODX changes how `shots.geojson` or
`cameras.json` are written.

They need `numpy`, `laspy[lazrs]`, `pillow`, `pyproj`, `rasterio`, and `scipy` (a Python 3.13
virtualenv was used; `lazrs` has no wheel for newer interpreters). Point each one at a directory
holding a task's original images next to `assets/odm_report/shots.geojson`, `assets/cameras.json`,
`assets/odm_georeferencing/odm_georeferenced_model.laz`, and optionally `assets/odm_dem/dsm.tif`.

## What is checked

* `validate_projection.py <task_dir> [range] [step] [max_points]` projects the task's own colored
  point cloud into each image, keeps the nearest points per 6 px cell, and measures the grayscale
  correlation between point colour and image colour as a function of a global pixel shift. A
  correct projection has its best agreement at a shift of (0, 0). It also reports the agreement
  with the inverse rotation, without distortion, and with random pairing, as controls.
* `pair_transfer.py <task_dir> [cloud_cell_m]` runs the plugin's intended workflow end to end: Harris
  corners in image A are ray-cast onto the DSM (or a top surface rasterised from the point cloud),
  projected into image B, and compared with where normalized cross-correlation actually finds the
  same patch in B. `MAXBASE` (metres between camera centres, default 60) limits which pairs run.

## Conventions confirmed

* `translation` is the camera centre in the task CRS (UTM, offset already added by ODX) and
  `rotation` is the world-to-camera axis-angle: camera coordinates are `R · (X − C)`.
* The Brown model (`focal_x`, `focal_y`, `c_x`, `c_y`, `k1`, `k2`, `k3`, `p1`, `p2`) and the
  perspective model (`focal`, `k1`, `k2`) follow OpenSfM's forward projection in normalized image
  coordinates scaled by `max(width, height)`.
* Pixel `(0, 0)` is the centre of the top-left pixel: `px = u · max_side + (width − 1) / 2`. This is
  the inverse of what the ODX GCP reader applies in `GCPFile.export_opensfm_json`.
* Every production camera inspected on 2026-12-03 (six LS6 tasks, DJI M3M and M4E) uses the Brown
  model with non-zero distortion. The earlier "perspective with zero distortion only" gate would
  never have produced a suggestion.
* Shots whose `camera` id carries a `v2 ` prefix match `cameras.json` keys without the prefix.

## Results

Task d08a54b5 (project 1, 24 nadir images, 2048 × 1534, EPSG:32604, 4,505-point cloud):

| Check | Result |
| --- | --- |
| Best colour agreement at shift (0, 0) | 14 of 23 images on a 4 px grid; 10 of 23 at exactly (0, 0) on a 2 px grid, the rest within a few px for nadir frames |
| Agreement, correct vs 24 px shift vs no distortion vs inverse rotation (1 − r, lower is better) | 0.44 vs 0.54 vs 0.50 vs about 1.0 |
| Click transfer between overlapping frames (11 pairs) | median offset 4.5 px; best pairs 0.7 to 1.2 px |

Task 59752f22 (project 33, 173 oblique urban images, 5280 × 3956, EPSG:32618, DSM available):

| Check | Result |
| --- | --- |
| Agreement, correct vs no distortion vs inverse rotation | 0.62 vs 0.71 vs about 1.0 |
| Click transfer via DSM between consecutive frames (6 pairs) | median offset 4.1 px; 2 to 3 px on roofs and ground, worse on facades where the DSM does not describe the surface |

Conclusion: predicted marks land within a few pixels on nadir imagery and within roughly ten pixels
on oblique urban imagery, which is well inside the 500 px crop the editor shows around a suggestion.
Suggestions remain advisory: the user confirms every mark.
