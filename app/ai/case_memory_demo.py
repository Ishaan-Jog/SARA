import argparse
import os

from app.ai.llm import create_client

from app.ai.embeddings import EmbeddingConfig

from app.ai.case_memory import (
    CaseMemoryRequest,
    run_case_memory
)


def main():

    parser = argparse.ArgumentParser(
        description="SARA Case Memory Agent"
    )

    parser.add_argument(
        "category_id",
        type=str
    )

    parser.add_argument(
        "complaint",
        type=str
    )

    parser.add_argument(
        "--language",
        choices=[
            "english",
            "marathi",
            "hindi",
            "mixed",
            "unknown"
        ],
        default="english"
    )

    parser.add_argument(
        "--top-k",
        type=int,
        default=5
    )

    parser.add_argument(
        "--min-similarity",
        type=float,
        default=0.45
    )

    args = parser.parse_args()

    client = create_client()

    model = os.getenv(
        "OPENAI_MODEL"
    )

    if not model:

        raise RuntimeError(
            "OPENAI_MODEL is missing from .env"
        )

    config = EmbeddingConfig.from_env()

    request = CaseMemoryRequest(
        text=args.complaint,
        category_id=args.category_id,
        language=args.language
    )

    result = run_case_memory(
        request=request,
        client=client,
        model=model,
        config=config,
        top_k=args.top_k,
        min_similarity=args.min_similarity
    )

    print(
        result.model_dump_json(
            indent=2
        )
    )


if __name__ == "__main__":
    main()