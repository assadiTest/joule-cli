
import asyncio
from bleak import BleakScanner
from joule_ble import JouleClient
from joule_auth import save_auth

ADDRESS = "<BT_MAC>"

async def main():
    device = await BleakScanner.find_device_by_address(
        ADDRESS, timeout=20
    )

    if device is None:
        print("Joule not found")
        return

    client = JouleClient(device)

    def updated(state):
        print(
            f"Water: {state.bath_temp_c} °C | "
            f"Target: {state.target_temp_c} °C | "
            f"Status: {state.program_step}"
        )

    client.register_callback(updated)

    try:
        print("Connecting...")
        await client.connect(auto_start_feed=False)
        print("Connected!")

        print("\nStarting first-time pairing.")
        print("Watch the Joule LED.")
        print("If it requests confirmation, press the top button.")

        auth = await client.pair_or_authenticate(timeout=45)

        print("\nPAIRING SUCCESSFUL!")
        print("Secret key received:", bool(auth.secret_key or auth.secret))

        save_auth(auth)

        print("\nStarting temperature feed...")
        await client._start_live_feed()

        print("Listening for updates for 60 seconds...")
        await asyncio.sleep(60)

    except Exception as exc:
        print(f"\nERROR: {type(exc).__name__}: {exc}")

    finally:
        if client.is_connected:
            await client.disconnect()

        print("Disconnected.")

asyncio.run(main())

