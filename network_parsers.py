import ipaddress
import re


def _route_result(
    network: ipaddress.IPv4Network | ipaddress.IPv6Network,
    protocol: str,
    next_hop: str,
    outgoing_interface: str | None = None,
) -> dict:
    result = {
        "network": str(network),
        "prefix_length": network.prefixlen,
        "protocol": protocol,
        "next_hop": next_hop,
    }
    if outgoing_interface is not None:
        result["outgoing_interface"] = outgoing_interface
    return result


def find_interface_ip(
    output: str,
    interface_name: str,
) -> str:
    """
    Extract the IP address of a specific interface from
    'display ip interface brief'.
    """

    for line in output.splitlines():
        parts = line.split()

        if not parts:
            continue

        if parts[0] != interface_name:
            continue

        for value in parts[1:]:
            if "/" not in value:
                continue

            try:
                interface = ipaddress.ip_interface(value)
                return str(interface.ip)
            except ValueError:
                continue

    raise ValueError(
        f"Could not find IP for interface {interface_name}"
    )


def has_interface_ip(output: str, address: str) -> bool:
    """Return whether an address is configured on any local interface."""

    target = ipaddress.ip_address(address)
    for line in output.splitlines():
        parts = line.split()
        if len(parts) < 2 or "/" not in parts[1]:
            continue
        try:
            if ipaddress.ip_interface(parts[1]).ip == target:
                return True
        except ValueError:
            continue
    return False


def parse_interface_addresses(output: str) -> dict[str, str]:
    """Map configured unicast interface addresses to interface names."""

    addresses = {}
    for line in output.splitlines():
        parts = line.split()
        if len(parts) < 2:
            continue
        candidate = parts[1]
        try:
            interface = ipaddress.ip_interface(candidate)
        except ValueError:
            try:
                address = ipaddress.ip_address(candidate)
            except ValueError:
                continue
            addresses[str(address)] = parts[0]
        else:
            if len(parts) >= 4 and parts[2].lower() != "up":
                continue
            addresses[str(interface.ip)] = parts[0]
    return addresses


def is_physical_interface(interface_name: str) -> bool:
    """Return whether a name denotes a non-subinterface physical link."""

    name = re.sub(r"\([^)]*\)$", "", interface_name)
    if "." in name:
        return False
    return name.lower().startswith(
        ("ge", "xge", "gigabitethernet", "eth-trunk")
    )


def canonical_interface_name(interface_name: str) -> str:
    """Normalize display variants for interface identity comparisons."""

    name = re.sub(r"\([^)]*\)$", "", interface_name)
    name = re.sub(r"(?i)^GigabitEthernet", "GE", name)
    return name.lower()


def logical_interface_id(interface_name: str) -> str | None:
    """Extract a VLAN/bridge-domain identifier from a logical interface."""

    lowered = interface_name.lower()
    for prefix in ("vlanif", "vbdif"):
        if lowered.startswith(prefix):
            suffix = interface_name[len(prefix):]
            return suffix if suffix.isdigit() else None
    return None


def find_vpn_instance(output: str, network_id: str) -> str:
    """Find the VPN instance associated with a Vlanif/Vbdif identifier."""

    for line in output.splitlines():
        parts = line.split()
        if len(parts) < 5:
            continue
        if logical_interface_id(parts[0]) != network_id:
            continue
        vpn = parts[-1]
        if vpn != "--":
            return vpn

    raise ValueError(
        f"No VPN instance found for logical network {network_id}"
    )


def has_vpn_instance(output: str, vpn_instance: str) -> bool:
    """Return whether an interface table contains a VPN instance."""

    return any(
        len(parts := line.split()) >= 5 and parts[-1] == vpn_instance
        for line in output.splitlines()
    )

def find_best_route(
    output: str,
    destination_ip: str,
) -> dict:
    """
    Find the longest-prefix route matching destination_ip.
    """

    destination = ipaddress.ip_address(destination_ip)

    matches = []

    for line in output.splitlines():
        parts = line.split()

        if len(parts) < 3:
            continue

        prefix = parts[0]

        if "/" not in prefix:
            continue

        try:
            network = ipaddress.ip_network(
                prefix,
                strict=False,
            )
        except ValueError:
            continue

        if destination not in network:
            continue

        next_hop = parts[-2]
        outgoing_interface = parts[-1]

        try:
            ipaddress.ip_address(next_hop)
        except ValueError:
            continue

        matches.append(
            _route_result(
                network,
                parts[1],
                next_hop,
                outgoing_interface,
            )
        )

    if not matches:
        raise ValueError(
            f"No route found for {destination_ip}"
        )

    return max(
        matches,
        key=lambda route: route["prefix_length"],
    )


def find_best_static_route(
    output: str,
    destination_ip: str,
) -> dict:
    """Find a longest-prefix Huawei ``ip route-static`` entry."""

    destination = ipaddress.ip_address(destination_ip)
    matches = []

    for line in output.splitlines():
        parts = line.split()
        if len(parts) < 5 or parts[:2] != ["ip", "route-static"]:
            continue

        try:
            network = ipaddress.ip_network(
                f"{parts[2]}/{parts[3]}",
                strict=False,
            )
            next_hop = str(ipaddress.ip_address(parts[4]))
        except ValueError:
            continue

        if destination in network:
            matches.append(
                _route_result(network, "StaticConfig", next_hop)
            )

    if not matches:
        raise ValueError(
            f"No configured static route found for {destination_ip}"
        )

    return max(
        matches,
        key=lambda route: route["prefix_length"],
    )


