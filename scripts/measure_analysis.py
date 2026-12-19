"""Measure JS analysis and emission with PYTHONPATH pointing at the checkout."""

import argparse
import gc
import gzip
import importlib
import json
import os
import statistics
import subprocess
import sys
from collections import Counter
from contextlib import ExitStack
from pathlib import Path
from time import process_time_ns
from unittest.mock import patch

import pyjs
from pyjs.analysis.objects import Class, Function
from pyjs.javascript import transpiler
from pyjs.tooling.node import Node
from tests.test_example_modules import WEB_EXAMPLES


def peak_bytes():
    if sys.platform not in {"linux", "darwin"}:
        return None
    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak * 1024 if sys.platform == "linux" else peak


def measure(module, samples):
    if Path(pyjs.__file__).resolve().parent.parent != Path.cwd():
        raise RuntimeError(f"Expected the checkout in the working directory, got {pyjs.__file__}")
    entry = importlib.import_module(module).main
    analyze = transpiler.from_entry_point
    analysis = []
    total = []
    counts = Counter()

    def timed(*args, **kwargs):
        start = process_time_ns()
        result = analyze(*args, **kwargs)
        analysis.append(process_time_ns() - start)
        return result

    def inventory(*args, **kwargs):
        result = analyze(*args, **kwargs)
        objects = result[0].compilation_objects
        counts["classes"] = sum(isinstance(obj, Class) for obj in objects)
        counts["functions"] = sum(isinstance(obj, Function) for obj in objects)
        return result

    def compile_js():
        return transpiler.bundle(entry, include_main=True, include_css=False)[0]

    with patch.object(transpiler, "from_entry_point", timed):
        for _ in range(samples):
            gc.collect()
            start = process_time_ns()
            source = compile_js()
            total.append(process_time_ns() - start)
    if len(analysis) != samples:
        raise RuntimeError("Expected one analysis per bundle")
    peak = peak_bytes()
    with ExitStack() as stack:
        # Keep instrumentation out of the timed builds, and allow comparison
        # with checkouts predating field flow.
        stack.enter_context(patch.object(transpiler, "from_entry_point", inventory))
        if flow := sys.modules.get("pyjs.analysis.field_flow"):
            preserves = flow.FieldFlow.preserves

            def track(*args, **kwargs):
                result = preserves(*args, **kwargs)
                counts["field_checks"] += 1
                counts["field_fallbacks"] += not result
                return result

            stack.enter_context(patch.object(flow.FieldFlow, "preserves", track))
        if compile_js() != source:
            raise RuntimeError("Instrumented output changed")
    checked = Node().check_module(source)
    if checked.returncode:
        raise RuntimeError(checked.stderr)
    data = source.encode()
    return dict(module=module, analysis_ms=statistics.median(analysis) / 1e6,
                total_ms=statistics.median(total) / 1e6, peak_bytes=peak,
                raw_bytes=len(data), gzip_bytes=len(gzip.compress(data, mtime=0)),
                analysis_ns=analysis, total_ns=total, **counts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("modules", nargs="*", default=WEB_EXAMPLES)
    parser.add_argument("--samples", type=int, default=3)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    options = parser.parse_args()
    if options.samples < 1:
        parser.error("samples must be positive")
    for module in options.modules:
        if options.worker:
            print(json.dumps(measure(module, options.samples)), flush=True)
        else:
            subprocess.run(
                [sys.executable, __file__, "--worker", "--samples", str(options.samples), module],
                env={**os.environ, "PYTHONHASHSEED": "11", "PYTHONDONTWRITEBYTECODE": "1"},
                check=True,
            )


if __name__ == "__main__":
    main()
