"""Separate a script's conventional invocation from compile-time module setup."""
import ast
import textwrap


def direct_entry(call, names):
    if (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
            and call.func.id in names and not call.args and not call.keywords):
        return call.func.id


def launch_call(node, names):
    if not isinstance(node, ast.Expr) or not isinstance(node.value, ast.Call):
        return None
    call = node.value
    if not (isinstance(call.func, ast.Name) and call.func.id == "print" and call.args):
        return direct_entry(call, names)
    entries = {name for arg in call.args if (name := direct_entry(arg, names))}
    if len(entries) > 1:
        raise ValueError("cannot launch different entry functions in the same print call")
    return next(iter(entries), None)


def main_guard(stmt):
    return (isinstance(stmt, ast.If) and isinstance(test := stmt.test, ast.Compare)
            and isinstance(test.left, ast.Name) and test.left.id == "__name__"
            and len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq)
            and isinstance(test.comparators[0], ast.Constant) and test.comparators[0].value == "__main__")


def prepare_entry(source, filename, name, *, allow_script=False):
    """Move explicit launches into the executable, preserving their return handling."""
    source = textwrap.dedent(source)
    tree = ast.parse(source, filename)
    functions = {stmt.name: stmt for stmt in tree.body if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef))}
    if name not in functions:
        if allow_script:
            return source, name
        raise ValueError(f"{filename}: entry function {name!r} is not defined")
    names = functions.keys() & {name, "main"}
    body = []
    # AST columns are UTF-8 byte offsets. Replacing just the invocation
    # preserves other statements on its line and module setup line numbers.
    lines = source.encode().splitlines(keepends=True)
    for stmt in tree.body:
        if main_guard(stmt):
            launches = [(launch_call(child, names), child) for child in stmt.body]
            if all(called for called, _ in launches):
                body.extend(child for called, child in launches if called == name)
            elif any(called == name for called, _ in launches):
                raise ValueError(
                    f"{filename}:{stmt.lineno}: move additional main guard statements into {name}()"
                )
        elif (called := launch_call(stmt, names)) is not None:
            if called == name:
                body.append(stmt)
            start, end = stmt.lineno - 1, stmt.end_lineno - 1
            if start == end:
                lines[start] = lines[start][:stmt.col_offset] + b"0".ljust(
                    stmt.end_col_offset - stmt.col_offset) + lines[end][stmt.end_col_offset:]
            else:
                lines[start] = lines[start][:stmt.col_offset] + b"(0\n"
                lines[start + 1:end] = [b"\n"] * (end - start - 1)
                lines[end] = b")".rjust(stmt.end_col_offset) + lines[end][stmt.end_col_offset:]
    source = b"".join(lines).decode()
    # A synchronous wrapper would hide an async entry from backend checks.
    if not body or isinstance(functions[name], ast.AsyncFunctionDef):
        return source, name
    name = "__pyjs_script_entry"
    while name in source:
        name += "_"
    return source + "\n\ndef " + name + "() -> None:\n" + textwrap.indent(
        "\n".join(ast.unparse(stmt) for stmt in body), "    ") + "\n", name
