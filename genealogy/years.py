"""Year-only conversion using 1 Rajab of the civil (tabular) Hijri calendar."""

from datetime import date


CIVIL_EPOCH = date(622, 7, 19)  # 1 Muharram 1 AH, proleptic Gregorian.
DAYS_BEFORE_RAJAB = 177  # Six months alternating between 30 and 29 days.


def _first_muharram(year: int) -> int:
    """Gregorian ordinal of the first day of a civil Hijri year."""
    if not isinstance(year, int) or not 1 <= year <= 9999:
        raise ValueError("أدخل سنة هجرية صحيحة.")
    # The 30-year civil cycle adds 11 leap days, all in the last month.
    leap_days = (11 * year + 3) // 30
    return CIVIL_EPOCH.toordinal() + 354 * (year - 1) + leap_days


def hijri_year_span(year: int) -> tuple[int, int]:
    """Inclusive Gregorian years on 1 Muharram and the last day of Dhu al-Hijjah."""
    first = date.fromordinal(_first_muharram(year))
    last = date.fromordinal(_first_muharram(year + 1) - 1)
    return first.year, last.year


def hijri_to_gregorian(year: int) -> int:
    """Return the four-digit Gregorian year containing 1 Rajab."""
    rajab = _first_muharram(year) + DAYS_BEFORE_RAJAB
    if rajab > date.max.toordinal():
        raise ValueError("السنة الميلادية المحوّلة تتجاوز 9999.")
    gregorian = date.fromordinal(rajab).year
    if gregorian < 1000:
        raise ValueError("السنة الميلادية المحوّلة أقل من 1000.")
    return gregorian


def migration_year(gregorian: str | int | None, hijri: str | int | None) -> int | None:
    """Prefer an explicit Gregorian year. Ambiguous source text requires review."""
    recorded = "" if gregorian is None else str(gregorian).strip()
    if recorded:
        if len(recorded) != 4 or not recorded.isdecimal() or int(recorded) < 1000:
            raise ValueError("السنة الميلادية غير صالحة أو غير مكتملة.")
        return int(recorded)

    source = "" if hijri is None else str(hijri).strip()
    if not source:
        return None
    if not source.isdecimal() or len(source) > 4:
        raise ValueError("السنة الهجرية غير صالحة أو غير مكتملة.")
    return hijri_to_gregorian(int(source))
