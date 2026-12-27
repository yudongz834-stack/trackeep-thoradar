# trackeep-memory-mib=512 processes=4
"""Local offline checks for both dual-source modules. No fetch, model or release."""
from contextlib import ExitStack, redirect_stdout, redirect_stderr
from hashlib import sha256
from importlib.util import find_spec
from io import StringIO
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SUITES = {"test_dualsource": 24, "test_thoradar_dualsource": 14}
MODULES = ("dualsource", "thoradar_dualsource", *SUITES)
CASES = "data/regression/cases.json"
TAXONOMY = "config/journals_taxonomy.json"


def inputs():
    hashes = {}
    for name in [*(n + ".py" for n in MODULES), CASES, TAXONOMY]:
        path = ROOT / name
        if path.resolve(strict=True) != path or path.stat().st_size > 1024 * 1024:
            raise ValueError("Check dual-source inputs")
        hashes[name] = sha256(path.read_bytes()).hexdigest()
    return hashes


def run(work):
    if Path(tempfile.gettempdir()) != work.temp or any(n in sys.modules for n in MODULES):
        return False
    before = inputs()
    blocked = False

    def offline(*args, **kwargs):
        nonlocal blocked
        blocked = True
        raise RuntimeError("Offline checks only")

    with ExitStack() as scope, redirect_stdout(StringIO()), redirect_stderr(StringIO()):
        for obj, key in ((socket, "getaddrinfo"), (socket.socket, "__init__"), (subprocess, "Popen")):
            scope.enter_context(patch.object(obj, key, offline))
        # -B suppresses cache writes. A fresh prefix also excludes older project bytecode.
        scope.enter_context(patch.object(sys, "pycache_prefix", str(work.temp)))
        scope.enter_context(patch.object(sys, "path", [str(ROOT), *sys.path]))
        for name in MODULES:
            spec = find_spec(name)
            if not spec or not spec.origin or Path(spec.origin).resolve() != ROOT / (name + ".py"):
                return False
        import dualsource
        import thoradar_dualsource as bridge
        scope.enter_context(patch.object(bridge, "CIRCUIT_STATE_PATH", work.temp / "unused.json"))
        # A missing regression set must not pass via the production fallback.
        scope.enter_context(patch.object(bridge, "PROBE_FALLBACK_PMIDS", []))
        if len(bridge.load_probe_pmids()) != 3:
            return False
        for name, count in SUITES.items():
            module = __import__(name)
            result = unittest.defaultTestLoader.loadTestsFromModule(module).run(unittest.TestResult())
            if (result.testsRun != count or not result.wasSuccessful()
                    or result.skipped or result.expectedFailures):
                return False
        if any(Path(sys.modules[n].__file__).resolve() != ROOT / (n + ".py") for n in MODULES):
            return False
    if blocked or inputs() != before or any(work.temp.iterdir()):
        return False
    report = json.dumps({"inputs": before, "passed": SUITES, "offline": True},
                        sort_keys=True).encode("ascii")
    return work.publish("dualsource.json", report).read_bytes() == report
