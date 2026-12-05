from app.db.models.document import ChunkingStrategy
from app.ingestion.chunking import (
    ChunkingOptions,
    chunk_recursive_structure,
    chunk_text,
)

PARAGRAPHS = "A" * 60 + "\n\n" + "B" * 60


def test_paragraph_boundary_is_preferred() -> None:
    results = chunk_recursive_structure(
        PARAGRAPHS, ChunkingOptions(chunk_size=100, chunk_overlap=20)
    )

    assert results[0].text == "A" * 60 + "\n\n"
    assert results[0].end_char == 62
    assert all(len(result.text) <= 100 for result in results)


def test_sentence_boundary_is_preferred() -> None:
    text = "First sentence is here. " + "Second sentence is here. " + "Third sentence is here."

    results = chunk_recursive_structure(text, ChunkingOptions(chunk_size=60, chunk_overlap=0))

    assert results[0].text.endswith(". ")
    assert all(len(result.text) <= 60 for result in results)


def test_long_unbroken_text_falls_back_to_bounded_splits() -> None:
    text = "x" * 250

    results = chunk_recursive_structure(text, ChunkingOptions(chunk_size=100, chunk_overlap=0))

    assert [(result.start_char, result.end_char) for result in results] == [
        (0, 100),
        (100, 200),
        (200, 250),
    ]


def test_overlap_is_preserved_when_it_fits() -> None:
    results = chunk_recursive_structure(
        PARAGRAPHS, ChunkingOptions(chunk_size=100, chunk_overlap=20)
    )

    assert len(results) == 2
    assert results[1].start_char == results[0].end_char - 20


def test_overlap_is_reduced_when_chunk_would_exceed_size() -> None:
    text = "A" * 100 + "\n\n" + "B" * 100

    results = chunk_recursive_structure(text, ChunkingOptions(chunk_size=100, chunk_overlap=50))

    assert all(len(result.text) <= 100 for result in results)
    assert results[1].start_char >= results[0].end_char - 50


def test_short_text_yields_single_chunk() -> None:
    results = chunk_recursive_structure("hello", ChunkingOptions(chunk_size=100, chunk_overlap=20))

    assert len(results) == 1
    assert results[0].text == "hello"
    assert (results[0].start_char, results[0].end_char) == (0, 5)


def test_results_are_deterministic_traceable_and_ordered() -> None:
    text = PARAGRAPHS * 5
    options = ChunkingOptions(chunk_size=120, chunk_overlap=30)

    results = chunk_recursive_structure(text, options)

    assert results == chunk_recursive_structure(text, options)
    assert [result.index for result in results] == list(range(len(results)))
    assert all(result.text == text[result.start_char : result.end_char] for result in results)


def test_dispatch_uses_selected_strategy() -> None:
    options = ChunkingOptions(
        strategy=ChunkingStrategy.RECURSIVE_STRUCTURE, chunk_size=100, chunk_overlap=20
    )

    assert chunk_text(PARAGRAPHS, options) == chunk_recursive_structure(PARAGRAPHS, options)
