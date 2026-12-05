import pytest

from app.db.models.document import ChunkingStrategy
from app.ingestion.chunking import ChunkingOptions, chunk_text

EMPTY_INPUTS = ["", " ", "\n\n", "   \n\t  \n "]


@pytest.mark.parametrize("strategy", list(ChunkingStrategy))
@pytest.mark.parametrize("text", EMPTY_INPUTS)
def test_empty_and_whitespace_only_input_yields_no_chunks(
    strategy: ChunkingStrategy, text: str
) -> None:
    options = ChunkingOptions(strategy=strategy, chunk_size=100, chunk_overlap=10)

    assert chunk_text(text, options) == []
