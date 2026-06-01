import pytest

from sage_script.compiler.parser import SageParser


def test_basic_model_parse():
    parser = SageParser()
    code = """
    model TestModel {
        input(1, 28, 28)
        dense(128, activation="relu")
    }
    train {
        epochs: 10
    }
    """
    ast = parser.parse(code)
    assert ast.model.name == "TestModel"
    assert len(ast.model.layers) == 1
    assert ast.train.config["epochs"] == 10


def test_model_with_plugin():
    parser = SageParser()
    code = """
    plugin "pytorch"
    model M { input(1) }
    train {}
    """
    ast = parser.parse(code)
    assert ast.plugins[0] == "pytorch"


def test_multiple_layers():
    parser = SageParser()
    code = """
    model M {
        input(3, 224, 224)
        conv2d(64, kernel_size=3)
        relu()
        maxpool2d(2)
        flatten()
        dense(10)
    }
    train {
        optimizer: "adam"
        learning_rate: 0.001
    }
    """
    ast = parser.parse(code)
    assert len(ast.model.layers) == 5
    assert ast.train.config["optimizer"] == "adam"
    assert ast.train.config["learning_rate"] == 0.001


def test_python_block_parse():
    parser = SageParser()
    code = """
    python {
        print("hello from python block")
        x = 10
        print(f"x is {x}")
    }
    model M { input(1) }
    train {}
    """
    ast = parser.parse(code)
    assert len(ast.python_blocks) == 1
    assert 'print("hello from python block")' in ast.python_blocks[0].code
    assert "x = 10" in ast.python_blocks[0].code


def test_python_block_in_task():
    parser = SageParser()
    code = """
    task T1 {
        python {
            print("task-specific python")
        }
        model M1 { input(1) }
        train { epochs: 1 }
    }
    """
    ast = parser.parse(code)
    assert len(ast.tasks) == 1
    assert len(ast.tasks[0].python_blocks) == 1
    assert 'print("task-specific python")' in ast.tasks[0].python_blocks[0].code


def test_parse_error():
    parser = SageParser()
    # Missing closing brace
    code = "model M { input(1)"
    with pytest.raises(Exception):
        parser.parse_string(code)
