"""
Road Construction Measurement Engine
Computes real-world physical dimensions (Length, Width, Area, Chainage)
and differentiates Completed Paved Surface vs Under Construction Sections.
"""

from __future__ import annotations
import cv2
import numpy as np
from typing import Dict, Any, Tuple, List


def _contiguous_span(line_mask: np.ndarray, anchor: int | None = None) -> Tuple[int, int, int]:
    """
    Return (start_idx, end_idx, span_len) for the contiguous foreground segment
    in a 1D binary slice. Prevents background gaps from inflating nz[-1] - nz[0].
    """
    nz = np.where(line_mask > 0)[0]
    if len(nz) == 0:
        return 0, 0, 0
    if len(nz) == 1:
        idx = int(nz[0])
        return idx, idx, 1

    breaks = np.where(np.diff(nz) > 2)[0]
    starts = np.insert(nz[breaks + 1], 0, nz[0])
    ends = np.append(nz[breaks], nz[-1])
    lengths = ends - starts + 1

    if anchor is not None:
        containing = np.where((starts <= anchor) & (ends >= anchor))[0]
        if len(containing) > 0:
            best = int(containing[0])
            return int(starts[best]), int(ends[best]), int(lengths[best])

    best = int(np.argmax(lengths))
    return int(starts[best]), int(ends[best]), int(lengths[best])


