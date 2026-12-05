from dataclasses import FrozenInstanceError

import pytest

from app.ingestion.chunking import ChunkResult


def test_valid_result_preserves_source_metadata() -> None:
    result = ChunkResult(index=2, text="second chunk", start_char=10, end_char=22)

    assert result.index == 2
    assert result.text == "second chunk"
    assert result.start_char == 10
    assert result.end_char == 22


def test_result_ordering_is_stable_by_index() -> None:
    results = [
        ChunkResult(
            index=index,
            text=f"chunk {index}",
            start_char=index * 10,
            end_char=index * 10 + 9,
        )
        for index in range(3)
    ]

    assert [result.index for result in results] == [0, 1, 2]
    assert results == sorted(results, key=lambda result: result.index)


def test_result_is_immutable() -> None:
    result = ChunkResult(index=0, text="chunk", start_char=0, end_char=5)

    with pytest.raises(FrozenInstanceError):
        result.index = 1  # type: ignore[misc]


@pytest.mark.parametrize(
    "index, text, start_char, end_char",
    [
        (-1, "chunk", 0, 5),
        (0, "", 0, 5),
        (0, "   \n\t ", 0, 5),
        (0, "chunk", -1, 5),
        (0, "chunk", 5, 5),
        (0, "chunk", 5, 4),
    ],
)
def test_invalid_result_metadata_is_rejected(
    index: int, text: str, start_char: int, end_char: int
) -> None:
    with pytest.raises(ValueError):
        ChunkResult(index=index, text=text, start_char=start_char, end_char=end_char)
