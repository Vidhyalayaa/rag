from app.ingestion.extraction import normalize_text


def test_normalize_text_unifies_line_endings() -> None:
    text = "First line\r\nSecond line\rThird line\nFourth line"

    assert normalize_text(text) == "First line\nSecond line\nThird line\nFourth line"


def test_normalize_text_collapses_space_and_tab_runs() -> None:
    text = "Too   many\t\tspaces   here"

    assert normalize_text(text) == "Too many spaces here"


def test_normalize_text_trims_trailing_whitespace_per_line() -> None:
    text = "First line   \nSecond line\t \nThird line"

    assert normalize_text(text) == "First line\nSecond line\nThird line"


def test_normalize_text_preserves_paragraph_boundaries() -> None:
    text = "First paragraph\nstill first\n\nSecond paragraph"

    assert normalize_text(text) == "First paragraph\nstill first\n\nSecond paragraph"


def test_normalize_text_collapses_excess_blank_lines() -> None:
    text = "First paragraph\n\n\n\n\nSecond paragraph"

    assert normalize_text(text) == "First paragraph\n\nSecond paragraph"


def test_normalize_text_strips_leading_and_trailing_blank_lines() -> None:
    text = "\n\n\nOnly paragraph\n\n"

    assert normalize_text(text) == "Only paragraph"


def test_normalize_text_leaves_clean_text_unchanged() -> None:
    text = "Interview notes\nSecond line\n\nNew paragraph"

    assert normalize_text(text) == text


def test_normalize_text_reduces_blank_input_to_empty() -> None:
    assert normalize_text("") == ""
    assert normalize_text("  \t \n \n  ") == ""
