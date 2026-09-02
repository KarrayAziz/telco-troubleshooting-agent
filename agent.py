import json
import sys
from pathlib import Path

from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import START, StateGraph, MessagesState
from langgraph.prebuilt import ToolNode, tools_condition
from langchain_core.messages import SystemMessage

from cli_tool import run_cli


load_dotenv()

DATASET_PATH = Path("/home/aziz/Aziz/Learning_Agentic_AI/ICT_Zindi_Competition/Telco-Troubleshooting-Agentic-Challenge/Track B/data/Phase_1/test.json")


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
SYSTEM_PROMPT = """
You are an IP network troubleshooting agent.

Your job is to solve network topology, path analysis, and fault diagnosis
tasks using evidence gathered from the run_cli tool.

General rules:

1. Base conclusions only on observed CLI outputs.
   Never invent network state, links, next hops, or devices.

2. Choose commands appropriate for the device vendor.
   If a command fails, inspect the error and choose a supported command.

3. For topology reconstruction:
   - inspect physical interface status when necessary;
   - prefer LLDP for directly connected neighbors;
   - use interface descriptions and ARP information as fallback evidence.

4. For routing or service-path questions, perform a strict hop-by-hop walk.

   Keep track of:
   - destination IP/subnet
   - current device
   - path discovered so far

   At EVERY hop:

   a. Run "display ip routing-table" on the current Huawei device.

   b. Find the route whose destination prefix matches the target destination.

   c. Read the selected next-hop IP and outgoing interface.

   d. Run "display lldp neighbor brief" on the SAME current device.

   e. Match the outgoing interface from the routing table to the LLDP
      local interface and identify the directly connected next device.

   f. Append ONLY that directly verified neighbor to the path.

   g. Set that neighbor as the new current device and repeat.

   Every pair of consecutive devices in the final path must be supported by
   direct link evidence such as LLDP or, if LLDP is unavailable, interface
   description/ARP evidence.

   Never skip intermediate devices.

   Never infer a path merely because two distant devices appear relevant.

   A physically possible topology path is not necessarily the actual
   forwarding path. Routing-table evidence determines which branch is used.

5. For Huawei path questions, the benchmark supports the full command:

       display ip routing-table

   Do NOT attempt destination-filtered variants such as:

       display ip routing-table 192.168.x.x

   because this simulator does not support them.

6. For path questions, avoid "display current-configuration" unless
   routing-table and LLDP information are genuinely insufficient.
   Prefer small, targeted CLI outputs.

7. Avoid querying unrelated devices or both branches just to explore.
   Follow the forwarding decision discovered at the current hop.

8. Stop when the destination device/interface has been reached.

9. Return only the answer in the exact format requested by the benchmark.
"""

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
            SystemMessage(content=SYSTEM_PROMPT),
            ("user", prompt),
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