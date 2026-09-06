import sys

from dotenv import load_dotenv

load_dotenv()

from run_path import load_question
from unified_agent import run_fault_validated


def main():
    if len(sys.argv) != 2:
        raise SystemExit("Usage: uv run python run_fault.py <question_number>")
    question_number = int(sys.argv[1])
    result = run_fault_validated(
        question_number,
        load_question(question_number),
    )
    print(result["final_answer"])


if __name__ == "__main__":
    main()
