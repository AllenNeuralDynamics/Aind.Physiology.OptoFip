import csv
import socket
import sys
import time

import pytest

from aind_physiology_optofip.bonsai_controller import BonsaiController
from aind_physiology_optofip.teensy_controller import TeensyError, TeensyLink
from test_teensy_parser import SCREENING_P

# ------------------------------------------------------------------ Teensy (loop:// = no hardware)


def test_teensy_logs_and_collects_params(tmp_path):
    csv_path = tmp_path / "behavior" / "TeensySerial.csv"
    seen = []
    with TeensyLink("loop://", csv_path=csv_path, on_line=lambda d, t: seen.append((d, t))) as link:
        link.send("p15000", expect_params=True)
        # loop:// echoes what we write; play the Teensy's reply into the same port
        link._ser.write(SCREENING_P.encode())
        block = link.wait_for_params(timeout=2)
    assert block["params"]["pulse_width"] == 15000
    rows = list(csv.DictReader(open(csv_path, encoding="utf-8")))
    assert rows[0]["direction"] == "tx" and rows[0]["line"] == "p15000"
    assert any(r["line"] == "del4: 50" for r in rows)
    assert ("tx", "p15000") in seen


def test_teensy_stop_ack(tmp_path):
    with TeensyLink("loop://", csv_path=tmp_path / "t.csv") as link:
        # loop:// echoes "s"; then play the sketch's acknowledgment
        import threading

        threading.Timer(0.2, lambda: link._ser.write(b"\r\nExperiment Manually Stopped_____________\r\n")).start()
        assert link.send_and_wait_for("s", "Experiment Manually Stopped", timeout=2)
        assert not link.send_and_wait_for("s", "never printed", timeout=0.3)


def test_teensy_times_out_without_params(tmp_path):
    with TeensyLink("loop://", csv_path=tmp_path / "t.csv") as link:
        link.send("n", expect_params=True)
        with pytest.raises(TeensyError):
            link.wait_for_params(timeout=0.5)


# ------------------------------------------------------------------ Bonsai (fake executable)

FAKE_BONSAI = """#!{python}
import sys, time
from pythonosc.dispatcher import Dispatcher
from pythonosc.osc_server import BlockingOSCUDPServer
print("args:", sys.argv[1:], flush=True)
port = {port}
if port:
    d = Dispatcher(); stop = []
    d.map("/stop", lambda *a: stop.append(1))
    srv = BlockingOSCUDPServer(("127.0.0.1", port), d); srv.timeout = 0.1
    while not stop:
        srv.handle_request()
    print("stopped by OSC", flush=True)
else:
    time.sleep(60)  # ignores OSC: must be terminated
"""


def _free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def _fake(tmp_path, port):
    exe = tmp_path / "Bonsai.exe"
    exe.write_text(FAKE_BONSAI.format(python=sys.executable, port=port))
    exe.chmod(0o755)
    wf = tmp_path / "main.bonsai"
    wf.write_text("<WorkflowBuilder/>")
    return exe, wf


@pytest.mark.skipif(sys.platform == "win32", reason="fake executable uses a shebang")
def test_bonsai_graceful_stop_via_osc(tmp_path):
    port = _free_port()
    exe, wf = _fake(tmp_path, port)
    log = tmp_path / "bonsai.log"
    b = BonsaiController(exe, wf, osc_port=port, log_path=log)
    b.start({"SessionPath": "D:/data/x"})
    time.sleep(1.0)
    assert b.running
    assert b.stop(wait_s=3) == 0
    assert b.graceful is True
    text = log.read_text()
    assert "-p:SessionPath=D:/data/x" in text and "--no-editor" in text and "stopped by OSC" in text


@pytest.mark.skipif(sys.platform == "win32", reason="fake executable uses a shebang")
def test_bonsai_terminated_when_osc_ignored(tmp_path):
    exe, wf = _fake(tmp_path, 0)
    b = BonsaiController(exe, wf, osc_port=_free_port())
    b.start()
    time.sleep(0.5)
    t0 = time.monotonic()
    b.stop(wait_s=0.5)
    assert not b.running and time.monotonic() - t0 < 3
    assert b.graceful is False
