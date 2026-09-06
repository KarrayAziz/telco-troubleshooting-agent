import json
import re

from langchain_core.tools import tool

from cli_tool import CLIExecutionError, execute_cli
from network_parsers import find_best_route, find_interface_ip, parse_lldp_neighbors


def _safe_cli(question_number: int, device: str, command: str) -> str:
    try:
        return execute_cli(question_number, device, command)
    except CLIExecutionError as exc:
        return f"CLI_ERROR {exc.status_code}: {exc.payload}"


def _matching_lines(output: str, values: list[str], limit: int = 40) -> list[str]:
    lowered = [value.lower() for value in values if value]
    lines = []
    for raw_line in output.splitlines():
        line = " ".join(raw_line.split())
        if not line:
            continue
        if any(value in line.lower() for value in lowered):
            lines.append(line)
            if len(lines) >= limit:
                break
    return lines


def _interface_summary(output: str, outgoing_interface: str | None) -> list[str]:
    """Return current state only for the forwarding interface under test."""

    if not outgoing_interface:
        return []
    rows = []
    for raw_line in output.splitlines():
        line = " ".join(raw_line.split())
        if not line:
            continue
        parts = line.split()
        if parts[0].lower() == outgoing_interface.lower():
            rows.append(line)
    return rows[:4]


def _configuration_summary(
    output: str,
    destination_ip: str,
    next_hop: str | None,
    outgoing_interface: str | None,
) -> list[str]:
    """Keep route/protocol signals and the selected interface's config block."""

    rows = []
    in_selected_interface = False
    selected = outgoing_interface.lower() if outgoing_interface else None
    protocol_terms = (
        "ospf",
        "bgp",
        "isis",
        "vxlan",
        "vpn-instance",
        "srv6",
        "l2vpn",
        "l3vpn",
    )
    for raw_line in output.splitlines():
        line = " ".join(raw_line.split())
        if not line:
            continue
        lowered = line.lower()
        if lowered.startswith("interface "):
            interface = line.split(maxsplit=1)[1].lower()
            in_selected_interface = interface == selected
        elif line == "#":
            in_selected_interface = False

        route_signal = lowered.startswith("ip route-static") and (
            destination_ip in line
            or bool(next_hop and next_hop in line)
            or "blackhole" in lowered
            or "null0" in lowered
        )
        global_signal = any(term in lowered for term in protocol_terms)
        if in_selected_interface or route_signal or global_signal:
            rows.append(line)
            if len(rows) >= 80:
                break
    return rows


def inspect_fault_device_data(
    question_number: int,
    device_name: str,
    destination_ip: str,
) -> dict:
    """Collect compact deterministic evidence for one device."""

    routing = _safe_cli(
        question_number, device_name, "display ip routing-table"
    )
    route = None
    route_error = None
    if routing.startswith("CLI_ERROR"):
        route_error = routing
    else:
        try:
            route = find_best_route(routing, destination_ip)
        except ValueError as exc:
            route_error = str(exc)

    outgoing = route.get("outgoing_interface") if route else None
    next_hop = route.get("next_hop") if route else None

    lldp = _safe_cli(
        question_number, device_name, "display lldp neighbor brief"
    )
    neighbors = [] if lldp.startswith("CLI_ERROR") else parse_lldp_neighbors(lldp)

    interfaces = _safe_cli(
        question_number, device_name, "display interface brief"
    )
    arp = _safe_cli(question_number, device_name, "display arp")
    config = _safe_cli(
        question_number, device_name, "display current-configuration"
    )
    alarms = _safe_cli(
        question_number, device_name, "display alarm active"
    )
    signal_terms = [
        "error",
        "fault",
        "conflict",
        "congestion",
        "down",
        "fail",
        "ospf",
        "bgp",
        "vxlan",
        "vpn",
        "mtu",
        "mac",
        "loop",
    ]

    return {
        "device": device_name,
        "destination_ip": destination_ip,
        "selected_route": route,
        "route_error": route_error,
        "route_is_blackhole": bool(
            route
            and (
                route.get("outgoing_interface", "").lower() in {"null0", "null"}
                or route.get("next_hop") == "0.0.0.0"
            )
        ),
        "neighbors": neighbors,
        "interface_signals": _interface_summary(interfaces, outgoing),
        "arp_signals": _matching_lines(
            arp, [destination_ip, next_hop or ""], limit=12
        ),
        "configuration_signals": _configuration_summary(
            config,
            destination_ip,
            next_hop,
            outgoing,
        ),
        "alarm_signals": _matching_lines(alarms, signal_terms, limit=30),
        # Historical log entries often describe startup transitions that are
        # no longer active. Current interface/config/alarm state is authoritative.
        "log_signals": [],
    }


@tool
def inspect_fault_device(
    question_number: int,
    device_name: str,
    destination_ip: str,
) -> str:
    """Inspect one device for route, port, ARP, protocol, and alarm faults."""

    data = inspect_fault_device_data(
        question_number,
        device_name,
        destination_ip,
    )
    return json.dumps(data, separators=(",", ":"))


@tool
def resolve_device_interface(
    question_number: int,
    device_name: str,
    interface_name: str,
) -> str:
    """Resolve the destination IP of a named device interface."""

    output = _safe_cli(
        question_number,
        device_name,
        "display ip interface brief",
    )
    if output.startswith("CLI_ERROR"):
        return output
    try:
        return find_interface_ip(output, interface_name)
    except ValueError as exc:
        return f"PARSE_ERROR: {exc}"
