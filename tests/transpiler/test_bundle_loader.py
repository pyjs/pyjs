import sys
from types import ModuleType, SimpleNamespace

import pytest

from pyjs.javascript.transpiler import _write_bundle
from pyjs.tooling.node import Node


@pytest.mark.parametrize("fragmented", [False, True])
def test_deferred_modules_wait_for_ancestor_definitions(fragmented, monkeypatch):
    modules = {
        "entry": """
            const {Base} = __import_js__('base');
            __export_js__.value = new Base().value();
        """,
        "base": """
            __import_js__('generic');
            __export_js__.Base = class { value() { return 7; } };
        """,
        "generic": """
            __import_js__.defer('derived');
            __import_js__.defer('derived');
        """,
        "derived": """
            const {Base} = __import_js__('base');
            __export_js__.Derived = class extends Base {};
            globalThis.derivedLoads = (globalThis.derivedLoads || 0) + 1;
            __import_js__.defer('leaf');
        """,
        "leaf": """
            const {Derived} = __import_js__('derived');
            globalThis.leafValue = new Derived().value();
        """,
    }
    for name in modules:
        monkeypatch.setitem(sys.modules, name, ModuleType(name))
    source = _write_bundle(modules, SimpleNamespace(container=SimpleNamespace(name="entry")),
                           call_main=False, expose_entry=False, fragmented=fragmented)
    if fragmented:
        source += """
            define('base', (exports, importer) => {
                importer.defer('late');
                exports.added = 9;
            });
            define('late', (exports, importer) => {
                globalThis.lateValue = importer('base').added;
            });
            importModule('base');
            console.log(globalThis.lateValue);
        """
    source += "console.log(importModule('entry').value, leafValue, derivedLoads);"
    result = Node().run_javascript(source)
    assert result.returncode == 0, result.stderr
    assert result.stdout == ("9\n" if fragmented else "") + "7 7 1\n"