def estimate_pixel_scale(
    mask: np.ndarray,
    known_road_width_m: float = 7.0,
    gsd_m_per_px: float | None = None
) -> Tuple[float, float]:
    """
    Determine meters_per_pixel scale.
    If gsd_m_per_px is provided, use it directly.
    Otherwise, estimate from median contiguous width of the segmented road mask.
    """
    if gsd_m_per_px is not None and gsd_m_per_px > 0:
        return gsd_m_per_px, gsd_m_per_px * 100.0  # (m/px, cm/px)

    h, w = mask.shape[:2]
    binary = (mask > 0).astype(np.uint8)
    y_coords, _ = np.where(binary > 0)
    if len(y_coords) < 10:
        return 0.05, 5.0

    y_min, y_max = int(np.min(y_coords)), int(np.max(y_coords))
    span_y = y_max - y_min

    row_widths = []
    unclipped_widths = []
    y_start = int(y_min + span_y * 0.10)
    y_end = int(y_max - span_y * 0.08)
    y_step = max(2, (y_end - y_start) // 20)

    for y in range(y_start, max(y_start + 1, y_end), y_step):
        s, e, span_len = _contiguous_span(binary[y, :])
        if span_len > 10:
            row_widths.append(span_len)
            if s > 2 and e < w - 3:
                unclipped_widths.append(span_len)

    chosen_widths = unclipped_widths if len(unclipped_widths) >= 4 else row_widths
    if not chosen_widths:
        chosen_widths = [max(30, int(w * 0.35))]

    median_width_px = float(np.median(chosen_widths))
    m_per_px = known_road_width_m / max(median_width_px, 1.0)
    m_per_px = float(np.clip(m_per_px, 0.004, 0.50))
    return m_per_px, m_per_px * 100.0


def _fit_perspective_width_model(
    binary: np.ndarray,
    y_min: int,
    y_max: int,
    h: int,
    w: int,
) -> Tuple[bool, float, float, float]:
    """
    Detect if a vertical road corridor exhibits strong perspective taper.
    Prefer unclipped rows (where both road edges are visible inside the frame)
    so full-width cropped foreground rows do not flatten the perspective slope.
    """
    span_y = y_max - y_min
    if span_y < max(30, int(h * 0.20)):
        return False, 0.0, 0.0, 18.0

    ys_all, ws_all = [], []
    ys_unclipped, ws_unclipped = [], []
    y_start = int(y_min + span_y * 0.03)
    y_end = int(y_max - span_y * 0.04)
    step = max(2, (y_end - y_start) // 64)

    for y in range(y_start, max(y_start + 1, y_end), step):
        s, e, span_len = _contiguous_span(binary[y, :])
        if span_len > 10:
            ys_all.append(float(y))
            ws_all.append(float(span_len))
            if s > 2 and e < w - 3:
                ys_unclipped.append(float(y))
                ws_unclipped.append(float(span_len))

    use_unclipped = len(ys_unclipped) >= 4
    ys_arr = np.array(ys_unclipped if use_unclipped else ys_all)
    ws_arr = np.array(ws_unclipped if use_unclipped else ws_all)

    if len(ys_arr) < 4:
        return False, 0.0, 0.0, 18.0

    q = max(2, len(ws_arr) // 4)
    w_top = float(np.median(ws_arr[:q]))
    w_bot = float(np.median(ws_arr[-q:]))

    if w_bot / max(w_top, 1.0) < 1.35:
        return False, 0.0, 0.0, 18.0

    slope, intercept = np.polyfit(ys_arr, ws_arr, 1)
    if slope <= 0.15:
        return False, 0.0, 0.0, 18.0

    residuals = np.abs(ws_arr - (slope * ys_arr + intercept))
    keep = residuals <= np.percentile(residuals, 80)
    if np.count_nonzero(keep) >= 5:
        slope, intercept = np.polyfit(ys_arr[keep], ws_arr[keep], 1)

    if slope <= 0.15:
        return False, 0.0, 0.0, 18.0

    w_floor = max(18.0, 0.12 * float(np.max(ws_all)))
    return True, float(slope), float(intercept), float(w_floor)


def extract_road_centerline(mask: np.ndarray) -> List[Tuple[int, int]]:
    """
    Extract smoothed centerline points along the principal road axis.
    In road perspective views, the road extends from near camera (bottom of image)
    towards the horizon/vanishing point (top of road mask).
    """
    h, w = mask.shape[:2]
    binary = (mask > 0).astype(np.uint8)

    y_coords, x_coords = np.where(binary > 0)
    if len(y_coords) < 10:
        return [(w // 2, int(h * 0.85)), (w // 2, int(h * 0.35))]

    y_min, y_max = int(np.min(y_coords)), int(np.max(y_coords))
    x_min, x_max = int(np.min(x_coords)), int(np.max(x_coords))

    span_y = y_max - y_min
    span_x = x_max - x_min

    # Ground perspective street & highway views travel longitudinally (along Y).
    # Only pure top-down orthogonal perpendicular crossings are horizontal.
    is_vertical = not (span_x > 3.0 * span_y and y_max < h * 0.65)

    centerline: List[Tuple[int, int]] = []
    num_samples = 35

    if is_vertical:
        step = max(2, span_y // num_samples)
        for y in range(y_max, y_min, -step):
            s, e, span_len = _contiguous_span(binary[y, :])
            if span_len > 0:
                center_x = (s + e) // 2
                centerline.append((center_x, y))
    else:
        step = max(2, span_x // num_samples)
        for x in range(x_min, x_max, step):
            s, e, span_len = _contiguous_span(binary[:, x])
            if span_len > 0:
                center_y = (s + e) // 2
                centerline.append((x, center_y))

    if len(centerline) < 2:
        return [(w // 2, int(h * 0.85)), (w // 2, int(h * 0.35))]

    # Moving average smoothing
    smoothed = []
    window = 3
    for i in range(len(centerline)):
        start = max(0, i - window)
        end = min(len(centerline), i + window + 1)
        sub = centerline[start:end]
        avg_x = int(np.mean([pt[0] for pt in sub]))
        avg_y = int(np.mean([pt[1] for pt in sub]))
        smoothed.append((avg_x, avg_y))

    return smoothed


def classify_road_surface(
    image: np.ndarray,
    mask: np.ndarray,
    centerline: List[Tuple[int, int]]
) -> Tuple[np.ndarray, np.ndarray, float]:
    """
    Differentiate Completed Paved Surface (Asphalt or Concrete) vs Under Construction
    Earthwork / Loose Gravel:
    1. Warm soil / clay / sandy dirt earthwork (distinct warm hue + moderate/high saturation).
    2. Coarse crushed stone / loose gravel aggregate (high Difference-of-Gaussians pebble
       variance combined with low color saturation so golden-hour smooth asphalt isn't flagged).
    """
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    road_mask = (mask > 0)
    if not np.any(road_mask):
        return np.zeros_like(mask, dtype=np.uint8), np.zeros_like(mask, dtype=np.uint8), 0.0

    hue = hsv[:, :, 0]
    sat = hsv[:, :, 1]
    val = hsv[:, :, 2]

    # Signal 1: Brown/tan/clay soil & sandy shoulders
    is_soil = (hue >= 8) & (hue <= 32) & (sat > 55) & (val > 65) & road_mask

    # Signal 2: Dusty beige/tan mud or earth tracks (lower saturation than wet clay)
    b, _, r = cv2.split(image.astype(np.int16))
    rb_diff = r - b
    is_dusty_earth = (hue >= 6) & (hue <= 28) & (sat >= 16) & (val >= 128) & (rb_diff >= 12) & road_mask

    # Signal 3: Coarse loose gravel / WMM aggregate via DoG pebble texture
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY).astype(np.float32)
    b5 = cv2.GaussianBlur(gray, (5, 5), 0)
    b21 = cv2.GaussianBlur(gray, (21, 21), 0)
    dog_energy = cv2.blur(np.abs(b5 - b21), (15, 15))
    is_coarse_gravel = (dog_energy >= 5.3) & (sat < 30) & road_mask

    raw_unpaved = (is_soil | is_dusty_earth | is_coarse_gravel).astype(np.uint8)
    open_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11))
    close_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15))
    under_const_clean = cv2.morphologyEx(raw_unpaved, cv2.MORPH_OPEN, open_kernel)
    under_const_clean = cv2.morphologyEx(under_const_clean, cv2.MORPH_CLOSE, close_kernel)

    is_paved = road_mask & (under_const_clean == 0)

    paved_mask = is_paved.astype(np.uint8)
    under_const_mask = (road_mask & (under_const_clean > 0)).astype(np.uint8)

    total_road_px = np.count_nonzero(road_mask)
    under_const_px = np.count_nonzero(under_const_mask)
    under_const_ratio = float(under_const_px / max(total_road_px, 1))

    return paved_mask, under_const_mask, under_const_ratio


def measure_road_and_annotate(
    image: np.ndarray,
    mask: np.ndarray,
    known_road_width_m: float = 7.0,
    gsd_m_per_px: float | None = None
) -> Tuple[np.ndarray, Dict[str, Any]]:
    """
    Perform complete geometric measurement of the road:
    - Centerline distance (Length in meters / km; perspective-aware when applicable)
    - Cross-section width profile (Average, Min, Max width in meters)
    - Surface area in square meters
    - Under-construction vs completed breakdown
    - Chainage annotations & engineering HUD
    """
    h, w = image.shape[:2]
    annotated = image.copy()
    binary_mask = (mask > 0).astype(np.uint8)
    total_road_px = int(np.count_nonzero(binary_mask))

    if total_road_px < max(50, int(h * w * 0.005)):
        # No road detected cleanly — render honest empty HUD
        banner_h = 90
        banner_w = min(w - 20, 780)
        banner_rect = np.array([[10, 10], [banner_w, 10], [banner_w, banner_h], [10, banner_h]], np.int32)
        hud_overlay = annotated.copy()
        cv2.fillPoly(hud_overlay, [banner_rect], (15, 23, 42))
        cv2.addWeighted(hud_overlay, 0.88, annotated, 0.12, 0, annotated)
        cv2.polylines(annotated, [banner_rect], True, (239, 68, 68), 1, cv2.LINE_AA)
        cv2.putText(annotated, "BUILDTRACK ROAD MEASUREMENT HUD — NO ROAD DETECTED", (22, 36),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.52, (248, 113, 113), 2, cv2.LINE_AA)
        cv2.putText(annotated, "Upload a clear road/highway image or switch precision to Standard.", (22, 66),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1, cv2.LINE_AA)
        return annotated, {
            "total_length_m": 0.0,
            "total_length_km": 0.0,
            "avg_width_m": 0.0,
            "min_width_m": 0.0,
            "max_width_m": 0.0,
            "total_area_sqm": 0.0,
            "completed_length_m": 0.0,
            "completed_pct": 0.0,
            "completed_area_sqm": 0.0,
            "under_construction_length_m": 0.0,
            "under_construction_pct": 0.0,
            "under_construction_area_sqm": 0.0,
            "gsd_cm_per_px": 0.0,
            "road_mask_coverage_pct": round(float(total_road_px / max(mask.size, 1) * 100.0), 2),
            "scale_method": "none",
            "length_is_approximate": True,
            "no_road_detected": True,
            "measurement_warning": "No clear road corridor was detected in this image.",
            "chainage_start": "Ch 0+000",
            "chainage_end": "Ch 0+000",
            "calibrated_road_width_m": known_road_width_m,
        }

    overlay = image.copy()

    # 1. Scale Calibration & Perspective Geometry Check
    m_per_px, gsd_cm = estimate_pixel_scale(binary_mask, known_road_width_m, gsd_m_per_px)
    centerline = extract_road_centerline(binary_mask)

    y_coords, x_coords = np.where(binary_mask > 0)
    y_min, y_max = int(np.min(y_coords)), int(np.max(y_coords))
    span_y = y_max - y_min
    span_x = int(np.max(x_coords)) - int(np.min(x_coords))
    is_vertical_corridor = not (span_x > 3.0 * span_y and y_max < h * 0.65)

    use_provided_gsd = gsd_m_per_px is not None and gsd_m_per_px > 0
    is_perspective = False
    p_slope, p_intercept, w_floor = 0.0, 0.0, 18.0
    if not use_provided_gsd and is_vertical_corridor:
        is_perspective, p_slope, p_intercept, w_floor = _fit_perspective_width_model(
            binary_mask, y_min, y_max, h, w
        )

    def _expected_width_px(y_val: float) -> float:
        return max(w_floor, p_slope * float(y_val) + p_intercept)

    # 2. Surface Classification (Paved vs Under Construction)
    paved_mask, under_const_mask, under_const_ratio = classify_road_surface(image, binary_mask, centerline)

    # 3. Measure Width Profile along Cross-Sections (contiguous corridor span)
    unclipped_widths_m: List[float] = []
    flat_widths_m: List[float] = []
    point_widths_m: List[float] = []
    unclipped_callouts = []
    all_callouts = []

    for idx, (cx, cy) in enumerate(centerline):
        if is_vertical_corridor:
            s, e, width_px = _contiguous_span(binary_mask[cy, :], anchor=cx)
            if width_px > 5:
                is_clipped = (s <= 2 or e >= w - 3)
                if is_perspective:
                    if is_clipped:
                        width_m = round(float(known_road_width_m), 1)
                    else:
                        exp_w = _expected_width_px(cy)
                        raw_m = known_road_width_m * (width_px / exp_w)
                        width_m = round(float(np.clip(raw_m, 0.50 * known_road_width_m, 1.50 * known_road_width_m)), 1)
                        unclipped_widths_m.append(width_m)
                        unclipped_callouts.append((idx, (s, cy), (e, cy), width_m))
                else:
                    width_m = round(width_px * m_per_px, 1)
                    flat_widths_m.append(width_m)
                    if not is_clipped:
                        unclipped_widths_m.append(width_m)
                    all_callouts.append((idx, (s, cy), (e, cy), width_m))
                point_widths_m.append(width_m)
            else:
                point_widths_m.append(known_road_width_m)
        else:
            s, e, width_px = _contiguous_span(binary_mask[:, cx], anchor=cy)
            if width_px > 5:
                width_m = round(width_px * m_per_px, 1)
                flat_widths_m.append(width_m)
                unclipped_widths_m.append(width_m)
                point_widths_m.append(width_m)
                all_callouts.append((idx, (cx, s), (cx, e), width_m))
            else:
                point_widths_m.append(known_road_width_m)

    callout_pool = unclipped_callouts if (is_perspective and len(unclipped_callouts) >= 2) else all_callouts
    if not callout_pool and is_vertical_corridor:
        # Fallback if entire vertical road is edge-clipped
        for f in (0.20, 0.50, 0.80):
            idx = min(len(centerline) - 1, int(len(centerline) * f))
            cx, cy = centerline[idx]
            s, e, span_len = _contiguous_span(binary_mask[cy, :], anchor=cx)
            if span_len > 5:
                callout_pool.append((idx, (s, cy), (e, cy), point_widths_m[idx]))
        width_callouts = [(p1, p2, wv) for _, p1, p2, wv in callout_pool]
    else:
        picks = sorted({0, len(callout_pool) // 2, max(0, len(callout_pool) - 1)}) if callout_pool else []
        width_callouts = [(callout_pool[p][1], callout_pool[p][2], callout_pool[p][3]) for p in picks]

    if is_perspective:
        active_widths_m = unclipped_widths_m if len(unclipped_widths_m) >= 2 else [known_road_width_m]
        avg_width_m = round(float(np.median(active_widths_m)), 1)
    else:
        active_widths_m = unclipped_widths_m if len(unclipped_widths_m) >= 4 else (flat_widths_m or [known_road_width_m])
        avg_width_m = round(float(np.mean(active_widths_m)), 1)

    min_width_m = round(float(np.min(active_widths_m)), 1)
    max_width_m = round(float(np.max(active_widths_m)), 1)

    # 4. Cumulative Length & Surface Area along Centerline
    cum_dist_m = [0.0]
    area_accum_sqm = 0.0
    focal_px = 0.85 * float(w)

    for i in range(1, len(centerline)):
        x0, y0 = centerline[i - 1]
        x1, y1 = centerline[i]
        if is_perspective:
            w0 = _expected_width_px(y0)
            w1 = _expected_width_px(y1)
            dz = abs(focal_px * known_road_width_m * ((1.0 / w1) - (1.0 / w0)))
            w_mid = 0.5 * (w0 + w1)
            dx_m = abs(x1 - x0) * (known_road_width_m / w_mid)
            seg_m = float(np.hypot(dx_m, dz))
            seg_width = 0.5 * (point_widths_m[i - 1] + point_widths_m[i])
            area_accum_sqm += seg_m * seg_width
        else:
            seg_px = float(np.hypot(x1 - x0, y1 - y0))
            seg_m = seg_px * m_per_px
        cum_dist_m.append(cum_dist_m[-1] + seg_m)

    total_length_m = round(float(cum_dist_m[-1] if cum_dist_m else 0.0), 1)
    total_length_km = round(total_length_m / 1000.0, 3)

    if is_perspective and area_accum_sqm > 0:
        total_area_sqm = round(float(area_accum_sqm), 1)
    else:
        total_area_sqm = round(float(total_road_px * (m_per_px ** 2)), 1)

    under_const_m = round(total_length_m * under_const_ratio, 1)
    completed_m = round(total_length_m - under_const_m, 1)
    under_const_pct = round(under_const_ratio * 100.0, 1)
    completed_pct = round(100.0 - under_const_pct, 1)

    under_const_area_sqm = round(total_area_sqm * under_const_ratio, 1)
    completed_area_sqm = round(total_area_sqm - under_const_area_sqm, 1)

    # 5. Render Color Segmentations & Dimension Lines
    overlay[paved_mask > 0] = (46, 204, 113)         # Emerald Green
    overlay[under_const_mask > 0] = (30, 140, 245)  # Amber-Orange in BGR

    cv2.addWeighted(overlay, 0.40, annotated, 0.60, 0, annotated)

    # Draw Road Boundary Contours
    contours, _ = cv2.findContours(binary_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(annotated, contours, -1, (255, 255, 255), 2, cv2.LINE_AA)

    # Draw Centerline with Chainage Markers
    for i in range(1, len(centerline)):
        cv2.line(annotated, centerline[i - 1], centerline[i], (0, 240, 255), 3, cv2.LINE_AA)

    dist_interval_m = max(5.0, total_length_m / 4.0)
    next_mark_m = 0.0

    for i, (cx, cy) in enumerate(centerline):
        cur_m = cum_dist_m[i]
        if cur_m >= next_mark_m or i == len(centerline) - 1:
            ch_str = f"Ch 0+{int(cur_m):03d}"
            cv2.circle(annotated, (cx, cy), 6, (0, 240, 255), -1, cv2.LINE_AA)
            cv2.circle(annotated, (cx, cy), 8, (15, 23, 42), 2, cv2.LINE_AA)
            cv2.putText(annotated, ch_str, (cx + 12, cy + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (15, 23, 42), 3, cv2.LINE_AA)
            cv2.putText(annotated, ch_str, (cx + 12, cy + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (255, 255, 255), 1, cv2.LINE_AA)
            next_mark_m += dist_interval_m

    # Draw Cross-Section Width Dimension Lines with arrows
    for p_left, p_right, w_val in width_callouts:
        cv2.line(annotated, p_left, p_right, (0, 0, 255), 2, cv2.LINE_AA)
        cv2.circle(annotated, p_left, 4, (0, 0, 255), -1, cv2.LINE_AA)
        cv2.circle(annotated, p_right, 4, (0, 0, 255), -1, cv2.LINE_AA)

        mid_x = (p_left[0] + p_right[0]) // 2
        mid_y = (p_left[1] + p_right[1]) // 2
        w_text = f"W: {w_val}m"
        cv2.putText(annotated, w_text, (mid_x - 20, mid_y - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (15, 23, 42), 3, cv2.LINE_AA)
        cv2.putText(annotated, w_text, (mid_x - 20, mid_y - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1, cv2.LINE_AA)

    # 6. Render Engineering Measurement HUD Panel (Top Banner)
    banner_h = 100
    banner_w = min(w - 20, 780)
    banner_rect = np.array([[10, 10], [banner_w, 10], [banner_w, banner_h], [10, banner_h]], np.int32)

    hud_overlay = annotated.copy()
    cv2.fillPoly(hud_overlay, [banner_rect], (15, 23, 42))
    cv2.addWeighted(hud_overlay, 0.88, annotated, 0.12, 0, annotated)
    cv2.polylines(annotated, [banner_rect], True, (245, 158, 11), 1, cv2.LINE_AA)

    cv2.putText(
        annotated,
        "BUILDTRACK ROAD CONSTRUCTION MEASUREMENT HUD",
        (22, 32),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.55,
        (245, 158, 11),
        2,
        cv2.LINE_AA
    )

    if use_provided_gsd:
        scale_method = "provided_orthomosaic_gsd"
    elif is_perspective:
        scale_method = "perspective_design_width"
    else:
        scale_method = "assumed_design_width"

    row1 = f"VISIBLE ROAD ESTIMATE: ~{total_length_m:.1f} m  |  AVG WIDTH: ~{avg_width_m:.1f} m  |  AREA: ~{total_area_sqm:,.0f} sq.m"
    cv2.putText(annotated, row1, (22, 58), cv2.FONT_HERSHEY_SIMPLEX, 0.46, (255, 255, 255), 1, cv2.LINE_AA)

    row2 = f"UNDER CONSTRUCTION: {under_const_m:.1f} m ({under_const_pct:.1f}%)  |  COMPLETED: {completed_m:.1f} m ({completed_pct:.1f}%)"
    cv2.putText(annotated, row2, (22, 82), cv2.FONT_HERSHEY_SIMPLEX, 0.46, (80, 220, 255), 1, cv2.LINE_AA)

    measurements: Dict[str, Any] = {
        "total_length_m": total_length_m,
        "total_length_km": total_length_km,
        "avg_width_m": avg_width_m,
        "min_width_m": min_width_m,
        "max_width_m": max_width_m,
        "total_area_sqm": total_area_sqm,
        "completed_length_m": completed_m,
        "completed_pct": completed_pct,
        "completed_area_sqm": completed_area_sqm,
        "under_construction_length_m": under_const_m,
        "under_construction_pct": under_const_pct,
        "under_construction_area_sqm": under_const_area_sqm,
        "gsd_cm_per_px": round(gsd_cm, 2),
        "road_mask_coverage_pct": round(float(total_road_px / max(mask.size, 1) * 100.0), 2),
        "scale_method": scale_method,
        "length_is_approximate": True,
        "measurement_warning": (
            "GSD scale is only valid for an orthorectified/top-down orthomosaic; perspective photos can distort length."
            if use_provided_gsd else
            "Perspective-corrected visible-section estimate calibrated from design width. Use a GPS/GNSS trace or orthomosaic GSD for certified survey length."
        ),
        "chainage_start": "Ch 0+000",
        "chainage_end": f"Ch 0+{int(total_length_m):03d}",
        "calibrated_road_width_m": known_road_width_m,
    }

    return annotated, measurements
