import numpy as np
import pandas as pd
from PIL import Image


def _color_mask(img: np.ndarray, color: tuple, tolerance: int) -> np.ndarray:
    """Boolean mask of pixels within `tolerance` of `color` on each RGB channel."""
    return (
        (np.abs(img[:, :, 0].astype(int) - color[0]) <= tolerance) &
        (np.abs(img[:, :, 1].astype(int) - color[1]) <= tolerance) &
        (np.abs(img[:, :, 2].astype(int) - color[2]) <= tolerance)
    )


def _max_run(arr: np.ndarray) -> int:
    """Length of the longest consecutive True run in a 1-D boolean array."""
    if not arr.any():
        return 0
    a = arr.astype(np.int8)
    diff = np.diff(a, prepend=0, append=0)
    starts = np.where(diff == 1)[0]
    ends = np.where(diff == -1)[0]
    return int((ends - starts).max())


def _contiguous_cluster(rows: np.ndarray, anchor: int, gap: int = 2) -> np.ndarray:
    """Return the run of rows contiguous with anchor (allowing gaps up to `gap` px)."""
    idx = int(np.argmin(np.abs(rows - anchor)))
    lo, hi = idx, idx
    while lo > 0 and rows[lo - 1] >= rows[lo] - gap:
        lo -= 1
    while hi < len(rows) - 1 and rows[hi + 1] <= rows[hi] + gap:
        hi += 1
    return rows[lo:hi + 1]


