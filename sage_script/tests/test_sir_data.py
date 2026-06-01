from sage_script.compiler.converter import Converter
from sage_script.compiler.parser import SageParser


def test_sir_conversion_with_data():
    parser = SageParser()
    converter = Converter()
    code = """
    data {
        inputs {
            { source: "store://global", path: "/global" }
        }
    }
    task T1 {
        data {
            outputs {
                { path: "/out", destination: "store://out" }
            }
        }
        model M {
            input(1)
            Dense(1)
        }
        train {
            epochs: 5
        }
    }
    """
    script = parser.parse(code)
    sir = converter.convert(script)

    assert sir.data is not None
    assert sir.data.inputs[0]["source"] == "store://global"

    assert len(sir.tasks) == 1
    task = sir.tasks[0]
    assert task.name == "T1"
    assert task.data.outputs[0]["destination"] == "store://out"
    assert task.training.epochs == 5


if __name__ == "__main__":
    test_sir_conversion_with_data()
    print("SIR conversion tests passed!")
