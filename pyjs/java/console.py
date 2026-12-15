"""Console bytecode shared by generated methods, with UTF-8 independent of locale."""
from pyjs.analysis.analyzer import analyzed_value_type

from .classfile import Bytecode, Method
from .diagnostics import JVMUnsupported

STRING = "Ljava/lang/String;"
STREAM = "java/io/PrintStream"


def emit_ref(code, opcode, reference):
    code.emit(opcode, reference.to_bytes(2, "big"))


def write(e):
    owner = e.class_files[e.main_class_name]
    name = "$consoleWrite"
    signature = f"({STRING})V"
    if not any(method.name == name for method in owner.methods):
        code = Bytecode()
        emit_ref(code, 0xB2, owner.field_reference("java/lang/System", "out", f"L{STREAM};"))
        code.local(0x19, 0)
        emit_ref(code, 0x13, owner.constants.string("UTF-8"))
        emit_ref(code, 0xB6, owner.method_reference("java/lang/String", "getBytes", f"({STRING})[B"))
        emit_ref(code, 0xB6, owner.method_reference(STREAM, "write", "([B)V"))
        code.emit(0xB1)
        owner.add_method(Method(0x0009, name, signature, code.render(), 3, 1))
    emit_ref(e.code, 0xB8, e.class_file.method_reference(owner.name, name, signature))


def flush(e):
    emit_ref(e.code, 0xB2, e.class_file.field_reference("java/lang/System", "out", f"L{STREAM};"))
    emit_ref(e.code, 0xB6, e.class_file.method_reference(STREAM, "flush", "()V"))


def output(e, node):
    def save(value):
        actual = e.expression(value)
        slot = e.allocate_temporary(actual, "print.argument")
        e.store(slot, actual)
        return slot
    values = [save(value) for value in node.args]
    options = {key.arg: save(key.value) for key in node.keywords}
    if "file" in options and e.slot_types[options["file"]] != "N":
        raise JVMUnsupported("JVM print supports only file=None", node)

    def option(key, fallback):
        if key not in options or e.slot_types[options[key]] == "N":
            e.string_constant(fallback)
        else:
            if e.load(options[key]) != STRING:
                raise JVMUnsupported(f"JVM print {key} requires str or None", node)
            present = e.new_label("print.option")
            e.code.emit(0x59)
            e.code.branch(0xC7, present)
            e.code.emit(0x57)
            e.string_constant(fallback)
            e.code.mark(present)
        write(e)
    for index, (value, slot) in enumerate(zip(node.args, values, strict=True)):
        if index:
            option("sep", " ")
        descriptor = e.load(slot)
        semantic = analyzed_value_type(value)
        if descriptor == "D":
            method = node.jvm_print_float
            emit_ref(e.code, 0xB8, e.class_file.method_reference(
                e.function_owner(method), e.function_name(method), e.descriptor(method)))
        elif e.is_exception_value(descriptor, semantic):
            e.exception_message(semantic)
        elif semantic in e.classes and (method := semantic.find_attrs("__str__")) in e.functions:
            emit_ref(e.code, 0xB6, e.class_file.method_reference(
                e.class_name(method.cls), e.function_name(method), e.descriptor(method)))
        else:
            e.exception_scalar_text(descriptor, value, quote=False)
        write(e)
    option("end", "\n")
    if "flush" in options:
        if e.load(options["flush"]) != "Z":
            raise JVMUnsupported("JVM print flush requires bool", node)
        done = e.new_label("print.done")
        e.code.branch(0x99, done)
        flush(e)
        e.code.mark(done)
    e.code.emit(0x01)
    return "N"