def find_outgoing_interface(
    output: str,
    next_hop_ip: str,
) -> str:
    """Map a next-hop IP to the local routed interface subnet."""

    next_hop = ipaddress.ip_address(next_hop_ip)
    candidates: list[tuple[int, str]] = []

    for line in output.splitlines():
        parts = line.split()
        if len(parts) < 2 or "/" not in parts[1]:
            continue

        try:
            interface = ipaddress.ip_interface(parts[1])
        except ValueError:
            continue

        if next_hop in interface.network and next_hop != interface.ip:
            candidates.append((interface.network.prefixlen, parts[0]))

    if not candidates:
        raise ValueError(
            f"Could not map next hop {next_hop_ip} to a local interface"
        )

    return max(candidates)[1]

def find_lldp_neighbor(
    output: str,
    local_interface: str,
) -> dict:
    """
    Find the neighbor connected to a given local interface.
    """

    for neighbor in parse_lldp_neighbors(output):
        if neighbor["local_interface"] == local_interface:
            return neighbor

    raise ValueError(
        f"No LLDP neighbor found on {local_interface}"
    )


def parse_lldp_neighbors(output: str) -> list[dict]:
    """Parse all rows from Huawei's brief LLDP table."""

    def looks_like_interface(value: str) -> bool:
        return bool(
            re.fullmatch(
                r"(?i)(?:GE|GigabitEthernet|XGE|Eth-Trunk)"
                r"[0-9][A-Za-z0-9/().-]*",
                value,
            )
        )

    neighbors = []
    for line in output.splitlines():
        parts = line.split()

        if len(parts) < 4:
            continue

        if looks_like_interface(parts[0]) and looks_like_interface(parts[-2]):
            neighbors.append(
                {
                    "local_interface": parts[0],
                    "neighbor_interface": parts[-2],
                    "neighbor_device": parts[-1],
                }
            )
        elif looks_like_interface(parts[1]) and looks_like_interface(parts[-1]):
            neighbors.append(
                {
                    "local_interface": parts[1],
                    "neighbor_interface": parts[-1],
                    "neighbor_device": parts[0],
                }
            )

    return neighbors


def find_arp_interface(output: str, address: str) -> str:
    """Find the physical or logical interface for an ARP entry."""

    target = str(ipaddress.ip_address(address))
    for line in output.splitlines():
        parts = line.split()
        if len(parts) < 4 or parts[0] != target:
            continue
        for value in reversed(parts[1:]):
            if value.lower().startswith(
                ("ge", "xge", "eth", "vlanif", "vbdif")
            ):
                return value

    raise ValueError(f"No ARP entry found for {target}")


def find_trunk_members(output: str, trunk_interface: str) -> list[str]:
    """Find physical members of a Huawei Eth-Trunk from configuration."""

    match = re.match(r"(?i)Eth-Trunk(\d+)", trunk_interface)
    if not match:
        return []
    trunk_id = match.group(1)

    current_interface = None
    members = []
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if line.startswith("interface "):
            current_interface = line.split(maxsplit=1)[1]
            continue
        if line == "#":
            current_interface = None
            continue
        if (
            current_interface
            and current_interface.lower().startswith(
                ("ge", "xge", "eth", "gigabitethernet")
            )
            and line == f"eth-trunk {trunk_id}"
        ):
            members.append(current_interface)

    return members


def find_description_neighbor(
    output: str,
    local_interface: str,
) -> dict:
    """Parse a peer node and port from an interface description row."""

    def canonical(name: str) -> str:
        name = re.sub(r"\([^)]*\)$", "", name)
        return re.sub(r"(?i)^GigabitEthernet", "GE", name).lower()

    target = canonical(local_interface)
    for line in output.splitlines():
        parts = line.split()
        if len(parts) < 4 or canonical(parts[0]) != target:
            continue
        description = "".join(parts[3:])
        interface_pattern = (
            r"((?:GE|GigabitEthernet|Eth-Trunk)[0-9][A-Za-z0-9/.-]*)$"
        )
        match = re.search(
            r"(?i)(?:^|[_-])to[_-](.+?)[_-]" + interface_pattern,
            description,
        )
        if not match:
            match = re.search(
                r"(?i)(?:^|[_-])from[_-](.+?)[_-]" + interface_pattern,
                description,
            )
        if not match:
            continue
        return {
            "local_interface": local_interface,
            "neighbor_device": match.group(1),
            "neighbor_interface": match.group(2),
        }

    raise ValueError(
        f"No peer description found on {local_interface}"
    )


def parse_description_neighbors(output: str) -> list[dict]:
    """Parse UP links whose interface descriptions name the peer and port."""

    neighbors = []
    for line in output.splitlines():
        parts = line.split()
        if len(parts) < 4 or parts[1].lower() != "up":
            continue
        local_interface = re.sub(r"\([^)]*\)$", "", parts[0])
        try:
            neighbor = find_description_neighbor(line, local_interface)
        except ValueError:
            continue
        if parts[2].lower() == "up":
            neighbors.append(neighbor)
    return neighbors
