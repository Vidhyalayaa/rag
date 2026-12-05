import pytest

from app.db.models.document import ChunkingStrategy
from app.ingestion.chunking import ChunkingOptions, ChunkResult, chunk_text

MIXED_TEXT = ("First paragraph sentence one. Second sentence here.\n\n" * 4) + ("word " * 80)
UNBROKEN_TEXT = "z" * 500
SOURCES = ["short text", "x" * 100, MIXED_TEXT, UNBROKEN_TEXT]
OPTION_PAIRS = [(50, 0), (50, 10), (100, 25), (100, 99)]


def _assert_valid_results(
    source: str, results: list[ChunkResult], options: ChunkingOptions
) -> None:
    assert [result.index for result in results] == list(range(len(results)))
    for result in results:
        assert result.text == source[result.start_char : result.end_char]
        assert 0 < len(result.text) <= options.chunk_size
        assert result.start_char >= 0
        assert result.end_char <= len(source)
    starts = [result.start_char for result in results]
    assert starts == sorted(starts)


@pytest.mark.parametrize("strategy", list(ChunkingStrategy))
@pytest.mark.parametrize("source", SOURCES)
@pytest.mark.parametrize("chunk_size, chunk_overlap", OPTION_PAIRS)
def test_results_are_bounded_traceable_ordered_and_deterministic(
    strategy: ChunkingStrategy, source: str, chunk_size: int, chunk_overlap: int
) -> None:
    options = ChunkingOptions(
        strategy=strategy, chunk_size=chunk_size, chunk_overlap=chunk_overlap
    )

    results = chunk_text(source, options)

    _assert_valid_results(source, results, options)
    assert results == chunk_text(source, options)


@pytest.mark.parametrize("strategy", list(ChunkingStrategy))
def test_consecutive_chunks_do_not_gap_and_overlap_is_bounded(
    strategy: ChunkingStrategy,
) -> None:
    options = ChunkingOptions(strategy=strategy, chunk_size=100, chunk_overlap=25)

    results = chunk_text(MIXED_TEXT, options)

    for previous, current in zip(results, results[1:], strict=False):
        assert current.start_char <= previous.end_char
        assert previous.end_char - current.start_char <= options.chunk_overlap


def test_fixed_window_overlap_is_exact() -> None:
    options = ChunkingOptions(
        strategy=ChunkingStrategy.FIXED_WINDOW, chunk_size=100, chunk_overlap=25
    )

    results = chunk_text(UNBROKEN_TEXT, options)

    for previous, current in zip(results, results[1:], strict=False):
        assert previous.end_char - current.start_char == options.chunk_overlap


def test_recursive_strategy_splits_paragraphs_without_exceeding_bound() -> None:
    options = ChunkingOptions(
        strategy=ChunkingStrategy.RECURSIVE_STRUCTURE, chunk_size=40, chunk_overlap=5
    )

    results = chunk_text(MIXED_TEXT, options)

    _assert_valid_results(MIXED_TEXT, results, options)
    assert any(result.text.endswith("\n\n") for result in results)
