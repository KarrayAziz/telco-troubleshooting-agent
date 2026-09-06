from langchain_core.messages import SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from fault_tool import inspect_fault_device, resolve_device_interface
from llm_utils import invoke_with_rate_limit_retry


SYSTEM_PROMPT = """
You are the fault-localization workflow of a telecom troubleshooting system.
Use resolve_device_interface first when the destination is a named interface,
then use inspect_fault_device to gather compact observed CLI evidence. Never guess
from the symptom alone and never invent devices, ports, destinations, or state.

Work hop by hop from the source toward the destination. Inspect explicitly
listed candidate fault devices first. Use selected routes and LLDP neighbors
to decide the next device. A missing route, blackhole, repeated forwarding
state, missing/wrong ARP, down/error interface, congestion counters, or
configuration/alarm signal must be tied to the device where it is observed.

Use only a fault reason explicitly allowed by the question. Distinguish route
faults (device;destination-IP;reason) from port faults
(device;interface;reason). The destination field for a route fault is the
affected route destination shown by evidence, not an unrelated next hop.

Keep tool calls targeted. Do not request raw CLI. When evidence is sufficient,
return only the exact semicolon-delimited answer lines requested by the user,
with no commentary or markdown.
"""


llm = ChatGoogleGenerativeAI(
    model="gemini-3.5-flash-lite",
)
tools = [resolve_device_interface, inspect_fault_device]
model = llm.bind_tools(tools)


def reason(state: MessagesState):
    return {
        "messages": [
            invoke_with_rate_limit_retry(model, state["messages"])
        ]
    }


builder = StateGraph(MessagesState)
builder.add_node("reason", reason)
builder.add_node("tools", ToolNode(tools, handle_tool_errors=True))
builder.add_edge(START, "reason")
builder.add_conditional_edges("reason", tools_condition)
builder.add_edge("tools", "reason")
fault_graph = builder.compile()


def invoke_fault(question_number: int, question: str):
    prompt = (
        f"Benchmark question number for every tool call: {question_number}\n\n"
        f"{question}"
    )
    return fault_graph.invoke(
        {"messages": [SystemMessage(content=SYSTEM_PROMPT), ("user", prompt)]},
        config={"recursion_limit": 30},
    )
