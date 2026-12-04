import pytest
from starlette import status

from app.db.models.document import ChunkingStrategy
from app.ingestion.chunking import (
    DEFAULT_CHUNK_OVERLAP,
    DEFAULT_CHUNK_SIZE,
    ChunkingOptions,
)
from app.ingestion.errors import UploadValidationError


def test_strategy_names_are_stable() -> None:
    assert {strategy.value for strategy in ChunkingStrategy} == {
        "fixed_window",
        "recursive_structure",
    }
    assert ChunkingStrategy("fixed_window") is ChunkingStrategy.FIXED_WINDOW
    assert ChunkingStrategy("recursive_structure") is ChunkingStrategy.RECURSIVE_STRUCTURE


def test_default_options_are_valid() -> None:
    options = ChunkingOptions()

    assert options.strategy is ChunkingStrategy.FIXED_WINDOW
    assert options.chunk_size == DEFAULT_CHUNK_SIZE
    assert options.chunk_overlap == DEFAULT_CHUNK_OVERLAP
    assert options.chunk_size == 1000
    assert options.chunk_overlap == 200


@pytest.mark.parametrize("strategy", list(ChunkingStrategy))
def test_custom_options_accepted_for_each_strategy(strategy: ChunkingStrategy) -> None:
    options = ChunkingOptions(strategy=strategy, chunk_size=500, chunk_overlap=50)

    assert options.strategy is strategy
    assert options.chunk_size == 500
    assert options.chunk_overlap == 50


def test_zero_and_maximum_overlap_are_accepted() -> None:
    assert ChunkingOptions(chunk_size=100, chunk_overlap=0).chunk_overlap == 0
    assert ChunkingOptions(chunk_size=100, chunk_overlap=99).chunk_overlap == 99


@pytest.mark.parametrize(
    "chunk_size, chunk_overlap",
    [
        (0, 0),
        (-1, 0),
        (100, -1),
        (100, 100),
        (100, 101),
    ],
)
def test_invalid_options_are_rejected(chunk_size: int, chunk_overlap: int) -> None:
    with pytest.raises(UploadValidationError) as error:
        ChunkingOptions(chunk_size=chunk_size, chunk_overlap=chunk_overlap)

    assert error.value.code == "invalid_chunk_options"
    assert error.value.status_code == status.HTTP_400_BAD_REQUEST
