import re
from typing import TypedDict
from pydantic import BaseModel
from langchain_google_genai import ChatGoogleGenerativeAI
from cli_tool import CLIExecutionError, execute_cli
from network_parsers import find_interface_ip
from network_parsers import find_arp_interface
from network_parsers import find_description_neighbor
from network_parsers import find_best_route
from network_parsers import find_best_static_route
from network_parsers import find_lldp_neighbor
from network_parsers import find_outgoing_interface
from network_parsers import find_vpn_instance
from network_parsers import find_trunk_members
from network_parsers import has_interface_ip
from network_parsers import has_vpn_instance
from network_parsers import logical_interface_id
from network_parsers import parse_lldp_neighbors
from langgraph.graph import (
    StateGraph,
    START,
    END,
)
from llm_utils import invoke_with_rate_limit_retry

class PathState(TypedDict, total=False):
    question_number: int
    question: str

    source_device: str
    destination_device: str
    destination_interface: str

    destination_ip: str
    routing_target_ip: str

    current_device: str

    next_hop_ip: str
    outgoing_interface: str
    next_device: str

    path: list[str]
    forwarding_history: list[str]

    hop_count: int

    route_status: str
    route_evidence: str
    degraded_reason: str
    logical_network_id: str
    vpn_instance: str

    final_answer: str


class PathTask(BaseModel):
    source_device: str
    destination_device: str | None = None
    destination_interface: str | None = None
    destination_ip: str | None = None


llm = ChatGoogleGenerativeAI(
    model="gemini-3.5-flash-lite",
)

task_parser = llm.with_structured_output(PathTask)


def parse_task(state: PathState):
    device_candidates = re.findall(
        r"\b[A-Z][A-Za-z0-9]*(?:-[A-Za-z0-9]+){2,}\b",
        state["question"],
    )
    task = invoke_with_rate_limit_retry(
        task_parser,
        f"""
Extract the networking path task.

Question:
{state["question"]}

Candidate device names found verbatim in the question:
{device_candidates}

Area and zone labels are context, never device names. The source is the
device sending/addressing/reaching the destination. Return a destination
device only when one is explicitly named; it may be null for IP-only tasks.
Return the destination interface if specified, and destination IP only if
explicitly given in the question. Device values must be verbatim names from
the question.
""",
    )

    source_device = task.source_device
    if source_device not in device_candidates and len(device_candidates) == 1:
        source_device = device_candidates[0]

    return {
        "source_device": source_device,
        "destination_device": task.destination_device,
        "destination_interface": task.destination_interface,
        "destination_ip": task.destination_ip,
        "routing_target_ip": task.destination_ip,
        "current_device": source_device,
        "path": [source_device],
        "forwarding_history": [
            f"{source_device}|{task.destination_ip or ''}"
        ],
        "hop_count": 0,
    }


def resolve_destination(state: PathState):
    if state.get("destination_ip"):
        return {}

    if not state.get("destination_device") or not state.get(
        "destination_interface"
    ):
        raise ValueError(
            "Path task has neither an explicit destination IP nor a "
            "complete destination device/interface"
        )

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
        "routing_target_ip": destination_ip,
    }


