from app.ingestion.chunking import ChunkingOptions, chunk_fixed_window

TEXT = "".join(str(i % 10) for i in range(250))


def test_short_text_yields_single_full_span_chunk() -> None:
    results = chunk_fixed_window("hello world", ChunkingOptions(chunk_size=100, chunk_overlap=10))

    assert len(results) == 1
    assert results[0].index == 0
    assert results[0].text == "hello world"
    assert (results[0].start_char, results[0].end_char) == (0, 11)


def test_exact_boundary_text_yields_single_chunk() -> None:
    text = TEXT[:100]

    results = chunk_fixed_window(text, ChunkingOptions(chunk_size=100, chunk_overlap=20))

    assert len(results) == 1
    assert results[0].text == text
    assert (results[0].start_char, results[0].end_char) == (0, 100)


def test_windows_respect_size_and_overlap_stride() -> None:
    results = chunk_fixed_window(TEXT, ChunkingOptions(chunk_size=100, chunk_overlap=20))

    assert [(result.start_char, result.end_char) for result in results] == [
        (0, 100),
        (80, 180),
        (160, 250),
    ]
    assert all(len(result.text) <= 100 for result in results)
    assert all(result.text == TEXT[result.start_char : result.end_char] for result in results)


def test_zero_overlap_produces_contiguous_windows() -> None:
    results = chunk_fixed_window(TEXT, ChunkingOptions(chunk_size=100, chunk_overlap=0))

    assert [(result.start_char, result.end_char) for result in results] == [
        (0, 100),
        (100, 200),
        (200, 250),
    ]


def test_indexes_are_stable_and_ordered() -> None:
    results = chunk_fixed_window(TEXT, ChunkingOptions(chunk_size=60, chunk_overlap=10))

    assert [result.index for result in results] == list(range(len(results)))
    assert results == chunk_fixed_window(TEXT, ChunkingOptions(chunk_size=60, chunk_overlap=10))


def test_whitespace_only_tail_is_not_emitted() -> None:
    text = "a" * 90 + " " * 30

    results = chunk_fixed_window(text, ChunkingOptions(chunk_size=100, chunk_overlap=0))

    assert [(result.start_char, result.end_char) for result in results] == [(0, 100)]
    assert all(result.text.strip() for result in results)
