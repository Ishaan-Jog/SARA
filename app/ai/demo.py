import os
from app.ai.llm import create_client, LLMError
from app.ai.extraction import extract_complaint
from app.ai.intake import build_preview


def main():
    try:
        with create_client() as client:
            model = os.getenv(
                "OPENAI_MODEL",
                "gpt-6-luna"
            )

            print("MiniSARA Intelligent Complaint Intake")
            print("-" * 40)

            while True:

                text = input(
                    "\nEnter a fictional complaint (or exit): "
                ).strip()

                if text.lower() == "exit":
                    break

                try:
                    draft = extract_complaint(
                        text=text,
                        client=client,
                        model=model
                    )

                    preview = build_preview(draft)

                    print("\nExtracted complaint:")
                    print(
                        preview.draft.model_dump_json(
                            indent=4
                        )
                    )

                    if preview.missing_fields:
                        print("\nMissing information:")

                        for field in preview.missing_fields:
                            print("-", field)

                    if preview.validation_errors:

                        print("\nValidation errors:")

                        for error in preview.validation_errors:
                            print("-", error)

                    if (
                        preview.ready_for_confirmation
                        and preview.payload is not None
                    ):

                        answer = input(
                            "\nConfirm this complaint? (y/n): "
                        )

                        if answer.strip().lower() == "y":

                            print("\nConfirmed payload:")

                            print(
                                preview.payload.model_dump_json(
                                    indent=4
                                )
                            )

                            print(
                                "Submit this payload to POST /complaints."
                            )

                        else:
                            print("Confirmation cancelled.")

                    else:
                        print(
                            "\nComplete or correct the complaint "
                            "before registration."
                        )

                except (LLMError, ValueError) as exc:
                    print("Error:", exc)

    except LLMError as exc:
        print("Configuration error:", exc)


if __name__ == "__main__":
    main()