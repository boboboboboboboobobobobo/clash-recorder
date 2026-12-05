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
