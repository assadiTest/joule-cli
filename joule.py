#!/usr/bin/env python3

import argparse
import asyncio
import sys
import re
import warnings

from bleak import BleakScanner
from joule_ble import JouleClient
from joule_auth import load_auth
from joule_config import load_address
from joule_tui import run_monitor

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



def show_live_status(state, phase, remaining=None):
    """Render a live Joule monitoring screen."""

    import os

    os.system("clear")

    bath = state.bath_temp_c
    target = state.target_temp_c
    heater = state.heater_temp_c

    print("=" * 42)
    print("          JOULE LIVE MONITOR")
    print("=" * 42)

    print(f"\nPhase:                 {phase}")

    print(
        f"Water temperature:     "
        f"{bath:.1f} °C" if bath is not None
        else "Water temperature:     --"
    )

    print(
        f"Target temperature:    "
        f"{target:.1f} °C" if target is not None
        else "Target temperature:    --"
    )

    print(
        f"Heater temperature:    "
        f"{heater:.1f} °C" if heater is not None
        else "Heater temperature:    --"
    )

    print(
        f"Circulation pump:      "
        f"{state.motor_rpm} RPM" if state.motor_rpm is not None
        else "Circulation pump:      --"
    )

    if remaining is not None:
        hours, remainder = divmod(remaining, 3600)
        minutes, seconds = divmod(remainder, 60)

        print(
            f"\nCooking time remaining: "
            f"{hours:02d}:{minutes:02d}:{seconds:02d}"
        )

    print("\nPress Ctrl+C to interrupt.")
    print("=" * 42)


async def run_cooking_timer(client, duration_seconds):
    """Manage a software cooking timer for the original ChefSteps Joule."""

    print("\nWaiting for Joule to enter cooking mode...")
    print("The countdown starts when the device reports COOKING.")

    # Wait until the device actually enters the cooking state.
    while True:
        if not client.is_connected:
            raise RuntimeError("Bluetooth disconnected.")
    
        state = client.state
    
        step = getattr(
            state.program_step,
            "value",
            str(state.program_step)
        ).lower()
    
        if state.has_error:
            raise RuntimeError(
                f"Joule error: {state.error_state}"
            )
    
        show_live_status(
            state,
            phase="Preheating"
        )
    
        if step == "cooking":
            break
    
        await asyncio.sleep(1)

    loop = asyncio.get_running_loop()
    deadline = loop.time() + duration_seconds

    try:
        while True:
            if not client.is_connected:
                raise RuntimeError(
                    "Bluetooth disconnected during cooking. "
                    "Automatic stop could not be guaranteed!"
                )

            state = client.state

            if state.has_error:
                raise RuntimeError(
                    f"Joule reported an error: {state.error_state}"
                )

            remaining = max(0, int(deadline - loop.time()))

            hours, remainder = divmod(remaining, 3600)
            minutes, seconds = divmod(remainder, 60)

            show_live_status(
                state,
                phase="Cooking",
                remaining=remaining
            )

            if remaining <= 0:
                break

            await asyncio.sleep(min(1, remaining))

        print("\n\nCooking time completed!")
        print("Stopping Joule...")

        await client.stop_cook()

        print("Joule stopped successfully.")

    except asyncio.CancelledError:
        print("\nTimer interrupted. Attempting to stop Joule...")

        try:
            await asyncio.wait_for(client.stop_cook(), timeout=10)
            print("Joule stop command accepted.")
        except Exception as exc:
            print(f"WARNING: Could not stop Joule: {exc}")

        raise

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
                target_temp_c=args.temperature,
                cook_time_seconds=0
            )
            
            print("Start command accepted.")
            
            if args.tui:
                await run_monitor(
                    client,
                    duration_seconds=args.time
                )
            else:
                if args.time > 0:
                    await run_cooking_timer(client, args.time)
                else:
                    await asyncio.sleep(2)
                    show_status(client.state)
            
            print("Start command accepted.")
            
            # Launch the TUI using the existing Bluetooth connection.
            await run_monitor(
                client,
                duration_seconds=args.time
            )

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

def parse_duration(value):
    """Parse durations such as 90m, 2h, or 1h30m into seconds."""
    if not value:
        return 0

    pattern = r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?"
    match = re.fullmatch(pattern, value.strip().lower())

    if not match or not any(match.groups()):
        raise argparse.ArgumentTypeError(
            "Invalid duration. Examples: 90m, 2h, 1h30m"
        )

    hours, minutes, seconds = (
        int(part or 0) for part in match.groups()
    )

    total = hours * 3600 + minutes * 60 + seconds

    if total <= 0:
        raise argparse.ArgumentTypeError(
            "Duration must be greater than zero"
        )

    return total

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
    
    start.add_argument(
        "--time",
        type=parse_duration,
        default=0,
        help="Cooking duration (e.g. 90m, 2h, 1h30m)"
    )

    start.add_argument(
        "--tui",
        action="store_true",
        help="Use the interactive terminal dashboard"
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

