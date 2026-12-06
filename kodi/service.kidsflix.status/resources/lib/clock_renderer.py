from datetime import datetime
import glob
import hashlib
import math
import os
import struct
from typing import Dict, List, Optional, Tuple
import zlib


def _parse_hhmm_minutes(text: str) -> Optional[int]:
    parts = str(text or "").strip().split(":")
    if len(parts) < 2:
        return None
    try:
        hours = int(parts[0])
        minutes = int(parts[1])
    except ValueError:
        return None
    if hours == 24 and minutes == 0:
        return 1440
    if 0 <= hours <= 23 and 0 <= minutes <= 59:
        return hours * 60 + minutes
    return None


def half_day_sectors(
    windows: Optional[List[Dict[str, str]]],
    is_pm: bool,
    enforced: bool = True,
) -> List[Tuple[int, int]]:
    """Return allowed (start_min, end_min) sectors in [0, 720] for AM or PM half."""
    if not enforced:
        return [(0, 720)]
    if not windows:
        return []

    half_start = 720 if is_pm else 0
    half_end = half_start + 720
    sectors: List[Tuple[int, int]] = []
    for win in windows:
        if not isinstance(win, dict):
            continue
        start_m = _parse_hhmm_minutes(win.get("start", ""))
        end_m = _parse_hhmm_minutes(win.get("end", ""))
        if start_m is None or end_m is None or end_m <= start_m:
            continue
        clipped_start = max(start_m, half_start)
        clipped_end = min(end_m, half_end)
        if clipped_end > clipped_start:
            sectors.append((clipped_start - half_start, clipped_end - half_start))
    return sectors


def _blend_px(buf: bytearray, idx: int, r: int, g: int, b: int, alpha: float) -> None:
    if alpha <= 0.0:
        return
    if alpha > 1.0:
        alpha = 1.0
    dst_r = buf[idx]
    dst_g = buf[idx + 1]
    dst_b = buf[idx + 2]
    dst_a = buf[idx + 3] / 255.0

    out_a = alpha + dst_a * (1.0 - alpha)
    if out_a <= 1e-6:
        return
    inv = 1.0 - alpha
    buf[idx] = int(round((r * alpha + dst_r * dst_a * inv) / out_a))
    buf[idx + 1] = int(round((g * alpha + dst_g * dst_a * inv) / out_a))
    buf[idx + 2] = int(round((b * alpha + dst_b * dst_a * inv) / out_a))
    buf[idx + 3] = int(round(out_a * 255.0))


