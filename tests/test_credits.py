from __future__ import annotations

from jellyplayer.credits import credits_start, is_credits_name

T = 10_000_000


def ch(name: str, seconds: float) -> dict[str, object]:
    return {"Name": name, "StartPositionTicks": int(seconds * T)}


def test_credit_names() -> None:
    for name in ("Credits", "Credits Start", "End Credits", "Ending", "ED", "Outro",
                 "Générique", "générique de fin", "Fin"):
        assert is_credits_name(name), name
    for name in ("Chapter 06", "Part B", "Preview", "Opening", "Epilogue", "Credited", None, ""):
        assert not is_credits_name(name), name


def test_outro_segment_first() -> None:
    segments = [{"Type": "Intro", "StartTicks": 10 * T},
                {"Type": "Outro", "StartTicks": 1300 * T, "EndTicks": 1400 * T}]
    assert credits_start(1420, chapters=[ch("Ending", 1324)], segments=segments) == 1300


def test_credits_chapter_near_the_end() -> None:
    # TSUKIMICHI: Ending then a preview
    chapters = [ch("Prologue", 0), ch("Opening", 46), ch("Part A", 136), ch("Part B", 687),
                ch("Ending", 1324), ch("Preview", 1414)]
    assert credits_start(1420, chapters=chapters) == 1324
    # Fool Night: credits at 89 %
    assert credits_start(1579, chapters=[ch("Part 1", 0), ch("Credits", 1415)]) == 1415


def test_credits_in_the_middle_are_ignored() -> None:
    # The Eminence in Shadow E01: credits at 71 %, then an epilogue
    chapters = [ch("Prologue", 0), ch("Part A", 152), ch("Part B", 500), ch("Credits", 1014),
                ch("Epilogue", 1074), ch("Opening", 1330)]
    assert credits_start(1430, chapters=chapters) is None


def test_no_marker() -> None:
    assert credits_start(3416, chapters=[ch("Chapter 01", 0), ch("Chapter 06", 3347)]) is None
    assert credits_start(None, chapters=[ch("Credits", 10)]) is None
    assert credits_start(1000, chapters=[ch("Credits", 998)]) is None  # last seconds
