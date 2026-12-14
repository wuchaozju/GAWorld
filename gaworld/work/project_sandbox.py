"""Run an immutable acceptance suite in a disposable, offline Python container."""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import threading
import uuid
from pathlib import Path

from gaworld.work.resident_project import validate_files

IMAGE = "python:3.12-slim"
TIMEOUT = 30
# Python isolated mode prevents a starter file shadowing the test runner at startup.
# Return a count as well as an exit status: empty discovery and an early exit are not passes.
_RUNNER = """
import json, sys, unittest
from pathlib import Path
for relative, content in json.loads(Path('/input/files.json').read_text()).items():
    dest = Path(relative)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(content, encoding='utf-8')
sys.path.append('/tmp/project')
suite = unittest.defaultTestLoader.discover('/input/tests', pattern='test_*.py')
result = unittest.TextTestRunner(verbosity=2).run(suite)
print('GAWORLD_TESTS', result.testsRun, len(result.skipped), flush=True)
sys.exit(0 if result.wasSuccessful() and result.testsRun > len(result.skipped) else 1)
"""
_COMMAND = """
set -eu
mkdir /tmp/project
cd /tmp/project
code=0
timeout -k 1s "$2" python -IB -c "$1" >/tmp/result 2>&1 || code=$?
if [ "$code" -eq 124 ] || [ "$code" -eq 137 ]; then echo "Test timeout or resource limit ($2)"; fi
tail -c 12000 /tmp/result
exit "$code"
"""


def require_runtime():
    try:
        result = subprocess.run(["docker", "image", "inspect", IMAGE], capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError("请启动 Docker / Start Docker to run project tests") from exc
    if result.returncode:
        raise RuntimeError(f"请启动 Docker 并准备镜像 / Start Docker and run: docker pull {IMAGE}")


def run_tests(files, tests):
    files = validate_files(files)
    tests = validate_files(tests)
    name = "gaworld-project-" + uuid.uuid4().hex
    with tempfile.TemporaryDirectory(prefix="gaworld-project-") as folder:
        root = Path(folder) / "input"
        root.mkdir()
        manifest = root / "files.json"
        manifest.write_text(json.dumps(files, ensure_ascii=False), encoding="utf-8")
        manifest.chmod(0o644)
        suite = root / "tests"
        suite.mkdir()
        for relative, content in tests.items():
            dest = suite / relative
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content, encoding="utf-8")
            dest.chmod(0o644)
        # Python 3.12 discovery skips nested test directories without package markers.
        # Add markers only to the disposable harness, keeping the uploaded suite intact.
        for test in suite.rglob("test_*.py"):
            for directory in test.parents:
                if directory == suite:
                    break
                marker = directory / "__init__.py"
                if not marker.exists():
                    marker.touch()
                    marker.chmod(0o644)
        # A host umask of 077 must not hide the read-only inputs from the container UID.
        for directory, _, _ in os.walk(root):
            Path(directory).chmod(0o755)
        args = [
            "docker",
            "run",
            "--rm",
            "--name",
            name,
            "--pull=never",
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--user=65534:65534",
            "--memory=192m",
            "--memory-swap=192m",
            "--cpus=1",
            "--pids-limit=32",
            "--ulimit",
            "fsize=1048576:1048576",
            "--log-driver=none",
            "--tmpfs",
            "/tmp:rw,nosuid,nodev,size=24m,mode=1777",
            "--mount",
            f"type=bind,src={root},dst=/input,readonly",
            "--entrypoint",
            "/bin/sh",
            IMAGE,
            "-c",
            _COMMAND,
            "project-tests",
            _RUNNER,
            str(TIMEOUT) + "s",
        ]
        try:
            # Limit host memory even if a test opens the container's stdout directly.
            with subprocess.Popen(
                args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL
            ) as proc:
                timeout = threading.Event()

                def expire():
                    timeout.set()
                    proc.kill()

                timer = threading.Timer(TIMEOUT, expire)
                timer.start()
                tail = bytearray()
                try:
                    assert proc.stdout is not None
                    for chunk in iter(lambda: proc.stdout.read(16384), b""):
                        tail.extend(chunk)
                        del tail[:-16384]
                    code = proc.wait()
                finally:
                    timer.cancel()
                    timer.join()
                if timeout.is_set():
                    return {"passed": False, "exit_code": None, "log": f"Test timeout ({TIMEOUT}s)"}
        finally:
            # Killing the CLI alone on timeout would leave the container executing.
            subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=10)
    output = tail.decode("utf-8", errors="replace").strip()
    if code in {125, 126, 127}:
        raise RuntimeError("Docker: " + output[-1600:])
    count = re.search(r"^GAWORLD_TESTS (\d+) (\d+)\Z", output, re.M)
    passed = code == 0 and count is not None and int(count[1]) > int(count[2])
    return {"passed": passed, "exit_code": code, "log": output[-12000:]}
