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
    Execute a CLI command on a simulated network device for the current
    troubleshooting benchmark scenario.

    The tool returns the device's CLI output exactly as observed in the
    simulated network environment.

    Common Huawei commands supported by this benchmark include:
    - display interface brief
    - display interface description
    - display ip interface brief
    - display lldp neighbor brief
    - display arp
    - display ip routing-table
    - display current-configuration
    - display ospf peer
    - display ospf routing

    The simulator accepts only a predefined command set. If a command fails,
    inspect the returned CLI error and choose an appropriate supported command.

    Args:
        question_number:
            Number of the current benchmark scenario. Always use the number
            specified in the user's task.

        device_name:
            Exact name of the network device to inspect.

        command:
            Vendor-specific CLI command to execute.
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