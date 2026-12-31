import argparse
from app.ai.guard import public_terms

from app.database import SessionLocal
from app.ai.llm import create_client
from app.ai.embeddings import EmbeddingConfig, embed_text

from app.ai.vector_store import (
    index_complaint,
    search_my_complaints,
    validate_config
)


def main():

    parser = argparse.ArgumentParser(
        description="SARA vector search demo"
    )

    subparsers = parser.add_subparsers(
        dest="command",
        required=True
    )

    index_parser = subparsers.add_parser("index")

    index_parser.add_argument(
        "complaint_id",
        type=int
    )

    search_parser = subparsers.add_parser("search")

    search_parser.add_argument(
        "citizen_id",
        type=int
    )

    search_parser.add_argument("query")

    search_parser.add_argument(
        "--top-k",
        type=int,
        default=5
    )

    search_parser.add_argument(
        "--min-similarity",
        type=float,
        default=0.0
    )

    args = parser.parse_args()

    client = create_client()

    config = EmbeddingConfig.from_env()

    validate_config(config)

    if args.command == "index":

        updated = index_complaint(
            complaint_id=args.complaint_id,
            client=client,
            config=config
        )

        if updated:
            print(
                f"Complaint {args.complaint_id} indexed."
            )
        else:
            print(
                "Embedding already exists and is up to date."
            )

    elif args.command == "search":

        query_embedding = embed_text(
            text=public_terms(args.query),
            client=client,
            config=config
        )

        with SessionLocal() as db:

            results = search_my_complaints(
                db=db,
                citizen_id=args.citizen_id,
                query_embedding=query_embedding,
                top_k=args.top_k,
                min_similarity=args.min_similarity
            )

        if not results:
            print("No matching complaints found.")
            return

        for result in results:

            print(f"Complaint ID: {result.complaint_id}")
            print(f"Title: {result.title}")
            print(f"Similarity: {result.similarity:.4f}")
            print(f"Distance: {result.distance:.4f}")
            print("-" * 40)


if __name__ == "__main__":
    main()