def route_lookup(state: PathState):
    try:
        routing_target = state.get("routing_target_ip") or state[
            "destination_ip"
        ]
        interfaces = None
        if not state.get("destination_device"):
            interfaces = execute_cli(
                state["question_number"],
                state["current_device"],
                "display ip interface brief",
            )
            if has_interface_ip(interfaces, routing_target):
                print(
                    f"[target] {routing_target} is local to "
                    f"{state['current_device']}"
                )
                if routing_target != state["destination_ip"]:
                    return {
                        "route_status": "tunnel_destination",
                        "route_evidence": "local_tunnel_endpoint",
                        "routing_target_ip": state["destination_ip"],
                    }
                return {
                    "route_status": "destination",
                    "route_evidence": "local_interface",
                }

        vpn_instance = state.get("vpn_instance")
        if (
            routing_target == state["destination_ip"]
            and state.get("logical_network_id")
            and interfaces is not None
        ):
            try:
                vpn_instance = find_vpn_instance(
                    interfaces,
                    state["logical_network_id"],
                )
            except ValueError:
                if not vpn_instance or not has_vpn_instance(
                    interfaces,
                    vpn_instance,
                ):
                    vpn_instance = None

        if vpn_instance and routing_target == state["destination_ip"]:
            command = (
                "display ip routing-table vpn-instance "
                f"{vpn_instance}"
            )
            route_evidence = f"vpn_routing_table:{vpn_instance}"
        else:
            command = "display ip routing-table"
            route_evidence = "routing_table"

        output = execute_cli(
            state["question_number"],
            state["current_device"],
            command,
        )
        try:
            route = find_best_route(
                output,
                routing_target,
            )
        except ValueError:
            if not vpn_instance or command != "display ip routing-table":
                raise
            command = (
                "display ip routing-table vpn-instance "
                f"{vpn_instance}"
            )
            output = execute_cli(
                state["question_number"],
                state["current_device"],
                command,
            )
            route = find_best_route(output, routing_target)
            route_evidence = f"vpn_recursive_route:{vpn_instance}"
    except (CLIExecutionError, ValueError) as exc:
        print(
            f"[route unavailable] {state['current_device']}: {exc}"
        )
        return {
            "route_status": "degraded",
            "degraded_reason": str(exc),
        }

    print(
        f"[route] {state['current_device']} "
        f"→ {route['network']} "
        f"via {route['next_hop']} "
        f"on {route['outgoing_interface']}"
    )

    if route["outgoing_interface"].upper() == "VXLAN":
        print(
            f"[tunnel] {state['current_device']} selects VTEP "
            f"{route['next_hop']}"
        )
        return {
            "route_status": "tunnel",
            "route_evidence": route_evidence,
            "routing_target_ip": route["next_hop"],
            "vpn_instance": vpn_instance,
        }

    next_hop_ip = route["next_hop"]
    if (
        not state.get("destination_device")
        and route["protocol"].lower() in {"direct", "connected"}
    ):
        next_hop_ip = state["destination_ip"]

    updates = {
        "route_status": "ready",
        "route_evidence": route_evidence,
        "next_hop_ip": next_hop_ip,
        "outgoing_interface": route[
            "outgoing_interface"
        ],
    }
    network_id = logical_interface_id(route["outgoing_interface"])
    if network_id:
        updates["logical_network_id"] = network_id
    if vpn_instance:
        updates["vpn_instance"] = vpn_instance
    return updates


def after_route_lookup(state: PathState):
    if state["route_status"] == "destination":
        return "destination"
    if state["route_status"] in {"tunnel", "tunnel_destination"}:
        return "reroute"
    if state["route_status"] == "ready":
        return "ready"
    return "degraded"


def degraded_route_lookup(state: PathState):
    """Recover a forwarding decision from configured static routes."""

    try:
        interfaces = execute_cli(
            state["question_number"],
            state["current_device"],
            "display ip interface brief",
        )
    except CLIExecutionError as exc:
        print(
            f"[route fallback failed] {state['current_device']}: {exc}"
        )
        return {
            "route_status": "failed",
            "degraded_reason": (
                f"{state.get('degraded_reason', '')}; fallback: {exc}"
            ),
        }

    try:
        config = execute_cli(
            state["question_number"],
            state["current_device"],
            "display current-configuration",
        )
        route = find_best_static_route(
            config,
            state["destination_ip"],
        )
        outgoing_interface = find_outgoing_interface(
            interfaces,
            route["next_hop"],
        )
        route_evidence = "configured_static_route"
    except (CLIExecutionError, ValueError) as static_exc:
        try:
            outgoing_interface = find_outgoing_interface(
                interfaces,
                state["destination_ip"],
            )
        except ValueError as connected_exc:
            print(
                f"[route fallback failed] {state['current_device']}: "
                f"{static_exc}; {connected_exc}"
            )
            return {
                "route_status": "failed",
                "degraded_reason": (
                    f"{state.get('degraded_reason', '')}; "
                    f"static fallback: {static_exc}; "
                    f"connected fallback: {connected_exc}"
                ),
            }

        route = {
            "network": "directly-connected",
            "next_hop": state["destination_ip"],
        }
        route_evidence = "connected_interface"

    print(
        f"[route fallback] {state['current_device']} "
        f"→ {route['network']} "
        f"via {route['next_hop']} "
        f"on {outgoing_interface}"
    )

    return {
        "route_status": "ready",
        "route_evidence": route_evidence,
        "next_hop_ip": route["next_hop"],
        "outgoing_interface": outgoing_interface,
    }


def after_degraded_route_lookup(state: PathState):
    if state["route_status"] == "ready":
        return "ready"
    return "failed"

