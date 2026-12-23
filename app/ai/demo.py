import os
from dotenv import load_dotenv
from app.ai.llm import create_client, summarize_complaint, LLMError

def main():
    load_dotenv()
    model = os.getenv("OPENAI_MODEL", "gpt-6-luna")

    try:
        with create_client() as client:
            print("MiniSARA Complaint Assistant")
            print("-"*40)

            while True:
                complaint = input("Enter your complaint (or exit): ").strip()
                if complaint.lower() == "exit":
                    break
                if not complaint:
                    print("Please provide a complaint.")
                    continue
                print("Thinking...", end='')

                try:
                    summary = summarize_complaint(complaint, client, model)
                    print("\b"*11)
                    print("\nAI Summary:\n", summary)
                except LLMError as e:
                    print("AI error:", e)
    except LLMError as e:
        print("Configuration error:", e)

if __name__ == "__main__":
    main()