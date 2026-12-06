
import time
from collections import deque

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Grid, Vertical
from textual.widgets import Footer, Header, Static
from textual_plotext import PlotextPlot


class JouleMonitor(App):
    """Live terminal monitor for an Original ChefSteps Joule."""

    TITLE = "Joule Controller"
    SUB_TITLE = "Live cooking monitor"

    CSS = """
    Screen {
        layout: vertical;
    }
    
    #status {
        height: 1;
        margin: 0 1;
    }
    
    #stats {
        height: 5;
        margin: 0 1;
    }
    
    #temperature_plot {
        height: 1fr;
        min-height: 10;
    }
    """
    BINDINGS = [
        Binding("s", "stop_cooking", "Stop Joule"),
        Binding("q", "stop_cooking", "Stop & quit"),
    ]

    def __init__(self, client, duration_seconds=0):
        super().__init__()

        self.client = client
        self.duration_seconds = duration_seconds

        self.deadline = None
        self.cooking_started = False
        self.stopping = False

        # Store up to 60 minutes of temperature history.
        self.history = deque(maxlen=3600)

    def compose(self) -> ComposeResult:
        yield Static("JOULE | Connecting...", id="status")
        yield Static("Waiting for telemetry...", id="stats")
        yield PlotextPlot(id="temperature_plot")

        yield Vertical(
            PlotextPlot(id="temperature_plot"),
        )

        yield Footer()

    def on_mount(self) -> None:
        self.set_interval(1, self.refresh_dashboard)

    def refresh_dashboard(self):
        state = self.client.state
        print(repr(self.client.state)) 
        step = getattr(
            state.program_step,
            "value",
            str(state.program_step)
        ).lower()
    
        connected = self.client.is_connected
    
        if not connected:
            status = "DISCONNECTED"
        elif state.has_error:
            status = f"ERROR: {state.error_state}"
        else:
            status = step.upper()
    
        self.query_one("#status", Static).update(
            f"JOULE | {status}"
        )
    
        def temp(value):
            return f"{value:.1f}°C" if value is not None else "--"
    
        pump = (
            f"{state.motor_rpm} RPM"
            if state.motor_rpm is not None else "--"
        )
    
        eta = self.calculate_eta(state) if step == "pre_heating" else "--"
    
        if self.deadline is not None:
            remaining = max(
                0,
                int(self.deadline - time.monotonic())
            )
            timer = self.format_duration(remaining)
        elif self.duration_seconds == 0:
            timer = "Unlimited"
        else:
            timer = "Waiting"
    
        stats = (
            f"Water: {temp(state.bath_temp_c)}"
            f"    Target: {temp(state.target_temp_c)}"
            f"    Heater: {temp(state.heater_temp_c)}\n"
            f"Pump: {pump}"
            f"    ETA: {eta}"
            f"    Timer: {timer}"
        )
    
        self.query_one("#stats", Static).update(stats)
    
        self.update_history(state)
        self.update_graph(state)
    
        if (
            connected
            and not state.has_error
            and step == "cooking"
            and not self.cooking_started
            and self.duration_seconds > 0
        ):
            self.cooking_started = True
            self.deadline = time.monotonic() + self.duration_seconds
    
        if (
            self.deadline is not None
            and self.deadline <= time.monotonic()
            and not self.stopping
        ):
            self.run_worker(self.stop_joule())
    
    @staticmethod
    def format_temp(value):
        if value is None:
            return "--"

        return f"{value:.2f} °C"

    @staticmethod
    def format_duration(seconds):
        hours, remainder = divmod(seconds, 3600)
        minutes, seconds = divmod(remainder, 60)

        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"

    def update_history(self, state):
        if state.bath_temp_c is None:
            return

        timestamp = state.last_updated

        if self.history and timestamp <= self.history[-1][0]:
            return

        self.history.append(
            (timestamp, state.bath_temp_c)
        )

    def calculate_eta(self, state):
        if state.bath_temp_c is None or state.target_temp_c is None:
            return "Waiting for data..."

        difference = state.target_temp_c - state.bath_temp_c

        if difference <= 0:
            return "Target reached"

        if len(self.history) < 3:
            return "Calculating..."

        now = self.history[-1][0]

        recent = [
            sample for sample in self.history
            if now - sample[0] <= 300
        ]

        if len(recent) < 3:
            return "Calculating..."

        elapsed = recent[-1][0] - recent[0][0]

        if elapsed < 30:
            return "Calculating..."

        rate = (
            recent[-1][1] - recent[0][1]
        ) / (elapsed / 60)

        if rate <= 0.02:
            return "Heating rate unavailable"

        minutes = difference / rate

        if minutes > 24 * 60:
            return "ETA unavailable"

        return f"~{self.format_duration(int(minutes * 60))}"

    
    def update_graph(self, state):
        if not self.history:
            return
    
        plot = self.query_one("#temperature_plot")
        plt = plot.plt
    
        timestamps = [sample[0] for sample in self.history]
        temperatures = [round(sample[1], 2) for sample in self.history]
    
        start = timestamps[0]
    
        # Numeric seconds internally; avoids Plotext date parsing.
        x = [
            int(timestamp - start)
            for timestamp in timestamps
        ]
    
        plt.clear_data()
    
        plt.plot(
            x,
            temperatures,
            label="Water",
            marker="braille"
        )

        max_time = max(x) if x else 0

        tick_count = min(6, max_time + 1)
        
        if tick_count > 1:
            ticks = [
                int(i * max_time / (tick_count - 1))
                for i in range(tick_count)
            ]
        
            labels = [
                self.format_duration(tick)
                for tick in ticks
            ]
        
            plt.xticks(ticks, labels)
        else:
            plt.xticks([0], ["00:00:00"])
    
        if state.target_temp_c is not None:
            plt.plot(
                x,
                [round(state.target_temp_c, 2)] * len(x),
                label="Target",
                marker="braille"
            )
    
        plt.title("Joule water temperature")
        plt.xlabel("Elapsed time")
        plt.ylabel("Temperature °C")
    
        plot.refresh()
    

    async def action_stop_cooking(self) -> None:
        await self.stop_joule()

    async def stop_joule(self) -> None:
        if self.stopping:
            return

        self.stopping = True

        self.query_one("#status", Static).update(
            "[bold yellow]STOPPING JOULE...[/]"
        )

        if not self.client.is_connected:
            self.query_one("#status", Static).update(
                "[bold red]STOP FAILED: BLUETOOTH DISCONNECTED[/]"
            )
            self.stopping = False
            return

        try:
            await self.client.stop_cook()

            self.query_one("#status", Static).update(
                "[bold green]JOULE STOPPED SUCCESSFULLY[/]"
            )

            self.exit()

        except Exception as exc:
            self.query_one("#status", Static).update(
                f"[bold red]STOP FAILED: {exc}[/]"
            )
            self.stopping = False


async def run_monitor(client, duration_seconds=0):
    """Launch the TUI using an existing Bluetooth connection."""

    app = JouleMonitor(client, duration_seconds)
    await app.run_async()

