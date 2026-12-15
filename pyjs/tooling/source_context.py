"""Process and import context for file-based compiler frontends."""
import ctypes
import errno
import io
import os
import sys
from contextlib import ExitStack, contextmanager, redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryFile


@contextmanager
def source_path(program, *, is_file):
    # Match Python's script-directory import lookup without leaving it on the
    # host interpreter's path when the CLI is called programmatically.
    previous = sys.path[:]
    if is_file:
        sys.path.insert(0, str(Path(program.filename).resolve().parent))
    try:
        yield
    finally:
        sys.path[:] = previous


@contextmanager
def analysis_output():
    output = {"stdout": "", "stderr": ""}
    # C extensions can buffer stdout independently of Python. Flush the host C
    # runtime at both descriptor boundaries, or its delayed writes can escape
    # capture and corrupt JSON/LLVM output after descriptors have been restored.
    flush = ctypes.CDLL("ucrtbase" if sys.platform == "win32" else None).fflush
    flush.argtypes = [ctypes.c_void_p]
    flush.restype = ctypes.c_int
    flush(None)
    try:
        # Module discovery can import parent packages before analysis begins.
        # Real streams preserve .buffer/.fileno(); descriptor redirection also
        # catches os.write and inherited subprocess output, not just print().
        # This is process-wide, like the CLI's existing sys.path manipulation.
        with ExitStack() as stack:
            # Reserve absent standard descriptors before allocating backups or
            # temporary files: otherwise those files can accidentally become a
            # missing stdin/stdout/stderr. Restore absence after capture too.
            missing = []
            for descriptor in (0, 1, 2):
                try:
                    os.get_inheritable(descriptor)
                except OSError as error:
                    if error.errno != errno.EBADF:
                        raise
                    missing.append(descriptor)
            for descriptor in missing:
                placeholder = os.open(os.devnull, os.O_RDWR)
                if placeholder != descriptor:
                    try:
                        os.dup2(placeholder, descriptor)
                    finally:
                        os.close(placeholder)
                stack.callback(os.close, descriptor)
            captures = {}
            for name, descriptor, redirect in (("stdout", 1, redirect_stdout), ("stderr", 2, redirect_stderr)):
                previous = getattr(sys, name)
                if previous is not None:
                    previous.flush()
                inheritable = os.get_inheritable(descriptor)
                saved = os.dup(descriptor)
                stack.callback(os.close, saved)
                stack.callback(os.dup2, saved, descriptor, inheritable=inheritable)
                capture = stack.enter_context(TemporaryFile(mode="w+b", buffering=0))
                stream = stack.enter_context(io.TextIOWrapper(
                    capture, encoding="utf-8", errors="backslashreplace", newline="", write_through=True,
                ))
                os.dup2(capture.fileno(), descriptor, inheritable=inheritable)
                stack.enter_context(redirect(stream))
                captures[name] = capture, previous
            try:
                yield output
            finally:
                flush(None)
                for name, (capture, previous) in captures.items():
                    # Cached Python streams may have buffered descriptor writes.
                    if previous is not None:
                        previous.flush()
                    original = getattr(sys, f"__{name}__")
                    if original is not None and original is not previous:
                        original.flush()
                    capture.seek(0)
                    output[name] = capture.read().decode("utf-8", errors="backslashreplace")
    except BaseException as error:
        for name, value in output.items():
            if value:
                if isinstance(error, Exception):
                    error.add_note(f"Analysis {name}:\n{value}")
                elif sys.stderr is not None:
                    # argparse's SystemExit does not display exception notes.
                    print(value, file=sys.stderr, end="")
        raise
