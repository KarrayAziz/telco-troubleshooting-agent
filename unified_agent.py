import ipaddress
import re

from device_inventory import load_device_inventory
from fault_graph import fault_graph, invoke_fault
from path_graph import path_graph
from topology_graph import topology_graph


FAULT_REASONS = {
    "blackhole route",
    "missing static route",
    "static route error",
    "ARP configuration error",
    "routing loop",
    "BGP configuration error",
    "OSPF configuration error",
    "loopback IP configuration conflict",
    "VXLAN configuration error",
    "L3VPN configuration error",
    "L2VPN configuration error",
    "IS-IS configuration error",
    "SRV6-Policy tunnel planning error",
    "shutdown",
    "interface IP error",
    "traffic congestion on port bandwidth",
    "MAC address configuration error",
    "VPN configuration missing",
    "MTU value configuration error",
    "host information collection function missing",
}


def extract_text(message) -> str:
    if isinstance(message.content, str):
        return message.content.strip()
    return "".join(
        block.get("text", "")
        for block in message.content
        if isinstance(block, dict) and block.get("type") == "text"
    ).strip()


def classify_task(question: str) -> str:
    """Classify by task semantics without using benchmark identifiers."""

    lowered = question.lower()
    if (
        "fault reason" in lowered
        or "traffic interruption" in lowered
        or "service is unreachable" in lowered
        or "ping" in lowered and "unreachable" in lowered
        or "no connectivity" in lowered
        or "conflict alarm" in lowered
    ):
        return "fault"
    if (
        "planning data" in lowered
        or "planned data" in lowered
        or "link information" in lowered
        or "topology links" in lowered
    ) and "local" in lowered and (
        "remote" in lowered or "peer" in lowered
    ):
        return "topology"
    if "path" in lowered or "addressing" in lowered:
        return "path"
    raise ValueError("Could not classify task semantics")


def _normalize_fault_destination(question: str, field: str) -> str:
    if "/" not in field:
        return field
    try:
        network = ipaddress.ip_network(field, strict=False)
    except ValueError:
        return field
    candidates = re.findall(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", question)
    matches = []
    for candidate in candidates:
        try:
            if ipaddress.ip_address(candidate) in network:
                matches.append(candidate)
        except ValueError:
            continue
    return matches[-1] if matches else field.split("/", 1)[0]


def validate_fault_answer(question: str, answer: str) -> tuple[str, list[str]]:
    inventory = set(load_device_inventory())
    errors = []
    normalized_lines = []
    for line in (value.strip() for value in answer.splitlines() if value.strip()):
        parts = line.split(";")
        if len(parts) != 3:
            errors.append(f"invalid field count: {line}")
            continue
        device, field, reason = parts
        if device not in inventory:
            errors.append(f"unknown device: {device}")
        if reason not in FAULT_REASONS:
            errors.append(f"unsupported fault reason: {reason}")
        if "route" in reason.lower() or reason in {
            "BGP configuration error",
            "L3VPN configuration error",
            "L2VPN configuration error",
            "IS-IS configuration error",
            "SRV6-Policy tunnel planning error",
            "routing loop",
        }:
            field = _normalize_fault_destination(question, field)
        normalized_lines.append(f"{device};{field};{reason}")
    if not normalized_lines:
        errors.append("no valid answer lines")
    return "\n".join(normalized_lines), errors


def run_fault_validated(question_number: int, question: str) -> dict:
    result = invoke_fault(question_number, question)
    answer = extract_text(result["messages"][-1])
    answer, errors = validate_fault_answer(question, answer)
    if errors:
        repair = (
            "Your proposed answer failed validation: "
            + "; ".join(errors)
            + ". Correct it using only the tool evidence already gathered. "
            "Return only valid answer lines."
        )
        result = fault_graph.invoke(
            {"messages": [*result["messages"], ("user", repair)]},
            config={"recursion_limit": 12},
        )
        answer = extract_text(result["messages"][-1])
        answer, errors = validate_fault_answer(question, answer)
    return {
        "task_type": "fault",
        "final_answer": answer,
        "validation_errors": errors,
    }


def run_unified(question_number: int, question: str) -> dict:
    task_type = classify_task(question)
    if task_type == "path":
        result = path_graph.invoke(
            {"question_number": question_number, "question": question}
        )
    elif task_type == "topology":
        result = topology_graph.invoke(
            {"question_number": question_number, "question": question}
        )
    else:
        return run_fault_validated(question_number, question)
    return {
        **result,
        "task_type": task_type,
    }
