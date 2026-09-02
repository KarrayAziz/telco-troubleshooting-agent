import requests

from langchain_core.tools import tool


SERVER_URL = "http://127.0.0.1:7860/api/agent/execute"


@tool
def run_cli(
    question_number: int,
    device_name: str,
    command: str,
) -> str:
    """
    Execute a supported CLI command on a simulated network device.

    Useful Huawei commands supported by this benchmark:

    Network topology:
    - display interface brief
    - display interface description
    - display ip interface brief
    - display lldp neighbor brief
    - display arp

    Routing:
    - display ip routing-table
    - display ospf peer
    - display ospf routing

    Configuration / diagnostics:
    - display current-configuration

    IMPORTANT:
    Destination-filtered routing commands such as
    "display ip routing-table 192.168.70.22" are NOT supported.
    Use the full "display ip routing-table" command and inspect its output.

    Prefer targeted commands such as routing-table, LLDP, interface status,
    and ARP before requesting the much larger current configuration.

    If a command fails, use the returned CLI error to select another
    supported command.

    Args:
        question_number:
            Current benchmark question number.

        device_name:
            Exact network device name.

        command:
            Vendor-specific CLI command.
    """

    response = requests.post(
        SERVER_URL,
        json={
            "question_number": question_number,
            "device_name": device_name,
            "command": command,
        },
        timeout=30,
    )

    data = response.json()

    if response.status_code != 200:
        return f"Tool error: {data}"

    return data["result"]