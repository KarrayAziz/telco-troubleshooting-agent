import ipaddress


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
            {
                "network": str(network),
                "prefix_length": network.prefixlen,
                "protocol": parts[1],
                "next_hop": next_hop,
                "outgoing_interface": outgoing_interface,
            }
        )

    if not matches:
        raise ValueError(
            f"No route found for {destination_ip}"
        )

    return max(
        matches,
        key=lambda route: route["prefix_length"],
    )

def find_lldp_neighbor(
    output: str,
    local_interface: str,
) -> dict:
    """
    Find the neighbor connected to a given local interface.
    """

    for line in output.splitlines():
        parts = line.split()

        if len(parts) < 4:
            continue

        if parts[0] != local_interface:
            continue

        return {
            "local_interface": parts[0],
            "neighbor_interface": parts[-2],
            "neighbor_device": parts[-1],
        }

    raise ValueError(
        f"No LLDP neighbor found on {local_interface}"
    )