def detect_bbox(
    img: np.ndarray,
    axis_color: tuple,
    axis_tolerance: int = 40,
) -> tuple:
    """Detect the plot bounding box by finding axis lines.

    Parameters
    ----------
    img : np.ndarray
        (H x W x 3) uint8 RGB array.
    axis_color : tuple of int
        RGB color of the axis lines.
    axis_tolerance : int
        Per-channel tolerance when matching axis_color.

    Returns
    -------
    tuple
        (plot_left, plot_right, plot_top, plot_bottom) pixel coordinates.
    """
    h, w = img.shape[:2]
    axis_mask = _color_mask(img, axis_color, axis_tolerance)

    # LEFT: first column (scanning left→right) where axis pixels form a long vertical run.
    plot_left = int(w * 0.05)
    for x in range(0, int(w * 0.5)):
        if _max_run(axis_mask[:, x]) >= h * 0.3:
            plot_left = x
            break

    # RIGHT: first column (scanning right→left) where axis pixels form a long vertical run.
    # Falls back to rightmost non-white pixel if no vertical run is found.
    plot_right = int(w * 0.99)
    for x in range(w - 1, plot_left, -1):
        if _max_run(axis_mask[:, x]) >= h * 0.3:
            plot_right = x
            break
    else:
        gray = 0.299 * img[:, :, 0] + 0.587 * img[:, :, 1] + 0.114 * img[:, :, 2]
        non_white = gray < 252
        right_cands = np.where(non_white.any(axis=0))[0]
        plot_right = int(right_cands[-1]) if len(right_cands) > 0 else int(w * 0.99)

    # Inner column slice bounded by the detected left/right edges.
    # Using both edges here means the top/bottom threshold is calibrated against the
    # actual plot width rather than a loose estimate, preventing false positives outside the box.
    inner_cols = slice(plot_left + 5, plot_right - 5)
    inner_width = plot_right - plot_left

    # BOTTOM: first row (scanning bottom→top) where axis pixels form a long horizontal run.
    plot_bottom = int(h * 0.9)
    for y in range(h - 1, h // 2, -1):
        if _max_run(axis_mask[y, inner_cols]) >= inner_width * 0.3:
            plot_bottom = y
            break

    # TOP: first row (scanning top→down) with a long horizontal axis-color run.
    plot_top = int(h * 0.05)
    for y in range(0, plot_bottom):
        if _max_run(axis_mask[y, inner_cols]) >= inner_width * 0.3:
            plot_top = y
            break

    return plot_left, plot_right, plot_top, plot_bottom


def extract_data(
    image,
    x_min,
    x_max,
    y_min: float,
    y_max: float,
    axis_color: tuple,
    line_color: tuple,
    axis_tolerance: int = 40,
    line_tolerance: int = 40,
    min_thickness: int = 2,
    max_jump: float = 0.15,
) -> pd.DataFrame:
    """Extract data from an XY plot image by detecting axis boundaries and tracing a colored line.

    Parameters
    ----------
    image : str, PIL.Image, or np.ndarray
        Path to image file, a PIL Image, or an (H x W x 3) uint8 RGB array.
    x_min, x_max : float or pd.Timestamp
        Data values corresponding to the left and right edges of the plot area.
    y_min, y_max : float
        Data values corresponding to the bottom and top edges of the plot area.
    axis_color : tuple of int
        RGB color of the axis lines used to detect the plot bounding box.
    line_color : tuple of int
        RGB color of the data line to extract.
    axis_tolerance : int
        Per-channel tolerance when matching axis_color.
    line_tolerance : int
        Per-channel tolerance when matching line_color.
    min_thickness : int
        Minimum number of contiguous matching pixels required in a column.
        Columns with fewer matches are skipped (filters isolated noise pixels).
    max_jump : float
        Maximum allowed deviation from recent trajectory, as a fraction of the
        plot height. Columns whose best cluster exceeds this are skipped (filters
        spikes from legend text or overlapping series). Set to 0 to disable.

    Returns
    -------
    pd.DataFrame
        Columns ``x`` and ``y`` with extracted data points, sorted by ``x``.
    """
    # --- Load image ---
    if isinstance(image, (str, bytes)):
        img = np.array(Image.open(image).convert('RGB'))
    elif isinstance(image, Image.Image):
        img = np.array(image.convert('RGB'))
    else:
        img = np.asarray(image)

    plot_left, plot_right, plot_top, plot_bottom = detect_bbox(img, axis_color, axis_tolerance)

    # --- Detect line pixels within plot area ---
    line_mask = _color_mask(img, line_color, line_tolerance)
    plot_mask = np.zeros_like(line_mask)
    plot_mask[plot_top:plot_bottom, plot_left:plot_right] = (
        line_mask[plot_top:plot_bottom, plot_left:plot_right]
    )

    pixel_height = plot_bottom - plot_top
    jump_limit = max_jump * pixel_height  # absolute pixel limit

    # For each x-pixel column:
    #  1. Skip if fewer than min_thickness matching pixels (noise filter).
    #  2. Use the recent trajectory to pick an anchor row.
    #  3. Expand to the full contiguous cluster around that anchor — this
    #     captures the complete line width even at sharp peaks/troughs, so
    #     the cluster median lands at the true line centre rather than an edge.
    #  4. Skip if the cluster centre deviates too far from recent trajectory
    #     (spike filter for legend text / overlapping series).
    x_pixels = []
    y_pixels = []
    y_history: list = []
    _HISTORY = 5

    for x in range(plot_left, plot_right + 1):
        rows = np.where(plot_mask[:, x])[0]
        if len(rows) == 0:
            continue

        if not y_history:
            # No prior context — seed from the global median.
            cluster = rows
            y = float(np.median(cluster))
        else:
            recent_y = float(np.mean(y_history[-_HISTORY:]))
            anchor = int(rows[np.argmin(np.abs(rows.astype(float) - recent_y))])
            cluster = _contiguous_cluster(rows, anchor)

            if len(cluster) < min_thickness:
                continue

            y = float(np.median(cluster))

            if jump_limit > 0 and abs(y - recent_y) > jump_limit:
                continue  # spike — skip this column

        x_pixels.append(x)
        y_pixels.append(y)
        y_history.append(y)

    if not x_pixels:
        return pd.DataFrame(columns=['x', 'y'])

    x_pixels = np.array(x_pixels)
    y_pixels = np.array(y_pixels)

    # --- Map pixel coordinates to data values ---
    pixel_width = plot_right - plot_left

    # X: pixel increases left→right, matching data direction.
    if isinstance(x_min, pd.Timestamp):
        total_seconds = (x_max - x_min).total_seconds()
        x_data = [
            x_min + pd.Timedelta(seconds=total_seconds * (px - plot_left) / pixel_width)
            for px in x_pixels
        ]
    else:
        x_data = x_min + (x_max - x_min) * (x_pixels - plot_left) / pixel_width

    # Y: pixel increases top→down, so invert relative to data direction.
    y_data = y_min + (y_max - y_min) * (plot_bottom - y_pixels) / pixel_height

    df = pd.DataFrame({'x': x_data, 'y': y_data})
    return df.sort_values('x').reset_index(drop=True)
