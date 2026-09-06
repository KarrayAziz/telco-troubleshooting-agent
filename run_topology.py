import sys

from dotenv import load_dotenv

load_dotenv()

from run_path import load_question
from topology_graph import topology_graph


def main():
    if len(sys.argv) != 2:
        raise SystemExit("Usage: uv run python run_topology.py <question_number>")
    question_number = int(sys.argv[1])
    result = topology_graph.invoke(
        {
            "question_number": question_number,
            "question": load_question(question_number),
        }
    )
    print(result["final_answer"])


if __name__ == "__main__":
    main()
