import argparse
import json
import time
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from cli_tool import get_cli_call_count, reset_cli_call_count
from llm_utils import get_llm_call_count, reset_llm_call_count
from run_path import load_question
from unified_agent import classify_task, run_unified


def parse_questions(specification: str) -> list[int]:
    values = []
    for part in specification.split(","):
        part = part.strip()
        if "-" in part:
            start, end = (int(value) for value in part.split("-", 1))
            values.extend(range(start, end + 1))
        elif part:
            values.append(int(part))
    return list(dict.fromkeys(values))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--questions", default="1-50")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    if args.output:
        args.output.write_text("", encoding="utf-8")

    results = []
    for question_number in parse_questions(args.questions):
        question = load_question(question_number)
        task_type = classify_task(question)
        reset_cli_call_count()
        reset_llm_call_count()
        started = time.monotonic()
        try:
            result = run_unified(question_number, question)
            answer = result["final_answer"]
            status = "ok"
            error = None
        except Exception as exc:
            answer = ""
            status = "error"
            error = f"{type(exc).__name__}: {exc}"
        record = {
            "question_number": question_number,
            "task_type": task_type,
            "status": status,
            "answer": answer,
            "error": error,
            "cli_calls": get_cli_call_count(),
            "llm_calls": get_llm_call_count(),
            "elapsed_seconds": round(time.monotonic() - started, 3),
        }
        results.append(record)
        if args.output:
            with args.output.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record) + "\n")
        print(
            f"Q{question_number} {task_type} {status.upper()} "
            f"cli={record['cli_calls']} llm={record['llm_calls']} "
            f"seconds={record['elapsed_seconds']} answer={answer!r}",
            flush=True,
        )

    successful = sum(record["status"] == "ok" for record in results)
    print(f"Executed without crash: {successful}/{len(results)}")
    for task_type in ("topology", "path", "fault"):
        family = [r for r in results if r["task_type"] == task_type]
        passed = sum(r["status"] == "ok" for r in family)
        print(f"{task_type}: {passed}/{len(family)} executed")


if __name__ == "__main__":
    main()