def _dist_segment(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
    vx = x2 - x1
    vy = y2 - y1
    len_sq = vx * vx + vy * vy
    if len_sq <= 1e-9:
        return math.hypot(px - x1, py - y1)
    t = ((px - x1) * vx + (py - y1) * vy) / len_sq
    if t < 0.0:
        t = 0.0
    elif t > 1.0:
        t = 1.0
    proj_x = x1 + t * vx
    proj_y = y1 + t * vy
    return math.hypot(px - proj_x, py - proj_y)


def _draw_segment(
    buf: bytearray,
    size: int,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    half_width: float,
    color: Tuple[int, int, int, float],
) -> None:
    r, g, b, base_a = color
    pad = half_width + 1.5
    min_x = max(0, int(math.floor(min(x1, x2) - pad)))
    max_x = min(size - 1, int(math.ceil(max(x1, x2) + pad)))
    min_y = max(0, int(math.floor(min(y1, y2) - pad)))
    max_y = min(size - 1, int(math.ceil(max(y1, y2) + pad)))
    for y in range(min_y, max_y + 1):
        py = y + 0.5
        row_off = y * size * 4
        for x in range(min_x, max_x + 1):
            px = x + 0.5
            d = _dist_segment(px, py, x1, y1, x2, y2)
            cov = half_width + 0.5 - d
            if cov > 0.0:
                if cov > 1.0:
                    cov = 1.0
                _blend_px(buf, row_off + x * 4, r, g, b, base_a * cov)


def _draw_disc(
    buf: bytearray,
    size: int,
    cx: float,
    cy: float,
    radius: float,
    color: Tuple[int, int, int, float],
) -> None:
    r, g, b, base_a = color
    min_x = max(0, int(math.floor(cx - radius - 1.5)))
    max_x = min(size - 1, int(math.ceil(cx + radius + 1.5)))
    min_y = max(0, int(math.floor(cy - radius - 1.5)))
    max_y = min(size - 1, int(math.ceil(cy + radius + 1.5)))
    for y in range(min_y, max_y + 1):
        dy = (y + 0.5) - cy
        row_off = y * size * 4
        for x in range(min_x, max_x + 1):
            dx = (x + 0.5) - cx
            cov = radius + 0.5 - math.hypot(dx, dy)
            if cov > 0.0:
                if cov > 1.0:
                    cov = 1.0
                _blend_px(buf, row_off + x * 4, r, g, b, base_a * cov)


def _draw_am_sun(buf: bytearray, size: int, cx: float, cy: float, scale: float) -> None:
    gold = (251, 191, 36, 1.0)
    core_r = 0.072 * scale
    ray_in = 0.100 * scale
    ray_out = 0.138 * scale
    for k in range(8):
        ang = k * (math.pi / 4.0)
        _draw_segment(
            buf,
            size,
            cx + ray_in * math.cos(ang),
            cy + ray_in * math.sin(ang),
            cx + ray_out * math.cos(ang),
            cy + ray_out * math.sin(ang),
            max(1.2, 0.012 * scale),
            gold,
        )
    _draw_disc(buf, size, cx, cy, core_r, gold)


def _draw_pm_moon(buf: bytearray, size: int, cx: float, cy: float, scale: float) -> None:
    moon_r = 0.095 * scale
    cut_dx = 0.048 * scale
    cut_dy = -0.025 * scale
    cut_r = 0.082 * scale
    min_x = max(0, int(math.floor(cx - moon_r - 1.5)))
    max_x = min(size - 1, int(math.ceil(cx + moon_r + 1.5)))
    min_y = max(0, int(math.floor(cy - moon_r - 1.5)))
    max_y = min(size - 1, int(math.ceil(cy + moon_r + 1.5)))
    for y in range(min_y, max_y + 1):
        py = y + 0.5
        row_off = y * size * 4
        for x in range(min_x, max_x + 1):
            px = x + 0.5
            cov_main = min(1.0, max(0.0, moon_r + 0.5 - math.hypot(px - cx, py - cy)))
            if cov_main <= 0.0:
                continue
            cov_cut = min(
                1.0, max(0.0, cut_r + 0.5 - math.hypot(px - (cx + cut_dx), py - (cy + cut_dy)))
            )
            cov = max(0.0, cov_main - cov_cut)
            if cov > 0.0:
                _blend_px(buf, row_off + x * 4, 253, 230, 138, cov)
    # Small companion stars
    _draw_disc(buf, size, cx + 0.095 * scale, cy - 0.065 * scale, max(1.3, 0.014 * scale), (147, 197, 253, 0.95))
    _draw_disc(buf, size, cx + 0.130 * scale, cy + 0.015 * scale, max(1.0, 0.010 * scale), (147, 197, 253, 0.85))


def _encode_png(width: int, height: int, rgba: bytes) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    stride = width * 4
    raw = bytearray((stride + 1) * height)
    for y in range(height):
        src_off = y * stride
        dst_off = y * (stride + 1)
        raw[dst_off] = 0
        raw[dst_off + 1 : dst_off + 1 + stride] = rgba[src_off : src_off + stride]

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(raw), level=6)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", idat)
        + chunk(b"IEND", b"")
    )


