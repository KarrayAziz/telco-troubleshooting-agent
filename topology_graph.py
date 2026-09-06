import re
from typing import TypedDict

from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel

from cli_tool import CLIExecutionError, execute_cli
from device_inventory import load_device_inventory
from llm_utils import invoke_with_rate_limit_retry
from network_parsers import (
    canonical_interface_name,
    find_arp_interface,
    is_physical_interface,
    parse_interface_addresses,
    parse_description_neighbors,
    parse_lldp_neighbors,
)


class TopologyState(TypedDict, total=False):
    question_number: int
    question: str
    target_device: str
    candidate_devices: list[str]
    links: list[dict]
    evidence_mode: str
    cli_calls: int
    final_answer: str


class TopologyTask(BaseModel):
    target_device: str


llm = ChatGoogleGenerativeAI(
    model="gemini-3.5-flash-lite",
)
task_parser = llm.with_structured_output(TopologyTask)


def _device_candidates(question: str) -> list[str]:
    return list(
        dict.fromkeys(
            re.findall(
                r"\b[A-Z][A-Za-z0-9]*(?:-[A-Za-z0-9]+){2,}\b",
                question,
            )
        )
    )


def parse_task(state: TopologyState):
    candidates = _device_candidates(state["question"])
    task = invoke_with_rate_limit_retry(
        task_parser,
        "Identify the single device whose UP links must be reconstructed. "
        "Return a verbatim device name, not an area label or surrounding "
        f"candidate.\nCandidates: {candidates}\nQuestion:\n{state['question']}",
    )
    target = task.target_device
    if target not in candidates and candidates:
        target = candidates[0]
    return {
        "target_device": target,
        "candidate_devices": [name for name in candidates if name != target],
        "cli_calls": 0,
    }


def collect_direct(state: TopologyState):
    calls = state.get("cli_calls", 0)
    try:
        output = execute_cli(
            state["question_number"],
            state["target_device"],
            "display lldp neighbor brief",
        )
        calls += 1
        links = parse_lldp_neighbors(output)
        if links:
            return {
                "links": links,
                "evidence_mode": "lldp",
                "cli_calls": calls,
            }
    except CLIExecutionError:
        calls += 1

    try:
        output = execute_cli(
            state["question_number"],
            state["target_device"],
            "display interface description",
        )
        calls += 1
        links = parse_description_neighbors(output)
    except CLIExecutionError:
        calls += 1
        links = []

    return {
        "links": links,
        "evidence_mode": "description" if links else "reverse",
        "cli_calls": calls,
    }


def after_direct(state: TopologyState):
    return "finish" if state.get("links") else "reverse"


def _commands_for(device: str) -> tuple[str, str]:
    if device == "PSS":
        return "show lldp neighbors", "show interface description"
    return "display lldp neighbor brief", "display interface description"


def _arp_command(device: str) -> str:
    return "show ip arp" if device == "PSS" else "display arp"


def collect_reverse(state: TopologyState):
    target = state["target_device"]
    candidates = state.get("candidate_devices") or load_device_inventory()
    calls = state.get("cli_calls", 0)
    links = []
    arp_links = []
    seen = set()
    target_addresses = {}

    try:
        target_output = execute_cli(
            state["question_number"],
            target,
            "display ip interface brief",
        )
        calls += 1
        target_addresses = {
            address: interface
            for address, interface in parse_interface_addresses(
                target_output
            ).items()
            if is_physical_interface(interface)
        }
    except CLIExecutionError:
        calls += 1

    for device in candidates:
        if device == target:
            continue
        lldp_command, description_command = _commands_for(device)
        neighbor_rows = []
        try:
            output = execute_cli(
                state["question_number"], device, lldp_command
            )
            calls += 1
            neighbor_rows = parse_lldp_neighbors(output)
        except CLIExecutionError:
            calls += 1

        matched_target = False
        for row in neighbor_rows:
            if row["neighbor_device"].lower() != target.lower():
                continue
            matched_target = True
            key = (row["neighbor_interface"], device, row["local_interface"])
            if key in seen:
                continue
            seen.add(key)
            links.append(
                {
                    "local_interface": row["neighbor_interface"],
                    "neighbor_device": device,
                    "neighbor_interface": row["local_interface"],
                }
            )

        if matched_target:
            continue
        try:
            output = execute_cli(
                state["question_number"], device, description_command
            )
            calls += 1
        except CLIExecutionError:
            calls += 1
            continue
        for row in parse_description_neighbors(output):
            if row["neighbor_device"].lower() != target.lower():
                continue
            key = (row["neighbor_interface"], device, row["local_interface"])
            if key in seen:
                continue
            seen.add(key)
            links.append(
                {
                    "local_interface": row["neighbor_interface"],
                    "neighbor_device": device,
                    "neighbor_interface": row["local_interface"],
                }
            )

        if not target_addresses:
            continue
        try:
            arp_output = execute_cli(
                state["question_number"], device, _arp_command(device)
            )
            calls += 1
        except CLIExecutionError:
            calls += 1
            continue
        for address, target_interface in target_addresses.items():
            try:
                peer_interface = find_arp_interface(arp_output, address)
            except ValueError:
                continue
            if not is_physical_interface(peer_interface):
                continue
            key = (target_interface, device, peer_interface)
            if key in seen:
                continue
            seen.add(key)
            arp_links.append(
                {
                    "local_interface": target_interface,
                    "neighbor_device": device,
                    "neighbor_interface": peer_interface,
                }
            )

    resolved_interfaces = {
        canonical_interface_name(link["local_interface"])
        for link in links
    }
    for link in arp_links:
        local_key = canonical_interface_name(link["local_interface"])
        if local_key in resolved_interfaces:
            continue
        resolved_interfaces.add(local_key)
        links.append(link)

    return {
        "links": links,
        "evidence_mode": "reverse",
        "cli_calls": calls,
    }


def _interface_sort_key(link: dict):
    return [
        int(value) if value.isdigit() else value.lower()
        for value in re.split(r"(\d+)", link["local_interface"])
    ]


def finish(state: TopologyState):
    target = state["target_device"]
    lines = [
        f"{target}({link['local_interface']})->"
        f"{link['neighbor_device']}({link['neighbor_interface']})"
        for link in sorted(state.get("links", []), key=_interface_sort_key)
    ]
    return {"final_answer": "\n".join(lines)}


builder = StateGraph(TopologyState)
builder.add_node("parse_task", parse_task)
builder.add_node("collect_direct", collect_direct)
builder.add_node("collect_reverse", collect_reverse)
builder.add_node("finish", finish)
builder.add_edge(START, "parse_task")
builder.add_edge("parse_task", "collect_direct")
builder.add_conditional_edges(
    "collect_direct",
    after_direct,
    {"finish": "finish", "reverse": "collect_reverse"},
)
builder.add_edge("collect_reverse", "finish")
builder.add_edge("finish", END)

topology_graph = builder.compile()
