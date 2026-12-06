import json
import os
import base64
from pathlib import Path
from joule_ble import JouleAuthData

AUTH_FILE = Path.home() / ".config" / "joule" / "auth.json"

def save_auth(auth):
    AUTH_FILE.parent.mkdir(parents=True, exist_ok=True)

    data = {
        "secret_key": base64.b64encode(
            auth.secret_key
        ).decode("ascii"),
        "token": auth.token,
    }

    fd = os.open(
        AUTH_FILE,
        os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
        0o600,
    )

    with os.fdopen(fd, "w") as f:
        json.dump(data, f)

    os.chmod(AUTH_FILE, 0o600)
    print("Credentials saved successfully.")

def load_auth():
    if not AUTH_FILE.exists():
        return None

    with AUTH_FILE.open() as f:
        data = json.load(f)

    key = base64.b64decode(data["secret_key"])

    return JouleAuthData(
        secret_key=key,
        token=data.get("token"),
    )

