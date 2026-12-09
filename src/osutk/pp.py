"""Approximate performance points (pp) for osu!standard.

FORMULA (clearly approximate): a simplified version of the 2014-era "ppv2" formula.
- Star rating is split evenly into aim and speed skill (skill = stars / 2).
- Each skill value = (5 * max(1, skill / 0.0675) - 4)^3 / 100000.
- Scaled by a length bonus (object count), 0.97^misses, (combo/max_combo)^0.8,
  an AR factor (aim), and accuracy/OD factors.
- Accuracy value = 1.52163^OD * acc^24 * 2.83 * min(1.15, (circles/1000)^0.3).
- Total = (aim^1.1 + speed^1.1 + acc^1.1)^(1/1.1) * 1.12 (NoFail x0.90, SpunOut x0.95).

This is NOT the official current pp algorithm (which needs full difficulty calculation
from the hit objects). Expect roughly +/-15-30% error versus real pp. Mods that change
difficulty (DT/HR/EZ/HT) are only reflected if you pass the modded star rating/AR/OD.
Other modes (taiko, catch, mania) return None.
"""
from __future__ import annotations

import math

FORMULA_LABEL = ("Fallback only. Approximate osu!standard pp (simplified 2014-era ppv2 formula from star rating, "
                 "OD, AR, accuracy, misses, combo). Not official pp; expect +/-15-30% error.")


def _skill_value(skill_stars: float) -> float:
    return (5.0 * max(1.0, skill_stars / 0.0675) - 4.0) ** 3 / 100000.0


def estimate_pp(stars: float | None, acc: float = 1.0, misses: int = 0, combo: int | None = None,
                max_combo: int | None = None, n_objects: int | None = None, n_circles: int | None = None,
                od: float = 8.0, ar: float = 9.0, mods: int = 0, mode: int = 0) -> dict | None:
    if mode != 0 or stars is None or stars <= 0:
        return None
    acc = min(1.0, max(0.0, acc))
    misses = max(0, int(misses))
    n = max(1, int(n_objects or 1000))
    circles = max(1, int(n_circles or n))
    skill = _skill_value(stars / 2.0)

    length_bonus = 0.95 + 0.4 * min(1.0, n / 2000.0) + (math.log10(n / 2000.0) * 0.5 if n > 2000 else 0.0)
    miss_penalty = 0.97 ** misses
    combo_scale = 1.0
    if combo is not None and max_combo:
        combo_scale = min(1.0, (max(0, combo) / max_combo) ** 0.8)
    if ar > 10.33:
        ar_factor = 1.0 + 0.3 * (ar - 10.33)
    elif ar < 8.0:
        ar_factor = 1.0 + 0.01 * (8.0 - ar)
    else:
        ar_factor = 1.0

    aim = skill * length_bonus * miss_penalty * combo_scale * ar_factor
    aim *= (0.5 + acc / 2.0) * (0.98 + od * od / 2500.0)
    speed = skill * length_bonus * miss_penalty * combo_scale
    speed *= (0.95 + od * od / 750.0) * acc ** ((14.5 - max(od, 8.0)) / 2.0)
    acc_value = 1.52163 ** od * acc ** 24 * 2.83 * min(1.15, (circles / 1000.0) ** 0.3)

    mult = 1.12
    if mods & 1:
        mult *= 0.90
    if mods & 4096:
        mult *= 0.95
    total = (aim ** 1.1 + speed ** 1.1 + acc_value ** 1.1) ** (1 / 1.1) * mult
    return {"pp": round(total, 1), "aim": round(aim, 1), "speed": round(speed, 1),
            "accuracy": round(acc_value, 1), "approximate": True, "formula": FORMULA_LABEL}


def pp_for_map(row, acc: float = 0.98, misses: int = 0, combo: int | None = None, mods: int = 0) -> dict | None:
    """row: mapping with stars, mode, od, ar, circles, sliders, spinners, max_combo."""
    g = (lambda k: row[k] if k in row.keys() else None) if hasattr(row, "keys") else row.get
    circles, sliders, spinners = g("circles") or 0, g("sliders") or 0, g("spinners") or 0
    n = circles + sliders + spinners or None
    return estimate_pp(g("stars"), acc, misses, combo, g("max_combo"), n, circles or None,
                       g("od") if g("od") is not None else 8.0, g("ar") if g("ar") is not None else 9.0,
                       mods, g("mode") or 0)


def stars_for_pp(target_pp: float, acc: float = 0.98, od: float = 8.5, ar: float = 9.3, n_objects: int = 1000) -> float:
    """Inverse of estimate_pp by bisection on stars, for a typical map."""
    lo, hi = 0.5, 15.0
    for _ in range(50):
        mid = (lo + hi) / 2
        if estimate_pp(mid, acc, 0, None, None, n_objects, int(n_objects * 0.6), od, ar)["pp"] < target_pp:
            lo = mid
        else:
            hi = mid
    return round((lo + hi) / 2, 2)
