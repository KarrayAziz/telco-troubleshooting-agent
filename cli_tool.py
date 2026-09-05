import requests
from langchain_core.tools import tool

SERVER_URL = "http://127.0.0.1:7860/api/agent/execute"


def execute_cli(
    question_number: int,
    device_name: str,
    command: str,
) -> str:
    """Low-level client for the benchmark CLI server."""

    response = requests.post(
        SERVER_URL,
        json={
            "question_number": question_number,
            "device_name": device_name,
            "command": command,
        },
        timeout=30,
    )

    try:
        data = response.json()
    except ValueError:
        raise RuntimeError(
            f"Server returned non-JSON response: {response.text}"
        )

    if response.status_code != 200:
        raise RuntimeError(
            f"CLI error ({response.status_code}): {data}"
        )

    return data["result"]


@tool
def run_cli(
    question_number: int,
    device_name: str,
    command: str,
) -> str:
    """
    Execute a CLI command on a simulated network device.

    Useful Huawei commands:
    - display interface brief
    - display ip interface brief
    - display lldp neighbor brief
    - display arp
    - display ip routing-table
    - display current-configuration
    """

    return execute_cli(
        question_number,
        device_name,
        command,
    )