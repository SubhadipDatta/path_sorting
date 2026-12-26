# Path Sorting (QGIS Plugin)

**Path Sorting** is a QGIS 3 and QGIS 4 plugin that standardizes the direction of line features relative to a reference point layer—useful for electrical, water, telecom, drainage, and other directional utility networks.

## Features

- **Movable Dockable Panel & Direct Access:** Opens cleanly in the bottom-left dock area from the toolbar icon or **Vector → Path Sorting** (movable/floatable anywhere in QGIS), with a built-in **`? Help`** guide button.
- **Visual Direction Modes:**
  - **Towards Point (`──▶ ●`):** Ensures the line **end** connects to the reference point (reverses lines whose start touches the point).
  - **From Point (`● ──▶`):** Ensures the line **start** connects to the reference point (reverses lines whose end touches the point).
- **Selected Features & Strict Endpoint Validation:**
  - Filter by **Selected line features only** and/or **Selected point features only**.
  - Checks points against line **endpoints only** when layers are selected and before running. Warns if points touch only intermediate segments/middles or are unconnected, and lets you **Select & Zoom Unmatched** points to snap/inspect them or ignore them on run.
- **Matching, GCS/PCS Warning & Arrow Preview:**
  - Configurable **Tolerance** (automatically warns when the line layer uses a Geographic CRS in degrees instead of a Projected CRS in meters).
  - **Follow connected line chain (multi-hop):** Optionally aligns lines connected end-to-end beyond the first point-touched line.
  - **Show direction arrows on layer:** Temporarily overlays filled orange arrowheads along lines and restores the original style when unchecked.
- **In-Place Editing with GeoPackage Backup & Undo Safety:**
  - Edits the selected line layer in place (supports both single-part `LineString` and `MultiLineString`).
  - Creates a `.gpkg` backup before editing (defaulting to the line layer's folder, or customizable via **Change Backup Location...**).
  - When Backup is OFF or unavailable, **Auto-save** is automatically disabled and the layer stays in Edit Mode so you can inspect, **Undo / Redo**, **Save Edits**, or **Restore Backup**.
- **Processing Toolbox Support:** Includes *Sort Line Directions by Reference Points* under **Path Sorting → Vector geometry**.

## Authors

- Subhadip Datta
- Rakesh Kr. Giri

## License

GNU General Public License v3.0 (see [LICENSE](LICENSE)).
