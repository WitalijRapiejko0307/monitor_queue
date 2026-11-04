from __future__ import annotations

import pytest

from app.domain.plate import plate_position_reached
from app.scraper.plate_lookup import PlateLookup, parse_plate_lookup

NOT_FOUND_HTML = """
<div class="demo-note on">
  Машина <b class="regnum">ZZZZZZ999999</b> не найдена в очередях включённых
  переходов.
</div>
"""

FOUND_HTML = """
<div class="statbar v2">
  <div class="s-pos">
    <div class="lab">Позиция</div>
    <div class="val" id="posVal">№42</div>
    <div class="sub" id="posSub">была 120 · прошло 78</div>
  </div>
</div>
<canvas id="chTrack"></canvas>
"""

CALLED_HTML = """
<div class="statbar v2">
  <div class="s-called">
    <div class="lab">Вызов</div>
    <div class="cor"><span class="v" id="corCur2">вызвана</span></div>
  </div>
</div>
<canvas id="chTrack"></canvas>
"""


def test_parse_not_found_phrase():
    result = parse_plate_lookup(NOT_FOUND_HTML)
    assert result == PlateLookup(status="not_found")


def test_parse_found_with_position():
    result = parse_plate_lookup(FOUND_HTML)
    assert result.status == "found"
    assert result.position == 42
    assert result.called is False


def test_parse_called_without_position():
    result = parse_plate_lookup(CALLED_HTML)
    assert result.status == "found"
    assert result.position is None
    assert result.called is True


def test_parse_garbage_is_error():
    result = parse_plate_lookup("<html><body>hello</body></html>")
    assert result == PlateLookup(status="error")


@pytest.mark.parametrize(
    ("position", "threshold", "expected"),
    [
        (31, 30, False),
        (30, 30, True),
        (29, 30, True),
    ],
)
def test_plate_position_reached_by_threshold(position: int, threshold: int, expected: bool):
    assert plate_position_reached(position, called=False, threshold=threshold) is expected


def test_plate_position_reached_when_called_without_position():
    assert plate_position_reached(None, called=True, threshold=30) is True
