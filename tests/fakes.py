"""Fake Teensy (TCP server speaking the sketch's serial protocol) and fake Bonsai executable."""

import re
import socket
import sys
import threading
import time

TEMPLATE = """{key}\r
firmware_version: {fw}\r
{trial_line}\r
Received command {key} {pw_text}\r
\r
pulse_frequency: 20.0,\r
number_pulse_trains: {trials},\r
pulse_width: {pw},\r
pulse_train_duration: {duration:.2f},\r
fixed_pulse_train_interval: true,\r
pulse_train_interval: {interval:.2f},\r
baseline_duration: 120,\r
Signal Ch_Exc: 4095,\r
Isosbestic Ch_Exc: 4095,\r
OptoStim: 4095,\r
exposure_time: 15150,\r
del2: 1166,\r
del3: 300,\r
del4: 50\r
"""


class FakeTeensy:
    def __init__(self, firmware="1.3.0", stop_delay=0.3, complete_after=None):
        self.firmware = firmware
        self.stop_delay = stop_delay
        self.complete_after = complete_after  # seconds after a mode command to print "Protocol completed"
        self.received = []
        self.srv = socket.socket()
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(1)
        self.port = self.srv.getsockname()[1]
        self.url = f"socket://127.0.0.1:{self.port}"
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        conn, _ = self.srv.accept()
        conn.settimeout(0.3)
        buf = b""
        while True:
            try:
                chunk = conn.recv(100)
                if not chunk:
                    if buf:
                        self.received.append(buf.decode())
                    return
                buf += chunk
                continue
            except socket.timeout:
                pass
            except OSError:
                return
            if not buf:
                continue
            cmd, buf = buf.decode(), b""
            self.received.append(cmd)
            if cmd.startswith("s"):
                time.sleep(self.stop_delay)  # "finishing the current trial"
                conn.sendall(b"s\r\n\r\nExperiment Manually Stopped_____________\r\n")
                continue
            m = re.match(r"([a-z])(\d*)(?:,(\d+))?(?:,([\d.]+))?", cmd)
            key, pw, trials = m.group(1), int(m.group(2) or 0), int(m.group(3) or 0)
            duration = float(m.group(4) or 0) or 0.5
            conn.sendall(
                TEMPLATE.format(
                    key=key,
                    fw=self.firmware,
                    trial_line=f"Received trial number {trials}" if trials else "",
                    pw_text=f"with pulsewidth value {pw}" if pw else "without pulsewidth value",
                    trials=trials or 40,
                    pw=pw or 5000,
                    duration=duration,
                    interval=30 - duration,
                ).encode()
            )
            if self.complete_after is not None:
                threading.Timer(
                    self.complete_after, lambda: conn.sendall(b"\r\nProtocol completed\r\n")
                ).start()


FAKE_BONSAI = """#!{python}
import sys, time, pathlib
from pythonosc.dispatcher import Dispatcher
from pythonosc.osc_server import BlockingOSCUDPServer
props = dict(a[3:].split("=", 1) for a in sys.argv if a.startswith("-p:"))
print("args:", sys.argv[1:], flush=True)
root = pathlib.Path(props["RootPath"])
(root / "fib" / "Signal_.csv").write_text("fake")
d = Dispatcher(); stop = []
d.map("/stop", lambda *a: stop.append(1))
srv = BlockingOSCUDPServer(("127.0.0.1", {port}), d); srv.timeout = 0.1
while not stop:
    srv.handle_request()
print("stopped by OSC", flush=True)
"""


def free_udp_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def make_fake_bonsai(tmp_path, osc_port):
    exe = tmp_path / "Bonsai.exe"
    exe.write_text(FAKE_BONSAI.format(python=sys.executable, port=osc_port))
    exe.chmod(0o755)
    return exe
