#!/usr/bin/env python3

import argparse
import asyncio
import sys
import warnings

from bleak import BleakScanner
from joule_ble import JouleClient
from joule_auth import load_auth
from joule_config import load_address

warnings.filterwarnings(
    "ignore",
    message="Using default MTU value.*",
    category=UserWarning,
    module=r"bleak\.backends\.bluezdbus\.client"
)

def show_status(state):
    step = state.program_step
    if hasattr(step, "value"):
        step = step.value

    water = (
        f"{state.bath_temp_c:.2f} °C"
        if state.bath_temp_c is not None
        else "Unavailable"
    )

    target = (
        f"{state.target_temp_c:.2f} °C"
        if state.target_temp_c is not None
        else "None"
    )

    print(f"Water temperature: {water}")
    print(f"Target temperature: {target}")
    print(f"Program state:     {step}")
    print(f"Low water:         {state.low_water}")


async def run_command(args):
    auth = load_auth()

    if not auth or not auth.secret_key:
        print("No saved credentials. Run joule_pair.py first.")
        return 1

    try:
        address = load_address(args.address)
    except (RuntimeError, ValueError, OSError) as exc:
        print(f"Configuration error: {exc}")
        return 1
    
    print(f"Searching for Joule at {address}...")
    
    device = await BleakScanner.find_device_by_address(
        address, timeout=20
    )

    if device is None:
        print("Joule not found.")
        return 1

    client = JouleClient(device, auth_data=auth)

    try:
        print("Connecting...")
        await client.connect()

        # Wait for the first telemetry messages.
        await asyncio.sleep(3)

        state = client.state

        if args.command != "stop" and state.bath_temp_c is None:
            print("No temperature telemetry received.")
            print("Aborting command for safety.")
            return 1

        if args.command == "status":
            show_status(state)

        elif args.command == "start":
            print("\nCurrent Joule status:")
            show_status(state)

            print(
                f"\nYou are about to start heating "
                f"to {args.temperature:.1f} °C."
            )

            answer = await asyncio.to_thread(
                input, "Type START to confirm: "
            )

            if answer != "START":
                print("Cancelled.")
                return 0

            await client.start_cook(
                target_temp_c=args.temperature
            )

            print("Start command accepted.")
            await asyncio.sleep(2)
            show_status(client.state)

        elif args.command == "temperature":
            step = state.program_step
            if hasattr(step, "value"):
                step = step.value

            if str(step).lower() == "idle":
                print("Joule is idle. Use 'joule start' instead.")
                return 1

            print(f"Changing target to {args.temperature:.1f} °C")

            await client.set_temperature(args.temperature)

            print("Temperature update accepted.")
            await asyncio.sleep(2)
            show_status(client.state)

        elif args.command == "stop":
            print("\nCurrent Joule status:")
            show_status(state)

            answer = await asyncio.to_thread(
                input, "\nType STOP to stop heating and circulation: "
            )

            if answer != "STOP":
                print("Cancelled.")
                return 0

            await client.stop_cook()
            print("Stop command accepted.")
            show_status(client.state)

        return 0

    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}")
        return 1

    finally:
        if client.is_connected:
            await client.disconnect()


def main():
    parser = argparse.ArgumentParser(
        prog="joule",
        description="Local Bluetooth controller for ChefSteps Joule"
    )
    
    # Global Bluetooth address override
    parser.add_argument(
        "--address",
        help="Joule Bluetooth MAC address (overrides .env/config)"
    )
    
    sub = parser.add_subparsers(
        dest="command",
        required=True
    )
    
    sub.add_parser("status", help="Show current Joule status")
    
    start = sub.add_parser("start", help="Start heating")
    start.add_argument(
        "--temperature",
        type=float,
        required=True,
        help="Target temperature in Celsius"
    )
    
    temperature = sub.add_parser(
        "temperature",
        help="Change temperature while cooking"
    )
    temperature.add_argument(
        "temperature",
        type=float,
        help="New target temperature in Celsius"
    )
    
    sub.add_parser("stop", help="Stop heating and circulation")
    
    args = parser.parse_args()
    
    try:
        return asyncio.run(run_command(args))
    except KeyboardInterrupt:
        print("\nInterrupted.")
        return 130


if __name__ == "__main__":
    sys.exit(main())

