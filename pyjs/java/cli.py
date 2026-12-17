"""Run generated JVM classes or package them as a standalone executable JAR."""
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from pyjs.tooling.source_context import analysis_output, source_path

from .transpiler import transpile_jvm


def compile_program(program, name, is_file):
    with source_path(program, is_file=is_file):
        return transpile_jvm(program.source, filename=program.filename, entry_point=name,
                             module_name="__pyjs_main__" if is_file or program.module_name == "__main__" else program.module_name)


def run(args, load_program, parser):
    if args.src or args.src_all or args.perf or args.v:
        parser.error("JVM source listing, verbose output and performance comparison are not implemented")
    with analysis_output() as compilation:
        program = load_program()
        classes = compile_program(program, args.entry or "main", args.source not in (None, "-"))
    if not args.json and sys.stderr is not None:
        print(compilation["stdout"] + compilation["stderr"], end="", file=sys.stderr)
    with TemporaryDirectory(prefix="pyjs-jvm-") as tmp:
        classes.write(Path(tmp))
        result = subprocess.run(["java", "-cp", tmp, classes.main_class], capture_output=args.json)
    if args.json:
        print(json.dumps(dict(input=program.filename, compilation=compilation, exit_code=result.returncode,
                              stdout=result.stdout.decode("utf-8", "replace"),
                              stderr=result.stderr.decode("utf-8", "replace"))))
    return result.returncode if result.returncode >= 0 else 128 - result.returncode


def build(args, load_program, parser, name, is_file):
    if args.only_js or args.include_main or args.args is not None:
        parser.error("--only-js, --include-main and --args are browser build options")
    with analysis_output() as compilation:
        program = load_program()
        source = Path(program.filename)
        output = args.output or Path(source.stem + ".jar")
        if output.suffix.lower() != ".jar":
            parser.error("JVM build output must end in .jar")
        if output.resolve() == source.resolve() or (output.exists() and output.samefile(source)):
            parser.error("the JAR must not overwrite the Python source")
        classes = compile_program(program, name, is_file)
    if sys.stderr is not None:
        print(compilation["stdout"] + compilation["stderr"], end="", file=sys.stderr)
    output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=output.parent, delete=False) as temporary:
        path = Path(temporary.name)
    try:
        with ZipFile(path, "w", ZIP_DEFLATED) as jar:
            jar.writestr("META-INF/MANIFEST.MF", f"Manifest-Version: 1.0\r\nMain-Class: {classes.main_class}\r\n\r\n")
            for owner, content in classes.classes.items():
                jar.writestr(f"{owner}.class", content)
        os.replace(path, output)
    finally:
        path.unlink(missing_ok=True)
    print(f"Wrote {output}")
    return 0
