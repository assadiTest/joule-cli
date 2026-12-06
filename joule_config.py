
import json
import os
from pathlib import Path


CONFIG_DIR = Path.home() / ".config" / "joule"
CONFIG_FILE = CONFIG_DIR / "config.json"
ENV_FILE = Path(__file__).resolve().parent / ".env"


def load_dotenv(path=ENV_FILE):
    """Load simple KEY=VALUE entries without overriding environment variables."""
    if not path.exists():
        return

    for line in path.read_text().splitlines():
        line = line.strip()

        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("\"'")

        if key:
            os.environ.setdefault(key, value)


def load_address(cli_address=None):
    """Resolve the Joule Bluetooth address."""

    if cli_address:
        return cli_address.strip()

    # Load .env without overwriting existing environment variables.
    load_dotenv()

    # Environment variable takes precedence.
    address = os.getenv("JOULE_ADDRESS")
    if address:
        return address.strip()

    # External JSON configuration.
    if CONFIG_FILE.exists():
        with CONFIG_FILE.open() as f:
            config = json.load(f)

        address = config.get("address")
        if address:
            return address.strip()

    raise RuntimeError(
        "Joule Bluetooth address not configured. "
        "Set JOULE_ADDRESS in .env or configure "
        f"{CONFIG_FILE}"
    )

