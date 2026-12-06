import base64
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).parent


def call(port, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{port}" + path, data, {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            raw = response.read().decode()
            return response.status, json.loads(raw) if response.headers.get_content_type() == "application/json" else raw
    except urllib.error.HTTPError as error:
        return error.code, json.load(error)


def test():
    processes = {}
    ports = {}
    sockets = []
    for name in ["store", "analyze", "gateway"]:
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        ports[name] = sock.getsockname()[1]
        sockets.append(sock)
    for sock in sockets:
        sock.close()
    with tempfile.TemporaryDirectory() as temp:
        def start(name):
            env = dict(os.environ, PORT=str(ports[name]), DATA_DIR=str(Path(temp) / name),
                       STORE_URL=f"http://127.0.0.1:{ports['store']}", ANALYZE_URL=f"http://127.0.0.1:{ports['analyze']}")
            process = subprocess.Popen([sys.executable, str(ROOT / (name + ".py"))], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            processes[name] = process
            for attempt in range(100):
                if process.poll() is not None:
                    raise RuntimeError(name + " failed to start")
                try:
                    if call(ports[name], "/health")[0] == 200:
                        return
                except OSError:
                    pass
                time.sleep(0.05)
            raise RuntimeError(name + " startup timed out")

        def stop(name):
            processes[name].terminate()
            processes[name].wait(timeout=5)

        def submit(content):
            return call(ports["gateway"], "/submissions", {"student": "Alice", "assignment_id": "hw-3", "filename": "main.cpp", "content_base64": base64.b64encode(content).decode()})

        try:
            for name in ports:
                start(name)
            gateway = ports["gateway"]
            status, data = submit(b"int main() {}")
            assert status == 201 and data["report"]["success"]
            sid = data["submission"]["submission_id"]
            aid = data["submission"]["artifact_id"]
            assert call(gateway, "/artifacts/" + aid)[1]["size"] == 13
            assert submit(b"")[1]["report"]["success"] is False
            assert submit(b"  ")[1]["report"]["success"] is False
            summary = call(gateway, "/assignments/hw-3/reports")[1]
            assert (summary["total"], summary["passed"], summary["failed"]) == (3, 1, 2)
            assert call(gateway, "/reports/" + sid)[0] == 200
            assert call(gateway, "/submissions/" + sid)[0] == 200
            assert "VyshBuild" in call(gateway, "/")[1]
            assert call(gateway, "/reports/missing")[0] == 404
            assert call(gateway, "/submissions", {})[0] == 400
            assert call(gateway, "/submissions", {"student":"A","assignment_id":"x","filename":"x","content_base64":"!!!"})[0] == 400
            stop("store")
            assert submit(b"x")[0] == 503
            start("store")
            stop("analyze")
            status, error = submit(b"saved")
            assert status == 503
            retry_id = error["submission"]["submission_id"]
            assert call(gateway, "/submissions/" + retry_id)[1]["status"] == "analysis_error"
            assert call(gateway, "/assignments/hw-3/reports")[0] == 503
            start("analyze")
            assert call(gateway, "/submissions/" + retry_id + "/retry", {})[1]["report"]["success"]
            assert call(gateway, "/submissions/" + retry_id + "/retry", {})[0] == 200
            for name in ports:
                stop(name)
            for name in ports:
                start(name)
            assert call(gateway, "/artifacts/" + aid)[0] == 200
            summary = call(gateway, "/assignments/hw-3/reports")[1]
            assert (summary["total"], summary["passed"], summary["failed"]) == (4, 2, 2)
            print("PASS: submission, reports, summary, artifacts, validation, outages, retry, restart and dashboard HTML")
        finally:
            for process in processes.values():
                if process.poll() is None:
                    process.terminate()
                    process.wait(timeout=5)


if __name__ == "__main__":
    test()
