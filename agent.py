import json
import sys
from pathlib import Path

from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import START, StateGraph, MessagesState
from langgraph.prebuilt import ToolNode, tools_condition

from cli_tool import run_cli


load_dotenv()

DATASET_PATH = Path("data/Phase_1/test.json")


# -------------------------
# 1. Load benchmark question
# -------------------------

def load_question(question_number: int) -> str:
    with open(DATASET_PATH, "r", encoding="utf-8") as f:
        dataset = json.load(f)

    for item in dataset:
        task = item["task"]

        if task["id"] == question_number:
            return task["question"]

    raise ValueError(f"Question {question_number} not found.")


# -------------------------
# 2. LLM
# -------------------------

llm = ChatGoogleGenerativeAI(
    model="gemini-3.5-flash-lite",
)


# -------------------------
# 3. Tools
# -------------------------

tools = [run_cli]

llm_with_tools = llm.bind_tools(tools)


# -------------------------
# 4. Agent node
# -------------------------

def agent_node(state: MessagesState):
    response = llm_with_tools.invoke(state["messages"])

    return {
        "messages": [response]
    }


# -------------------------
# 5. Build graph
# -------------------------

tool_node = ToolNode(tools)

builder = StateGraph(MessagesState)

builder.add_node("agent", agent_node)
builder.add_node("tools", tool_node)

builder.add_edge(START, "agent")

builder.add_conditional_edges(
    "agent",
    tools_condition,
)

builder.add_edge(
    "tools",
    "agent",
)

graph = builder.compile()


# -------------------------
# 6. Extract text
# -------------------------

def extract_text(message) -> str:
    if isinstance(message.content, str):
        return message.content

    return "".join(
        block.get("text", "")
        for block in message.content
        if isinstance(block, dict) and block.get("type") == "text"
    )


# -------------------------
# 7. Run one benchmark question
# -------------------------

def run_question(question_number: int):
    question = load_question(question_number)

    prompt = f"""
You are solving benchmark Question {question_number}.

Use the run_cli tool to inspect the network when necessary.

The question_number argument passed to every run_cli call MUST be:
{question_number}

Solve the following benchmark task:

{question}

When you have enough information, return only the answer in the exact format
requested by the benchmark question.
"""

    result = graph.invoke(
        {
            "messages": [
                ("user", prompt)
            ]
        }
    )

    print("\n--- QUESTION ---\n")
    print(question)

    print("\n--- AGENT TRAJECTORY ---")

    for message in result["messages"]:
        print(f"\n{type(message).__name__}:")
        print(message)

    final_answer = extract_text(result["messages"][-1])

    print("\n--- FINAL ANSWER ---\n")
    print(final_answer)


# -------------------------
# 8. CLI entry point
# -------------------------

if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage:")
        print("  uv run python agent.py <question_number>")
        sys.exit(1)

    try:
        question_number = int(sys.argv[1])
    except ValueError:
        print("Question number must be an integer.")
        sys.exit(1)

    run_question(question_number)