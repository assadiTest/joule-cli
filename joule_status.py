
import asyncio
from bleak import BleakScanner
from joule_ble import JouleClient
from joule_auth import load_auth

ADDRESS = "<BT_MAC>"

async def main():
    auth = load_auth()

    if not auth:
        print("No saved credentials!")
        return

    device = await BleakScanner.find_device_by_address(
        ADDRESS, timeout=20
    )

    if not device:
        print("Joule not found")
        return

    client = JouleClient(device, auth_data=auth)

    def updated(state):
        print(
            f"Water: {state.bath_temp_c} °C | "
            f"Target: {state.target_temp_c} °C | "
            f"Status: {state.program_step}"
        )

    client.register_callback(updated)

    try:
        print("Connecting using saved credentials...")
        await client.connect()

        print("Connected! Listening for 30 seconds...")
        await asyncio.sleep(30)

    finally:
        if client.is_connected:
            await client.disconnect()

asyncio.run(main())