def render_clock_png(
    now_dt: datetime,
    windows: Optional[List[Dict[str, str]]],
    enforced: bool = True,
    in_window: bool = True,
    size: int = 240,
) -> bytes:
    """Render an anti-aliased RGBA 12h analog clock PNG with allowed-hour shading and AM/PM icon."""
    buf = bytearray(size * size * 4)
    cx = size * 0.5
    cy = size * 0.5
    outer_r = size * 0.46
    face_r = size * 0.435
    sector_r = size * 0.405

    is_pm = now_dt.hour >= 12
    sectors = half_day_sectors(windows, is_pm=is_pm, enforced=enforced)

    if in_window or not enforced:
        sector_fill = (34, 197, 94, 0.28)
        sector_rim = (74, 222, 128, 0.92)
    else:
        sector_fill = (14, 165, 233, 0.26)
        sector_rim = (56, 189, 248, 0.92)

    # Dial background, border ring, and allowed-hours wedge/arc in one pass
    sector_rads = [((s / 720.0) * 2.0 * math.pi, (e / 720.0) * 2.0 * math.pi) for s, e in sectors]
    rim_inner = sector_r - size * 0.025

    for y in range(size):
        dy = (y + 0.5) - cy
        row_off = y * size * 4
        for x in range(size):
            dx = (x + 0.5) - cx
            dist = math.hypot(dx, dy)
            cov_outer = min(1.0, max(0.0, outer_r + 0.5 - dist))
            if cov_outer <= 0.0:
                continue

            idx = row_off + x * 4
            # Outer ring
            _blend_px(buf, idx, 56, 84, 114, cov_outer)
            cov_face = min(1.0, max(0.0, face_r + 0.5 - dist))
            if cov_face > 0.0:
                _blend_px(buf, idx, 16, 26, 40, cov_face)

            cov_sec = min(1.0, max(0.0, sector_r + 0.5 - dist))
            if cov_sec > 0.0 and sector_rads:
                # Angle clockwise from 12 o'clock (0..2pi)
                ang = math.atan2(dx, -dy)
                if ang < 0.0:
                    ang += 2.0 * math.pi
                in_sec = any(s_rad <= ang <= e_rad for s_rad, e_rad in sector_rads)
                if in_sec:
                    _blend_px(
                        buf,
                        idx,
                        sector_fill[0],
                        sector_fill[1],
                        sector_fill[2],
                        sector_fill[3] * cov_sec,
                    )
                    cov_rim = min(1.0, max(0.0, dist - (rim_inner - 0.5))) * cov_sec
                    if cov_rim > 0.0:
                        _blend_px(
                            buf,
                            idx,
                            sector_rim[0],
                            sector_rim[1],
                            sector_rim[2],
                            sector_rim[3] * cov_rim,
                        )

    # 12 hour ticks
    for h in range(12):
        ang = h * (math.pi / 6.0)
        major = (h % 3) == 0
        r_in = face_r - (size * 0.068 if major else size * 0.042)
        r_out = face_r - size * 0.012
        hw = size * 0.010 if major else size * 0.0055
        tick_col = (241, 245, 249, 0.92) if major else (148, 163, 184, 0.68)
        _draw_segment(
            buf,
            size,
            cx + r_in * math.sin(ang),
            cy - r_in * math.cos(ang),
            cx + r_out * math.sin(ang),
            cy - r_out * math.cos(ang),
            hw,
            tick_col,
        )

    # AM Sun / PM Moon indicator inside lower center of dial
    if is_pm:
        _draw_pm_moon(buf, size, cx, cy + outer_r * 0.36, outer_r)
    else:
        _draw_am_sun(buf, size, cx, cy + outer_r * 0.36, outer_r)

    # Current time hands
    minute = now_dt.minute
    hour_12 = (now_dt.hour % 12) + minute / 60.0
    hour_ang = (hour_12 / 12.0) * 2.0 * math.pi
    min_ang = (minute / 60.0) * 2.0 * math.pi

    _draw_segment(
        buf,
        size,
        cx,
        cy,
        cx + face_r * 0.54 * math.sin(hour_ang),
        cy - face_r * 0.54 * math.cos(hour_ang),
        max(2.0, size * 0.016),
        (248, 250, 252, 0.98),
    )
    _draw_segment(
        buf,
        size,
        cx,
        cy,
        cx + face_r * 0.80 * math.sin(min_ang),
        cy - face_r * 0.80 * math.cos(min_ang),
        max(1.4, size * 0.010),
        (56, 189, 248, 0.98),
    )
    _draw_disc(buf, size, cx, cy, max(2.8, size * 0.024), (255, 255, 255, 1.0))

    return _encode_png(size, size, bytes(buf))


def write_clock_png(
    output_dir: str,
    now_dt: datetime,
    windows: Optional[List[Dict[str, str]]],
    enforced: bool = True,
    in_window: bool = True,
    size: int = 240,
) -> str:
    """Write a cache-busted clock PNG into output_dir and prune older clock PNGs."""
    os.makedirs(output_dir, exist_ok=True)
    sig_payload = f"{now_dt.strftime('%Y%m%d%H%M')}|{enforced}|{in_window}|{windows!r}|{size}"
    digest = hashlib.sha1(sig_payload.encode("utf-8")).hexdigest()[:10]
    filename = f"kidsflix_clock_{now_dt.strftime('%H%M')}_{digest}.png"
    target_path = os.path.join(output_dir, filename)

    if not os.path.isfile(target_path):
        png_bytes = render_clock_png(
            now_dt=now_dt,
            windows=windows,
            enforced=enforced,
            in_window=in_window,
            size=size,
        )
        tmp_path = f"{target_path}.tmp"
        with open(tmp_path, "wb") as fp:
            fp.write(png_bytes)
        os.replace(tmp_path, target_path)

    for existing in glob.glob(os.path.join(output_dir, "kidsflix_clock_*.png")):
        if existing != target_path:
            try:
                os.remove(existing)
            except OSError:
                pass
    return target_path
