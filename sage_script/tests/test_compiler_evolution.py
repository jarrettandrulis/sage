from sage_script.compiler.plugins import PluginRegistry
from sage_script.compiler.parser import SageParser
from sage_script.compiler.converter import Converter
from sage_script.compiler.sir import SIRPythonBlock


def test_plugin_registry_load(tmp_path, monkeypatch):
    import sage_script.plugins as plugin_pkg

    plugin_name = "dummy_test_plugin"
    backend_path = "sage_script.backends.dummy.DummyBackend"
    plugin_dir = tmp_path / "plugins"
    plugin_dir.mkdir()
    (plugin_dir / f"{plugin_name}.py").write_text(
        "from sage_script.compiler.plugins import PluginRegistry\n"
        f"PluginRegistry.register_backend('{plugin_name}', '{backend_path}')\n"
    )

    monkeypatch.setattr(plugin_pkg, "__path__", [str(plugin_dir)])
    PluginRegistry._loaded_plugins.discard(plugin_name)
    PluginRegistry._backends.pop(plugin_name, None)

    PluginRegistry.load_plugin(plugin_name)

    assert plugin_name in PluginRegistry.list_plugins()
    assert PluginRegistry.get_backend(plugin_name) == backend_path


def test_converter_with_python_blocks():
    parser = SageParser()
    converter = Converter()

    code = """
    python {
        print("global")
    }
    task T1 {
        python {
            print("task")
        }
        model M { input(1) }
        train {}
    }
    """
    ast = parser.parse(code)
    sir = converter.convert(ast)

    assert len(sir.python_blocks) == 1
    assert sir.python_blocks[0].code == 'print("global")'

    assert len(sir.tasks) == 1
    assert len(sir.tasks[0].python_blocks) == 1
    assert sir.tasks[0].python_blocks[0].code == 'print("task")'
    assert isinstance(sir.tasks[0].python_blocks[0], SIRPythonBlock)


def test_converter_with_plugins():
    parser = SageParser()
    converter = Converter()

    code = """
    plugin "pytorch"
    model M { input(1) }
    train {}
    """
    ast = parser.parse(code)
    sir = converter.convert(ast)

    assert "pytorch" in sir.plugins
