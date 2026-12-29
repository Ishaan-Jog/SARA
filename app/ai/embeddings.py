import os
from app.ai.guard import scan
from dataclasses import dataclass
from collections.abc import Sequence
import numpy as np
from numpy.typing import NDArray
from openai import OpenAI, APIError
from app.ai.llm import LLMError

@dataclass(frozen=True)
class EmbeddingConfig:
    model: str = "text-embedding-3-small"
    dimensions: int = 1536

    @classmethod
    def from_env(cls):
        return cls(
            model=os.getenv(
                "OPENAI_EMBEDDING_MODEL",
                "text-embedding-3-small"
            ),

            dimensions=int(
                os.getenv(
                    "OPENAI_EMBEDDING_DIMENSIONS",
                    "1536"
                )
            )
        )


def embed_texts(
    texts: Sequence[str],
    client: OpenAI,
    config: EmbeddingConfig = EmbeddingConfig()
) -> NDArray[np.float64]:
    if isinstance(texts, str):
        raise ValueError(
            "Pass a sequence of texts, not a single string."
        )

    if not texts:
        raise ValueError(
            "At least one text is required."
        )

    if config.dimensions < 1:
        raise ValueError(
            "Embedding dimensions must be positive."
        )

    cleaned_texts = []

    for text in texts:
        cleaned = text.strip()

        if not cleaned:
            raise ValueError(
                "Embedding input cannot be empty."
            )

        if len(cleaned) > 3000:
            raise ValueError(
                "Embedding input exceeds 3000 characters."
            )

        if scan(cleaned).suspicious:
            raise ValueError("Embedding requires privacy review")
        cleaned_texts.append(cleaned)

    vectors = []
    batch_size = 32

    for start in range(
        0,
        len(cleaned_texts),
        batch_size
    ):
        batch = cleaned_texts[
            start:start + batch_size
        ]

        try:
            response = client.embeddings.create(
                model=config.model,
                input=batch,
                dimensions=config.dimensions,
                encoding_format="float"
            )

        except APIError as exc:
            raise LLMError(
                "Could not generate embeddings."
            ) from exc

        ordered = sorted(
            response.data,
            key=lambda item: item.index
        )

        indices = [
            item.index for item in ordered
        ]

        if indices != list(range(len(batch))):
            raise LLMError(
                "Embedding response indices do not match inputs."
            )

        for item in ordered:
            vector = np.asarray(
                item.embedding,
                dtype=np.float64
            )

            if vector.shape != (config.dimensions,):
                raise LLMError(
                    "Unexpected embedding dimensions."
                )

            if not np.all(np.isfinite(vector)):
                raise LLMError(
                    "Embedding contains invalid values."
                )

            magnitude = np.linalg.norm(vector)

            if magnitude == 0 or not np.isfinite(magnitude):
                raise LLMError(
                    "Embedding has invalid magnitude."
                )

            vectors.append(vector)

    return np.vstack(vectors)


def embed_text(
    text: str,
    client: OpenAI,
    config: EmbeddingConfig = EmbeddingConfig()
) -> NDArray[np.float64]:
    return embed_texts(
        texts=[text],
        client=client,
        config=config
    )[0]