"""Panel UI. All hardware and recording ownership lives in acquisition.ENGINE."""
from pathlib import Path

import numpy as np
import panel as pn
from bokeh.models import ColorBar, ColumnDataSource, LinearColorMapper, Range1d
from bokeh.palettes import Inferno256
from bokeh.plotting import figure

from .acquisition import ENGINE, RECORDINGS, sensor_ports
from .node import default_host, health

pn.extension(sizing_mode="stretch_width")


def make_plot(title, x_label, y_label, height=260):
    plot = figure(title=title, height=height, sizing_mode="stretch_width",
                  x_axis_label=x_label, y_axis_label=y_label,
                  tools="pan,wheel_zoom,box_zoom,reset,save", active_scroll="wheel_zoom",
                  background_fill_color="#101c2c", border_fill_color="#101c2c",
                  outline_line_color="#294052")
    plot.title.text_color = "#edf4f8"
    plot.axis.axis_label_text_color = "#c2d2df"
    plot.axis.major_label_text_color = "#a8bccb"
    plot.axis.axis_line_color = "#3a5268"
    plot.grid.grid_line_color = "#273a4e"
    plot.grid.grid_line_alpha = 0.45
    return plot


class Dashboard:
    def __init__(self, engine=ENGINE):
        self.engine = engine
        self.ui_error = ""
        self.message = pn.pane.Alert("Select the sensor and connect to begin.", alert_type="info")
        self.connection = pn.widgets.RadioButtonGroup(name="Connection", options=["Wi-Fi", "USB"], value="Wi-Fi")
        self.host = pn.widgets.TextInput(name="Node address", value=default_host())
        self.check_node = pn.widgets.Button(name="Check node status")
        self.node_info = pn.pane.Markdown("OTA: use the **Firmware: upload OTA** VS Code task.", styles={"font-size": "12px"})
        self.source = pn.widgets.Select(name="USB sensor", options=sensor_ports())
        self.scan = pn.widgets.Button(name="Refresh ports", button_type="default")
        self.connect = pn.widgets.Button(name="Connect", button_type="primary")
        self.disconnect = pn.widgets.Button(name="Disconnect / stop replay", disabled=True)
        self.record = pn.widgets.Button(name="Start recording", button_type="success", disabled=True)
        self.record_note = pn.pane.Markdown("Recordings are saved locally in `recordings/`.", styles={"font-size": "12px"})
        self.replay_file = pn.widgets.Select(name="Saved recording", options=self.recordings())
        self.refresh_files = pn.widgets.Button(name="Refresh recordings")
        self.speed = pn.widgets.Select(name="Replay speed", options={"Real time": 1, "5×": 5, "20×": 20})
        self.play = pn.widgets.Button(name="Replay recording")
        self.window = pn.widgets.Select(name="FFT window", options={f"{n} seconds": n for n in (10, 30, 60, 120, 300)}, value=60)
        self.trace_seconds = pn.widgets.Select(name="Pressure history", options={"30 seconds": 30, "1 minute": 60, "5 minutes": 300}, value=60)
        self.band = pn.widgets.RangeSlider(name="Frequency range (Hz)", start=0.02, end=25, step=0.01, value=(0.02, 20))
        self.low_band = pn.widgets.Button(name="Microbaroms · 0.02–2 Hz")
        self.wide_band = pn.widgets.Button(name="Broadband · 0.02–20 Hz")
        self.colours = pn.widgets.RangeSlider(name="Waterfall colour range (dB)", start=-160, end=20, step=1, value=(-100, -30))
        self.water_history = pn.widgets.Select(name="Waterfall history", options={"2 minutes": 120, "5 minutes": 300, "10 minutes": 600}, value=300)
        self.metrics = [pn.pane.Markdown("", styles={"background": "#142536", "padding": "12px 18px", "border-radius": "8px"}) for _ in range(4)]
        self.spectral_note = pn.pane.Markdown("Waiting for waveform data.")
        self.diagnostics = pn.pane.Markdown("")
        self.trace_source = ColumnDataSource(dict(t=[], pressure=[]))
        self.spectrum_source = ColumnDataSource(dict(f=[], density=[]))
        self.image_source = ColumnDataSource(dict(image=[np.full((1, 1), np.nan)], x=[0], y=[-300], dw=[20], dh=[300]))
        self.trace_plot = make_plot("Pressure waveform", "Seconds before newest sample", "Differential pressure (Pa)")
        self.trace_plot.x_range = Range1d(-60, 0)
        self.trace_plot.line("t", "pressure", source=self.trace_source, color="#2dd4bf", line_width=1.5)
        self.spectrum_plot = make_plot("Latest spectrum", "Frequency (Hz)", "PSD (dB re 1 Pa²/Hz)")
        self.spectrum_plot.x_range = Range1d(0.02, 20)
        self.spectrum_plot.y_range = Range1d(-120, 0)
        self.spectrum_plot.line("f", "density", source=self.spectrum_source, color="#fbbf24", line_width=1.5)
        self.water_plot = make_plot("Pressure waterfall", "Frequency (Hz)", "Seconds before newest data", height=390)
        self.water_plot.x_range = Range1d(0.02, 20)
        self.water_plot.y_range = Range1d(-300, 0)
        self.mapper = LinearColorMapper(palette=Inferno256, low=-100, high=-30, nan_color="#101c2c")
        self.water_plot.image(image="image", x="x", y="y", dw="dw", dh="dh", source=self.image_source, color_mapper=self.mapper)
        self.water_plot.add_layout(ColorBar(color_mapper=self.mapper, title="dB re 1 Pa²/Hz",
                                           background_fill_color="#101c2c", major_label_text_color="#c2d2df",
                                           title_text_color="#c2d2df"), "right")
        self.scan.on_click(lambda _: self.refresh_ports())
        self.connect.on_click(lambda _: self.action(self.connect_source))
        self.check_node.on_click(lambda _: self.action(self.check_status))
        self.connection.param.watch(lambda _: self.refresh(), "value")
        self.disconnect.on_click(lambda _: self.action(self.engine.stop))
        self.record.on_click(lambda _: self.action(self.toggle_record))
        self.refresh_files.on_click(lambda _: self.refresh_recordings())
        self.play.on_click(lambda _: self.action(lambda: self.engine.replay(self.replay_file.value, self.speed.value)))
        self.window.param.watch(lambda event: self.action(lambda: self.engine.set_window(event.new)), "value")
        self.low_band.on_click(lambda _: setattr(self.band, "value", (0.02, 2)))
        self.wide_band.on_click(lambda _: setattr(self.band, "value", (0.02, 20)))
        for widget in (self.band, self.colours, self.trace_seconds, self.water_history):
            widget.param.watch(lambda _: self.refresh(), "value")
        self.callback = pn.state.add_periodic_callback(self.refresh, period=1000)
        pn.state.on_session_destroyed(lambda _: self.callback.stop())
        self.refresh()

    @staticmethod
    def recordings():
        return {p.name: str(p) for p in sorted(RECORDINGS.glob("*.infr"), reverse=True)}

    def refresh_ports(self):
        self.source.options = sensor_ports()

    def refresh_recordings(self):
        self.replay_file.options = self.recordings()

    def connect_source(self):
        if self.connection.value == "Wi-Fi":
            self.engine.connect_network(self.host.value)
        else:
            self.engine.connect(self.source.value)

    def check_status(self):
        status = health(self.host.value.strip())
        with self.engine.lock:
            self.engine.node_status = status

    def action(self, function):
        self.ui_error = ""
        try:
            function()
        except Exception as exc:
            self.ui_error = str(exc)
            self.message.object = str(exc)
            self.message.alert_type = "danger"
            return
        self.refresh()

    def toggle_record(self):
        if self.engine.recording:
            self.engine.stop_recording()
            self.refresh_recordings()
        else:
            self.engine.start_recording()

    def refresh(self):
        low, high = self.band.value
        if high <= low:
            self.message.object = "Choose a frequency range with different lower and upper limits."
            self.message.alert_type = "warning"
            return
        state = self.engine.snapshot(self.trace_seconds.value, low, high, self.water_history.value)
        # Connection belongs to the server: opening another tab must not open USB again.
        if state["active"] and state["mode"] == "live":
            if self.connection.value != state["transport"]:
                self.connection.value = state["transport"]
            if state["transport"] == "Wi-Fi":
                self.host.value = state["source"].rsplit(":", 1)[0]
        wireless = self.connection.value == "Wi-Fi"
        self.source.visible = self.scan.visible = not wireless
        self.host.visible = self.check_node.visible = wireless
        self.host.disabled = self.connection.disabled = state["active"]
        self.connect.disabled = state["active"] or not (self.host.value.strip() if wireless else self.source.value)
        self.source.disabled = state["active"]
        self.disconnect.disabled = not state["active"]
        self.play.disabled = state["active"] or not self.replay_file.value
        self.record.disabled = state["mode"] != "live" or not state["active"]
        self.record.name = "Stop recording" if state["recording"] else "Start recording"
        node = state["node_status"]
        if node:
            self.node_info.object = (f"**Node:** {node.get('hostname', '—')} · {node.get('ip', '—')}  \n"
                                    f"**Firmware:** {node.get('firmware', '—')} · {node.get('build', '—')}  \n"
                                    f"**Connection RSSI:** {node.get('rssi_dbm', '—')} dBm · **Partition:** {node.get('partition', '—')}  \n"
                                    "Update with the **Firmware: upload OTA** VS Code task. Streaming reconnects after reboot.")
        if self.window.value != state["window"]:
            self.window.value = state["window"]
        notice = f" — {state['notice']}" if state["notice"] else ""
        self.message.object = state["status"] + notice
        self.message.alert_type = "success" if state["active"] and state["age"] is not None and state["age"] < 3 else "info"
        if "error" in state["status"].lower() or "failed" in notice.lower():
            self.message.alert_type = "danger"
        if self.ui_error:
            self.message.object = self.ui_error
            self.message.alert_type = "danger"
        pressure = state["trace_p"]
        recent = pressure[-100:]
        mean = np.nanmean(recent) if np.any(np.isfinite(recent)) else None
        temp = state["temperature"]
        metrics = [
            ("LATEST MEAN PRESSURE", f"{mean:+.4f} Pa" if mean is not None else "—"),
            ("SENSOR TEMPERATURE", f"{temp:.2f} °C" if temp is not None else "—"),
            ("SAMPLES RECEIVED", f"{state['samples']:,}"),
            ("INVALID / MISSING BLOCKS", f"{state['invalid']:,} / {state['sequence_gaps']:,}"),
        ]
        for pane, (label, value) in zip(self.metrics, metrics):
            pane.object = f"<small>{label}</small><br><span style='font-size:25px;font-weight:600'>{value}</span>"
        self.trace_source.data = dict(t=state["trace_t"], pressure=pressure)
        self.trace_plot.x_range.start = -self.trace_seconds.value
        self.spectrum_source.data = dict(f=state["frequency"], density=state["spectrum"])
        for plot in (self.spectrum_plot, self.water_plot):
            plot.x_range.start, plot.x_range.end = low, high
        frequency = state["water_frequency"]
        if len(frequency):
            df = 1 / state["window"]
            self.image_source.data = dict(image=[state["waterfall"]], x=[frequency[0] - df / 2],
                                          y=[-self.water_history.value], dw=[len(frequency) * df], dh=[self.water_history.value])
        else:
            self.image_source.data = dict(image=[np.full((1, 1), np.nan)], x=[low], y=[-self.water_history.value], dw=[high-low], dh=[self.water_history.value])
        self.water_plot.y_range.start = -self.water_history.value
        self.mapper.low, self.mapper.high = self.colours.value
        if state["ready"]:
            self.spectral_note.object = f"**Spectrum ready** · {state['window']} s Hann window · {1/state['window']:.4f} Hz bin spacing · one-second updates"
        else:
            self.spectral_note.object = f"**Collecting a continuous FFT window: {state['filled']} / {state['window']} seconds.** Gaps and invalid samples restart this wait."
        self.spectral_note.object += "  \nPSD is referenced to 1 Pa²/Hz. Time is device uptime; the cavity response is not corrected."
        if state["recording_path"]:
            self.record_note.object = f"{'● Recording' if state['recording'] else 'Last recording'}: `{Path(state['recording_path']).name}`  \n{state['recording_blocks']:,} waveform blocks saved."
        block_dt = state["block_dt"]
        sample_dt = state["sample_dt"]
        cadence = f"{min(block_dt):.3f}–{max(block_dt):.3f} ms" if block_dt else "—"
        sample_cadence = f"{min(x[0] for x in sample_dt):.3f}–{max(x[1] for x in sample_dt):.3f} ms" if sample_dt else "—"
        self.diagnostics.object = (
            f"**Source:** {state['source'] or 'None'} · **Sequence:** {state['sequence']} · **Boot:** {state['boot']}  \n"
            f"**Sensor CRC errors:** {state['crc_errors']} · **I²C errors:** {state['bus_errors']} · "
            f"**Timing flags:** {state['timing_errors']} · **Transport rejects:** {state['bad_frames']}  \n"
            f"**Device queue drops (this boot):** {state['dropped']} · **Session changes:** {state['restarts']}  \n"
            f"**Transport:** {state['transport']} · **Network reconnections:** {state['reconnections']}  \n"
            f"**Block intervals:** {cadence} · **Sample intervals:** {sample_cadence}"
        )

    def view(self):
        sidebar = [pn.pane.Markdown("### Sensor connection"), self.connection, self.host,
                   self.source, self.scan, self.check_node, self.node_info,
                   self.connect, self.disconnect, self.record, self.record_note,
                   pn.layout.Divider(), pn.pane.Markdown("### Replay a recording"),
                   self.replay_file, self.refresh_files, self.speed, self.play,
                   pn.layout.Divider(), pn.pane.Markdown("### Analysis controls"),
                   self.window, self.trace_seconds, self.band, self.low_band, self.wide_band,
                   self.colours, self.water_history,
                   pn.pane.Markdown("Acquisition and recording continue if this browser tab closes. Use **Disconnect** to release the sensor. OTA pauses sampling and creates a visible gap.", styles={"font-size": "12px"})]
        return pn.template.FastListTemplate(
            title="Infrasound · bench", sidebar=sidebar, sidebar_width=340,
            main=[self.message, pn.Row(*self.metrics),
                  pn.Row(pn.pane.Bokeh(self.trace_plot), pn.pane.Bokeh(self.spectrum_plot)),
                  self.spectral_note, pn.pane.Bokeh(self.water_plot),
                  pn.Card(self.diagnostics, title="Acquisition diagnostics", collapsed=False)],
            theme="dark", accent_base_color="#14b8a6", header_background="#102b39",
            main_max_width="1700px", raw_css=[".bk-header {box-shadow:none !important;}"])


def create_app():
    return Dashboard().view()