def neighbor_lookup(state: PathState):
    output = execute_cli(
        state["question_number"],
        state["current_device"],
        "display lldp neighbor brief",
    )

    config = None
    description_candidates = []

    def resolve_interface(interface: str):
        nonlocal config, description_candidates
        try:
            return interface, find_lldp_neighbor(output, interface)
        except ValueError:
            if not interface.lower().startswith("eth-trunk"):
                return None
            if config is None:
                config = execute_cli(
                    state["question_number"],
                    state["current_device"],
                    "display current-configuration",
                )
            for member in find_trunk_members(config, interface):
                description_candidates.append(member)
                try:
                    return member, find_lldp_neighbor(output, member)
                except ValueError:
                    continue
            return None

    local_interface = state["outgoing_interface"]
    description_candidates.append(local_interface)
    resolved = resolve_interface(local_interface)

    if resolved is None:
        try:
            arp_output = execute_cli(
                state["question_number"],
                state["current_device"],
                "display arp",
            )
            arp_interface = find_arp_interface(
                arp_output,
                state["next_hop_ip"],
            )
            resolved = resolve_interface(arp_interface)
            if resolved is not None:
                print(
                    f"[neighbor interface] {state['outgoing_interface']} "
                    f"via ARP {state['next_hop_ip']} → {resolved[0]}"
                )
        except (CLIExecutionError, ValueError):
            pass

    if resolved is None:
        try:
            descriptions = execute_cli(
                state["question_number"],
                state["current_device"],
                "display interface description",
            )
            for candidate_interface in description_candidates:
                try:
                    candidate = find_description_neighbor(
                        descriptions,
                        candidate_interface,
                    )
                    resolved = candidate_interface, candidate
                    print(
                        f"[neighbor description] {candidate_interface} → "
                        f"{candidate['neighbor_device']}"
                    )
                    break
                except ValueError:
                    continue
        except CLIExecutionError:
            pass

    if resolved is None:
        for candidate in parse_lldp_neighbors(output):
            if candidate["neighbor_device"] in state["path"]:
                continue
            try:
                candidate_interfaces = execute_cli(
                    state["question_number"],
                    candidate["neighbor_device"],
                    "display ip interface brief",
                )
            except CLIExecutionError:
                continue
            if has_interface_ip(
                candidate_interfaces,
                state["destination_ip"],
            ):
                resolved = candidate["local_interface"], candidate
                print(
                    f"[neighbor endpoint] {candidate['neighbor_device']} "
                    f"owns {state['destination_ip']}"
                )
                break

    if resolved is None:
        raise ValueError(
            "Could not resolve logical egress to a verified neighbor"
        )

    local_interface, neighbor = resolved

    print(
        f"[neighbor] "
        f"{state['current_device']} "
        f"{local_interface} "
        f"→ {neighbor['neighbor_device']}"
    )

    return {
        "next_device": neighbor[
            "neighbor_device"
        ],
    }

def advance(state: PathState):
    next_device = state["next_device"]
    forwarding_key = (
        f"{next_device}|"
        f"{state.get('routing_target_ip') or state['destination_ip']}"
    )

    if forwarding_key in state.get("forwarding_history", []):
        raise RuntimeError(
            f"Routing loop detected at forwarding state: {forwarding_key}"
        )

    new_path = [
        *state["path"],
        next_device,
    ]

    return {
        "current_device": next_device,
        "path": new_path,
        "forwarding_history": [
            *state.get("forwarding_history", []),
            forwarding_key,
        ],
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


def finish_degraded(state: PathState):
    """Return the verified path prefix instead of inventing an unproven hop."""

    return {
        "final_answer": "->".join(state["path"]),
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
    "degraded_route_lookup",
    degraded_route_lookup,
)

builder.add_node(
    "advance",
    advance,
)

builder.add_node(
    "finish",
    finish,
)

builder.add_node(
    "finish_degraded",
    finish_degraded,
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

builder.add_conditional_edges(
    "route_lookup",
    after_route_lookup,
    {
        "ready": "neighbor_lookup",
        "degraded": "degraded_route_lookup",
        "destination": "finish",
        "reroute": "route_lookup",
    },
)

builder.add_conditional_edges(
    "degraded_route_lookup",
    after_degraded_route_lookup,
    {
        "ready": "neighbor_lookup",
        "failed": "finish_degraded",
    },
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

builder.add_edge(
    "finish_degraded",
    END,
)


path_graph = builder.compile()
