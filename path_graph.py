from typing import TypedDict
from pydantic import BaseModel
from langchain_google_genai import ChatGoogleGenerativeAI
from cli_tool import execute_cli
from network_parsers import find_interface_ip
from network_parsers import find_best_route
from network_parsers import find_lldp_neighbor
from langgraph.graph import (
    StateGraph,
    START,
    END,
)

class PathState(TypedDict, total=False):
    question_number: int
    question: str

    source_device: str
    destination_device: str
    destination_interface: str

    destination_ip: str

    current_device: str

    next_hop_ip: str
    outgoing_interface: str
    next_device: str

    path: list[str]

    hop_count: int

    final_answer: str


class PathTask(BaseModel):
    source_device: str
    destination_device: str
    destination_interface: str | None = None
    destination_ip: str | None = None


llm = ChatGoogleGenerativeAI(
    model="gemini-3.5-flash-lite",
)

task_parser = llm.with_structured_output(PathTask)


def parse_task(state: PathState):
    task = task_parser.invoke(
        f"""
Extract the networking path task.

Question:
{state["question"]}

Return the source device, destination device,
destination interface if specified, and destination IP
only if explicitly given in the question.
"""
    )

    return {
        "source_device": task.source_device,
        "destination_device": task.destination_device,
        "destination_interface": task.destination_interface,
        "destination_ip": task.destination_ip,
        "current_device": task.source_device,
        "path": [task.source_device],
        "hop_count": 0,
    }


def resolve_destination(state: PathState):
    if state.get("destination_ip"):
        return {}

    output = execute_cli(
        state["question_number"],
        state["destination_device"],
        "display ip interface brief",
    )

    destination_ip = find_interface_ip(
        output,
        state["destination_interface"],
    )

    print(
        f"[target] "
        f"{state['destination_device']} "
        f"{state['destination_interface']} "
        f"= {destination_ip}"
    )

    return {
        "destination_ip": destination_ip,
    }


def route_lookup(state: PathState):
    output = execute_cli(
        state["question_number"],
        state["current_device"],
        "display ip routing-table",
    )

    route = find_best_route(
        output,
        state["destination_ip"],
    )

    print(
        f"[route] {state['current_device']} "
        f"→ {route['network']} "
        f"via {route['next_hop']} "
        f"on {route['outgoing_interface']}"
    )

    return {
        "next_hop_ip": route["next_hop"],
        "outgoing_interface": route[
            "outgoing_interface"
        ],
    }

def neighbor_lookup(state: PathState):
    output = execute_cli(
        state["question_number"],
        state["current_device"],
        "display lldp neighbor brief",
    )

    neighbor = find_lldp_neighbor(
        output,
        state["outgoing_interface"],
    )

    print(
        f"[neighbor] "
        f"{state['current_device']} "
        f"{state['outgoing_interface']} "
        f"→ {neighbor['neighbor_device']}"
    )

    return {
        "next_device": neighbor[
            "neighbor_device"
        ],
    }

def advance(state: PathState):
    next_device = state["next_device"]

    if next_device in state["path"]:
        raise RuntimeError(
            f"Routing loop detected: {next_device}"
        )

    new_path = [
        *state["path"],
        next_device,
    ]

    return {
        "current_device": next_device,
        "path": new_path,
        "hop_count": state["hop_count"] + 1,
    }

def after_advance(state: PathState):
    if state["current_device"] == state["destination_device"]:
        return "finish"

    if state["hop_count"] >= 12:
        raise RuntimeError(
            "Maximum hop count exceeded"
        )

    return "continue"

def finish(state: PathState):
    answer = "->".join(state["path"])

    return {
        "final_answer": answer,
    }



builder = StateGraph(PathState)

builder.add_node(
    "parse_task",
    parse_task,
)

builder.add_node(
    "resolve_destination",
    resolve_destination,
)

builder.add_node(
    "route_lookup",
    route_lookup,
)

builder.add_node(
    "neighbor_lookup",
    neighbor_lookup,
)

builder.add_node(
    "advance",
    advance,
)

builder.add_node(
    "finish",
    finish,
)


builder.add_edge(
    START,
    "parse_task",
)

builder.add_edge(
    "parse_task",
    "resolve_destination",
)

builder.add_edge(
    "resolve_destination",
    "route_lookup",
)

builder.add_edge(
    "route_lookup",
    "neighbor_lookup",
)

builder.add_edge(
    "neighbor_lookup",
    "advance",
)

builder.add_conditional_edges(
    "advance",
    after_advance,
    {
        "continue": "route_lookup",
        "finish": "finish",
    },
)

builder.add_edge(
    "finish",
    END,
)


path_graph = builder.compile()