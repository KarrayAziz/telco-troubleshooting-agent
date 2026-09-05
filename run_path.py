import json
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from path_graph import path_graph


DATASET_PATH = Path(
    "../Track B/data/Phase_1/test.json"
)


def load_question(question_number: int) -> str:
    with open(DATASET_PATH, "r", encoding="utf-8") as f:
        dataset = json.load(f)

    for item in dataset:
        task = item["task"]

        if task["id"] == question_number:
            return task["question"]

    raise ValueError(
        f"Question {question_number} not found"
    )


def main():
    if len(sys.argv) != 2:
        print("Usage: uv run python run_path.py <question_number>")
        sys.exit(1)

    question_number = int(sys.argv[1])
    question = load_question(question_number)

    print("\n--- QUESTION ---\n")
    print(question)

    result = path_graph.invoke(
        {
            "question_number": question_number,
            "question": question,
        }
    )

    print("\n--- FINAL STATE ---\n")
    print(result)

    print("\n--- FINAL ANSWER ---\n")
    print(result["final_answer"])


if __name__ == "__main__":
    main()