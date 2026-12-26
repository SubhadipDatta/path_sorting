# Path Sorting (QGIS Plugin)

**Path Sorting** is a QGIS 3 and QGIS 4 plugin that standardizes the direction of line features relative to a reference point layer—useful for electrical, water, telecom, drainage, and other directional utility networks.

## Features

- **Movable Dockable Panel:** Opens cleanly in the bottom-left dock area from the toolbar button (`Vector -> Path Sorting`) and can be dragged or floated anywhere in QGIS.
- **Visual Direction Modes:**
  - **Towards Point (`──▶ ●`):** Ensures the line **end** connects to the reference point (reverses lines whose start touches the point).
  - **From Point (`● ──▶`):** Ensures the line **start** connects to the reference point (reverses lines whose end touches the point).
- **Strict Endpoint Validation:** Checks points against line **endpoints only** when layers are selected and before running. Warns if any points touch only intermediate segments/middles or are unconnected, lets you select unmatched points on the map, and ignores non-endpoint touches when running.
- **In-Place Editing with GeoPackage Backup & Undo Safety:**
  - Edits the selected line layer in place (supports both single-part `LineString` and `MultiLineString`, plus optional *Selected features only*).
  - Optionally writes a timestamped `.gpkg` backup in the source layer's folder (or a user-selected local folder if the source is remote/memory/read-only).
  - If backup creation is unavailable or unchecked, **Auto-save** is automatically disabled and the layer stays in Edit Mode so you can inspect, **Undo / Redo**, **Save Edits**, or **Restore Backup**.
- **Network & Preview Helpers:** Configurable endpoint tolerance, optional connected-line propagation along downstream/upstream chains, and a non-destructive *Show direction arrows* toggle.
- **Processing Toolbox Support:** Includes *Sort Line Directions by Reference Points* under **Path Sorting -> Vector geometry**.

## Authors

- Subhadip Datta
- Rakesh Kr. Giri

## License

GNU General Public License v3.0 (see [LICENSE](LICENSE)).
