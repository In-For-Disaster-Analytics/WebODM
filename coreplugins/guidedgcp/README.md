# Guided GCPs

Guided GCPs is a task-aware editor for creating an ODM `gcp_list.txt` from image marks and coordinates. It uses the images already attached to a WebODM task. The plugin ships **disabled**; enable it in **Administration → Plugins** after validating it in your environment. The existing POSM GCP Interface remains available.

## Use the editor

Open a task with uploaded images from the dashboard and select **Guided GCPs**. You need project view permission to open the workspace and project change permission to preview a survey sheet, save, export, or apply points. Public-task visibility by itself does not grant access to this editor.

1. Set one horizontal CRS for the draft, such as `EPSG:4326`. Enter surveyed coordinates, import a survey CSV, or pick an **approximate** position on the external Esri Satellite or OpenStreetMap basemap. Name the coordinate source. A position copied solely from the task's own orthophoto is not independent control.
2. If any point has elevation, choose the elevation datum and units for the draft. The editor accepts meters or feet and writes heights in meters. Leave elevation blank if it is unknown; the file then contains `nan` for that point's Z and the point constrains horizontal position only. ODX on LS6 handles this from runtime `shared-425d0c85-gcpnan` (nodeodm-ls6 PR #11); older runtimes crash with `OverflowError: cannot convert float infinity to integer`.

   **Fill height** (per point) and **Fill missing heights** (all control points) look the height up instead. The `height` route first searches the DSO STAC terrain catalogue (`WO_STAC_API_URL`, Collections tagged `dso:terrain-dem`, today Texas Terrain 1 m county lidar DTMs). It samples the DTM at the point and converts NAVD88 to ellipsoidal heights with the terrain layer's geoid grid (`app/terrain.py`), refusing when the grid is missing. When no terrain covers the point, or the catalogue fails, it falls back to this task's `odm_dem/dsm.tif`, which follows the first run's camera GPS heights. Filled heights are ellipsoidal metres, so the draft's datum becomes ellipsoidal/m, and the source is saved on the point as `height_source`. The route also samples 2 m around the point. When the highest and lowest values differ by more than 1 m (a roof edge or wall), the editor offers the roof, ground or centre height instead of choosing silently. Checkpoints are never filled.
3. Select a point, review candidate images, and click the same feature in each image to confirm its pixel position. Click an image or **Zoom to mark** to open the full-screen viewer: scroll to zoom at the cursor, drag to pan, and click to place the mark. Once you zoom past the preview's resolution the viewer loads the original pixels for the visible area, and above 300% it shows them as crisp squares. 16-bit and float bands, such as multispectral TIFFs, are contrast-stretched per image. Arrow keys step through the listed images, **Esc** closes the viewer, and **0** and **1** switch between fit and full resolution. Search by filename to inspect images outside the candidate list. Suggested marks are never accepted automatically. Remove or correct marks before saving.
4. Use **Save draft**, **Export GCP file**, **Apply to task**, then **Submit processing task** as separate actions. Each task submission may incur compute cost. Save, Export and Apply sit in a bar at the bottom of the window, with the status messages and an **Unsaved changes** flag beside them; the browser asks before you leave the page with unsaved changes. When Apply creates a new task, the status line links to it. The point list stays beside the work, **Import CSV…** opens the CSV importer, and **How this works** is open on your first visit and closed after that.

**Proposed marks.** On a completed task, as soon as you place a mark every other overlapping image gets a proposed mark. In the viewer, drag any mark to the exact spot, press **A** to accept a proposal or **Delete** to remove it; both jump to the next image you have not decided yet (**N** or **Next to decide** jumps without deciding, and the arrow keys browse in order without wrapping). Cards have **Accept** and **Remove** buttons, and **Accept all** accepts every remaining proposal at once. Removed proposals are saved with the draft and stay hidden until you click **Restore**.

**Distinct views first.** Survey flights take many near-identical frames. Images that see the point from within 10° of each other are grouped: each group's most central image is shown with a "+N similar" count, and the rest are hidden until you click **Show similar views**. The proposal bar counts how many distinct views you have decided. A few well-separated hand marks make every proposal precise, so check a handful of distinct views, then use **Accept all**, which also covers the hidden similar views. A mark you drag or place yourself counts as hand-placed. Proposals are computed only from hand-placed marks, so accepting a proposal never reinforces its own error.

