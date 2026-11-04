"""Unit tests for app.domain.plate.normalize_plate."""

from __future__ import annotations

import pytest

from app.domain.plate import PLATE_INPUT_HINT, normalize_plate


def test_hyphens_and_spaces_removed():
    assert normalize_plate("0410-MP-3") == "0410MP3"
    assert normalize_plate("0410 mp 3") == "0410MP3"


def test_case_folding():
    assert normalize_plate("abc123xy") == "ABC123XY"
    assert normalize_plate("AbC12") == "ABC12"


def test_cyrillic_rejected():
    assert normalize_plate("0410МР3") is None
    assert normalize_plate("AB123В") is None


def test_empty_and_punctuation_only_rejected():
    assert normalize_plate("") is None
    assert normalize_plate("---") is None
    assert normalize_plate("   ") is None
    assert normalize_plate("...") is None


def test_truncation_to_twelve():
    assert normalize_plate("ABCDEFGHIJKLMNO") == "ABCDEFGHIJKL"
    assert len(normalize_plate("1" * 20)) == 12


def test_digits_only_kept():
    assert normalize_plate("1234567") == "1234567"
    assert normalize_plate("0-4-1-0") == "0410"


def test_cyrillic_yo_rejected():
    assert normalize_plate("ABЁ12") is None
    assert normalize_plate("ё123") is None


def test_latin_e_diaeresis_rejected():
    assert normalize_plate("abë12") is None
    assert normalize_plate("Ë123") is None


def test_plate_input_hint_is_non_empty_russian():
    assert "латинские буквы" in PLATE_INPUT_HINT
    assert "0410MP3" in PLATE_INPUT_HINT
