import requests
from langchain_core.tools import tool

SERVER_URL = "http://127.0.0.1:7860/api/agent/execute"
_CLI_CALLS = 0


def reset_cli_call_count() -> None:
    global _CLI_CALLS
    _CLI_CALLS = 0


def get_cli_call_count() -> int:
    return _CLI_CALLS


class CLIExecutionError(RuntimeError):
    """A structured benchmark CLI failure."""

    def __init__(
        self,
        status_code: int,
        payload: object,
        *,
        question_number: int,
        device_name: str,
        command: str,
    ) -> None:
        super().__init__(f"CLI error ({status_code}): {payload}")
        self.status_code = status_code
        self.payload = payload
        self.question_number = question_number
        self.device_name = device_name
        self.command = command


def execute_cli(
    question_number: int,
    device_name: str,
    command: str,
) -> str:
    """Low-level client for the benchmark CLI server."""

    global _CLI_CALLS
    _CLI_CALLS += 1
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
        raise CLIExecutionError(
            response.status_code,
            data,
            question_number=question_number,
            device_name=device_name,
            command=command,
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

    try:
        return execute_cli(
            question_number,
            device_name,
            command,
        )
    except CLIExecutionError as exc:
        return (
            f"CLI_ERROR status={exc.status_code} "
            f"device={device_name} command={command!r} "
            f"payload={exc.payload}"
        )
