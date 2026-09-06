import ast
from pathlib import Path


DEFAULT_SERVER_PATH = Path("../Track B/server.py")


def load_device_inventory(path: Path = DEFAULT_SERVER_PATH) -> list[str]:
    """Load queryable device names from benchmark server metadata."""

    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if not any(
            isinstance(target, ast.Name)
            and target.id == "DEVICE_VENDOR_MAP"
            for target in node.targets
        ):
            continue
        mapping = ast.literal_eval(node.value)
        return list(mapping)
    raise ValueError("DEVICE_VENDOR_MAP not found in benchmark server")
