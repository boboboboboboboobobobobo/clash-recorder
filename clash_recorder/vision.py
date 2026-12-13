"""Pure image-analysis functions. No I/O, no Windows calls: testable on saved frames."""
from __future__ import annotations

import cv2
import numpy as np

Box = tuple[float, float, float, float]
BoxPx = tuple[int, int, int, int]


def scale_box(box: Box, ref_size: tuple[int, int], img_size: tuple[int, int]) -> BoxPx:
    """Scale a box given in reference-window pixels to the actual image size (w, h)."""
    rw, rh = ref_size
    w, h = img_size
    sx, sy = w / rw, h / rh
    x0 = max(0, min(w - 1, int(round(box[0] * sx))))
    y0 = max(0, min(h - 1, int(round(box[1] * sy))))
    x1 = max(x0 + 1, min(w, int(round(box[2] * sx))))
    y1 = max(y0 + 1, min(h, int(round(box[3] * sy))))
    return x0, y0, x1, y1


def crop(img: np.ndarray, box_px: BoxPx) -> np.ndarray:
    x0, y0, x1, y1 = box_px
    return img[y0:y1, x0:x1]


def color_mask(bgr: np.ndarray, hsv_lo: tuple[int, int, int], hsv_hi: tuple[int, int, int]) -> np.ndarray:
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    return cv2.inRange(hsv, np.array(hsv_lo, np.uint8), np.array(hsv_hi, np.uint8)) > 0


def magenta_fraction(bgr: np.ndarray, hsv_lo: tuple[int, int, int], hsv_hi: tuple[int, int, int]) -> float:
    if bgr.size == 0:
        return 0.0
    return float(color_mask(bgr, hsv_lo, hsv_hi).mean())


def read_elixir(
    bar_bgr: np.ndarray,
    hsv_lo: tuple[int, int, int],
    hsv_hi: tuple[int, int, int],
    gap_px: int,
    lead_gap_fraction: float,
    max_elixir: float,
) -> float | None:
    """Elixir from the fill length of the magenta bar.

    The crop must start at the bar's 0-elixir end and stop at its 10-elixir end.
    The number bubble covers the first lead_gap_fraction of the bar, so gaps
    there are ignored; past it the fill run ends at the first gap longer than
    gap_px. Returns None for an empty crop.
    """
    if bar_bgr.size == 0:
        return None
    cols = color_mask(bar_bgr, hsv_lo, hsv_hi).mean(axis=0) > 0.5
    width = int(cols.shape[0])
    end = 0
    gap = 0
    lead_limit = int(width * lead_gap_fraction)
    for i, on in enumerate(cols):
        if on:
            end = i + 1
            gap = 0
        else:
            gap += 1
            if i >= lead_limit and gap > gap_px:
                break
    return float(min(max(end / width * max_elixir, 0.0), max_elixir))


PARTIAL_HSV_LO = (98, 110, 120)      # the lighter blue that fills the NEXT segment while it charges (measured 183423_m4: H 108-111, S 167-173, V 141-144)
PARTIAL_HSV_HI = (124, 215, 200)     # the empty bar is H 107, S 230-249, V 88-110: darker and more saturated


def read_elixir_frac(
    bar_bgr: np.ndarray,
    whole: float | None,
    max_elixir: float,
    gap_px: int,
    hsv_lo: tuple[int, int, int] = PARTIAL_HSV_LO,
    hsv_hi: tuple[int, int, int] = PARTIAL_HSV_HI,
) -> float | None:
    """Elixir including the charging segment: `whole` (read_elixir: the magenta run, whole elixir only) plus the light-blue progress fill right
    after it. The game draws the fraction of the next elixir in that lighter colour, so read_elixir alone stays at 3.1 until the bar shows 4."""
    if whole is None or bar_bgr.size == 0:
        return whole
    width = int(bar_bgr.shape[1])
    cols = color_mask(bar_bgr, hsv_lo, hsv_hi).mean(axis=0) > 0.5
    start = int(round(whole / max_elixir * width))
    limit = min(width, start + int(width / max_elixir) + gap_px)
    end, gap = start, 0
    for i in range(max(0, start - gap_px), limit):
        if cols[i]:
            end, gap = i + 1, 0
        else:
            gap += 1
            if i >= start and gap > gap_px + 2:
                break
    return float(min(max(end / width * max_elixir, whole), min(max_elixir, whole + 0.99)))


