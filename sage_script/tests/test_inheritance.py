from sage_script.compiler.converter import Converter
from sage_script.compiler.parser import SageParser


def test_data_inheritance():
    parser = SageParser()
    converter = Converter()
    code = """
    data {
        inputs {
            { source: "store://global-v1", path: "/data" }
            { source: "store://other", path: "/other" }
        }
    }
    task T1 {
        data {
            inputs {
                { source: "store://local-v2", path: "/data" }
            }
        }
        model M { input(1) Dense(1) }
        train { epochs: 1 }
    }
    """
    script = parser.parse(code)
    sir = converter.convert(script)

    assert len(sir.tasks) == 1
    task = sir.tasks[0]

    # Check that /data was overridden and /other was inherited
    inputs = {item["path"]: item["source"] for item in task.data.inputs}
    assert inputs["/data"] == "store://local-v2"
    assert inputs["/other"] == "store://other"


if __name__ == "__main__":
    test_data_inheritance()
    print("Inheritance tests passed!")