**Predicted marks.** On a completed task, each confirmed mark updates the predictions in every other overlapping image. After one mark, each image shows a dashed line that the point must lie on, with a best guess on it from the task DSM (or the point's position when there is no DSM). After two or more marks, the rays from your marks are triangulated and the point is projected into every image; the candidate panel reports the largest disagreement between your marks in pixels, which flags a misplaced mark. On LS6 test data, predictions from two marks with two pixels of click error landed a median of 2.5 px from the true position, and three marks about 2 px. These predictions use only the images, so they work even when the point's coordinates are approximate.

**Filter images to the map view.** Scroll on the map to zoom at the cursor. Tick **Filter images to map view** to list only the images that may cover the visible area (on a task with camera poses, images without a pose, such as extra multispectral bands, are hidden), with their ground footprints drawn on the map; hovering a thumbnail highlights its footprint and clicking it opens the viewer. On a completed task, footprints are each camera's view ray-cast onto the task's lowest and highest ground (DSM percentiles, or the point cloud's bounds), so they may include slightly more than an image sees. Without camera poses, images are matched by GPS position within a widened view.

For **Fresh** mode, images with EXIF GPS are ranked by distance to the point. If GPS is missing, choose images manually. The editor does not claim that this ranking is a camera footprint. A completed task with `shots.geojson` and `cameras.json` is labeled **Refine** mode: a point with a height is projected through each camera (OpenSfM perspective and Brown lens models, with distortion) and the candidate images show a suggested mark. On LS6 output the suggestion lands within a few pixels on nadir imagery and within roughly ten pixels on oblique urban imagery (see `validation/README.md`). Shots from unsupported lens models, images processed at a different size, or points without a height fall back to GPS ranking. An administrator can disable projection with `WO_GUIDED_GCP_PROJECTION_VALIDATED=NO`.

**Approximate coordinates are not surveyed GCPs.** They may help coarse placement, but can repeat or worsen a reconstruction's location error. Applying a draft containing approximate points requires an acknowledgement. Only independently surveyed points may be marked as checkpoints; checkpoints appear in the file with `CHK-` before their name.

## Import a survey sheet

Choose a UTF-8 CSV (maximum 1 MiB and 5,000 data rows), enter its EPSG horizontal CRS, and preview it. The preview reports row errors and does not change the draft. Select valid rows on each preview page and add them explicitly. All points in a draft must use the same horizontal CRS; the editor does not reproject imported rows to an existing draft CRS.

The automatic header names are:

| Field | Accepted headers |
| --- | --- |
| Point name | `id`, `point_id`, `name`, `label` |
| X | `x`, `lon`, `longitude`, `easting` |
| Y | `y`, `lat`, `latitude`, `northing` |
| Optional Z | `z`, `elevation`, `altitude`, `height` |
| Optional role | `role`, `type` |

Headers are matched without regard to case. Use **Map unusual CSV headers** when your sheet uses other column names. Roles `gcp`/`control` and `checkpoint`/`check` are recognized; a point name beginning `CHK-` is imported as a checkpoint. For `EPSG:4326`, X means longitude and Y means latitude. Review axis order, units, and height datum before accepting rows; the importer does not infer them.

Example:

```csv
id,lon,lat,elevation,role
GCP-1,-97.7421,30.2879,185.4,gcp
CHK-1,-97.7416,30.2882,185.1,checkpoint
```

Choose the draft's elevation datum and units before adding rows with Z. Point names must be unique. The manual form accepts letters, numbers, `_`, and `-`; CSV names may also contain `.`. CSV rows with duplicate names or invalid coordinates appear as preview errors.

## Save, export, apply, and submit

- **Save draft** writes editable data to private plugin storage outside the task input directory. It does not change processing inputs. If another editor has saved a newer revision, reload before saving again.
- **Export GCP file** downloads `gcp_list.txt` from the saved revision without changing task inputs. At least one confirmed image mark is required.
- **Apply to task** writes the file into an uncommitted partial task. For a completed task, it prepares a new private partial task from validated source images and supported input files, leaving the completed task and outputs untouched. An existing, unmanaged GCP file on a fresh task is not overwritten. Apply does not start processing.
- **Submit processing task** calls WebODM's normal task commit route after a separate compute-cost acknowledgement. The user who submits must satisfy WebODM's existing allocation and Tapis requirements. The editor hides Submit if an already-applied task is no longer uncommitted.

Before enabling Apply for production users, run a representative ClusterODX/LS6 processing test that confirms `gcp_list.txt` reaches ODX. Local API tests verify task preparation but do not prove this remote handoff.

### Copies, source drafts and failed runs

On a completed task, Apply makes a copy. The draft stays on the source task, so the copy's own workspace starts empty; instead it shows a link back to the source. The source shows the copy's status (not submitted, queued, running, failed, completed, canceled). If the copy failed or was canceled, the source offers **Apply again (new copy)** (sends `reapply: true` to `apply`, honoured only for a failed or canceled copy) and **Restart that task**. `state` returns `source_task` and `applied_task` for this.

### Marks that cannot be used

A mark only gives a camera ray when the reconstruction positioned its photo (it is in `shots.geojson`) with a supported camera. Marks on other photos are kept in the draft and written to the GCP file, but they cannot feed predictions. The candidates message says "Used N of your M marks" and why the rest were set aside, and the `estimate` object carries `marks`, `marks_total`, `dropped` and, when triangulation was refused, `combine_failed`.

### Settings

`WO_GUIDED_GCP_BASEMAPS` (optional, a list of dicts with `id`, `name`, `tile_url` using `{z}`, `{x}`, `{y}`, and optional `attribution`, `attribution_url`) replaces the default Esri and OpenStreetMap basemaps. Translatable text for `workspace.js` is listed in `strings.py`; the page template is fully wrapped in `{% trans %}`, but many notices built inside `workspace.js` are still English only.

## API and rollout notes

The plugin mounts task-scoped routes under `/api/plugins/guidedgcp/task/{task_id}/`: `state`, `survey-preview`, `candidates`, `height`, `footprints`, `crop/{image}`, `draft`, `export`, and `apply`. `candidates` accepts the point's confirmed marks and returns predictions, the 3D estimate, and, after one mark, a line per image. `crop` takes optional `rw` and `rh` source-pixel region sizes and downsamples the region to at most `size` (2048) pixels. All routes require an authenticated user with the relevant project permission. Crop and candidate endpoints are rate-limited, and input sizes, image names, point names, and pixel bounds are validated server-side.

Projection is on by default and can be switched off with `WO_GUIDED_GCP_PROJECTION_VALIDATED=NO`. Its conventions were verified on 2026-12-03 against two LS6 tasks (`validation/README.md`), and `tests_service.py` pins them with a real shot and camera from that output. Disable the plugin to roll back the editor; previously exported files and created WebODM tasks remain ordinary task artifacts.