def _fill_end(cols: np.ndarray, gap_px: int, lead_gap_fraction: float) -> int:
    """Column just past the magenta run (see read_elixir), 0 when there is none. A bar that reaches its right end is full whatever
    covers its middle (the 'Elixir bar is full!' banner splits the run: the old rule stopped at the banner and read 3.2 for a full bar)."""
    width = int(cols.shape[0])
    if width >= 8 and bool(cols[-max(2, width // 40):].all()):
        return width
    end = gap = 0
    lead_limit = int(width * lead_gap_fraction)
    for i, on in enumerate(cols):
        if on:
            end, gap = i + 1, 0
        else:
            gap += 1
            if i >= lead_limit and gap > gap_px:
                break
    return end


MAG_HSV_LO = (135, 90, 130)     # config elixir_bar.hsv_lo / hsv_hi: the magenta fill
MAG_HSV_HI = (170, 255, 255)


def read_elixir_exact(
    bar_bgr: np.ndarray,
    hsv_lo: tuple[int, int, int],
    hsv_hi: tuple[int, int, int],
    gap_px: int,
    lead_gap_fraction: float,
    max_elixir: float,
    partial_lo: tuple[int, int, int] = PARTIAL_HSV_LO,
    partial_hi: tuple[int, int, int] = PARTIAL_HSV_HI,
) -> tuple[float, float] | None:
    """(whole, total) elixir: `whole` the integer shown in the number bubble, `total` = whole + the charging fraction, or None for an empty crop.

    Why not read_elixir's fill length (2026-12-08, 160 saved frames, exec_log.jsonl): the magenta run ends exactly on a segment separator, but
    the crop is placed from reference coordinates, so the run ends 0.04 to 0.26 of an elixir past it (-0.3 on one frame; 3.12 read for 3, 4.12
    for 4, 7.26 for 7) whenever the layout is a few pixels off. Planned plays at 'elixir >= cost' then fired up to 0.26 elixir early: of the
    13040 logged plays, 3160 had a margin under 0.2 and 2.8 % of them did not register against 0.2 % for the rest. Here the whole count is the
    run snapped to the nearest separator, and the fraction is the width of the light-blue charging fill measured from the run's own end
    (the offset cancels), in units of one segment (crop width / max_elixir)."""
    if bar_bgr.size == 0:
        return None
    width = int(bar_bgr.shape[1])
    seg = width / float(max_elixir)
    cols = color_mask(bar_bgr, hsv_lo, hsv_hi).mean(axis=0) > 0.5
    end = _fill_end(cols, gap_px, lead_gap_fraction)
    whole = min(max(int(round(end / seg)), 0), int(max_elixir))
    if whole >= max_elixir:
        return float(whole), float(whole)
    x_n = float(end) if end > 0 and abs(end - whole * seg) <= 0.6 * seg else whole * seg     # where this segment's charge starts
    light = color_mask(bar_bgr, partial_lo, partial_hi).mean(axis=0) > 0.5
    lim = min(width, int(x_n + seg) + gap_px + 1)
    last, gap = -1, 0
    for i in range(max(0, int(x_n) - gap_px), lim):
        if light[i]:
            last, gap = i + 1, 0
        else:
            gap += 1
            if i >= x_n and gap > gap_px + 2:
                break
    frac = 0.0 if last < 0 else min(max((last - x_n) / seg, 0.0), 0.99)
    return float(whole), whole + frac


def inner(slot_bgr: np.ndarray, margin: float) -> np.ndarray:
    h, w = slot_bgr.shape[:2]
    mx, my = int(w * margin), int(h * margin)
    return slot_bgr[my : h - my, mx : w - mx]


def dhash(bgr: np.ndarray) -> int:
    """64-bit difference hash of a crop."""
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    small = cv2.resize(gray, (9, 8), interpolation=cv2.INTER_AREA)
    bits = (small[:, 1:] > small[:, :-1]).flatten()
    value = 0
    for b in bits:
        value = (value << 1) | int(b)
    return value


def hamming(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def hash_hex(value: int) -> str:
    return f"{value:016x}"


def slot_is_empty(slot_bgr: np.ndarray, max_gray_std: float) -> bool:
    """The empty-slot placeholder is a flat blue tile; a card face has much more contrast."""
    if slot_bgr.size == 0:
        return True
    gray = cv2.cvtColor(slot_bgr, cv2.COLOR_BGR2GRAY)
    return float(gray.std()) < max_gray_std
