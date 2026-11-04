"""Vehicle plate normalization for electronic-queue style lookup."""

from __future__ import annotations

PLATE_INPUT_HINT = (
    "Номер машины — как в заявке электронной очереди: латинские буквы и цифры. "
    "Пробелы и дефисы можно не ставить, бот их уберёт. Пример: 1234AB1 или 0410MP3."
)

_CYRILLIC_START = 0x0400
_CYRILLIC_END = 0x04FF


def _is_cyrillic(ch: str) -> bool:
    code = ord(ch)
    return _CYRILLIC_START <= code <= _CYRILLIC_END


def _is_latin_letter_or_digit(ch: str) -> bool:
    return ch.isascii() and (ch.isdigit() or ("A" <= ch <= "Z"))


def normalize_plate(raw: str) -> str | None:
    """Normalize user input to a plate token or reject invalid input."""
    filtered = "".join(c for c in raw if c.isalnum())
    result = filtered.upper()[:12]
    if not result:
        return None
    if any(_is_cyrillic(c) for c in result):
        return None
    if not all(_is_latin_letter_or_digit(c) for c in result):
        return None
    return result


def plate_position_reached(position: int | None, called: bool, threshold: int) -> bool:
    """True when the vehicle was called or its queue place is at or above the user's threshold."""
    if called:
        return True
    if position is None:
        return False
    return position <= threshold
