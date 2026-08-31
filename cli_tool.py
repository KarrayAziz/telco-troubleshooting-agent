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
    Execute a CLI command on a simulated network device for a benchmark question.

    Args:
        question_number: Benchmark question number.
        device_name: Name of the network device to inspect.
        command: Vendor-specific CLI command to execute.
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