from sage_script.compiler.parser import SageParser


def test_data_block_parsing():
    parser = SageParser()
    code = """
    data {
        inputs {
            { source: "store://datasets/mnist", path: "/mnt/data" }
        }
        outputs {
            { path: "/mnt/output", destination: "store://runs/experiment_1" }
        }
    }
    model MyModel {
        input(28, 28, 1)
        Conv2D(filters=32, kernel_size=3)
    }
    train {
        epochs: 10
    }
    """
    script = parser.parse(code)
    assert script.data is not None
    assert len(script.data.inputs) == 1
    assert script.data.inputs[0]["source"] == "store://datasets/mnist"
    assert script.data.inputs[0]["path"] == "/mnt/data"
    assert len(script.data.outputs) == 1
    assert script.data.outputs[0]["path"] == "/mnt/output"
    assert script.data.outputs[0]["destination"] == "store://runs/experiment_1"


def test_task_block_parsing():
    parser = SageParser()
    code = """
    task MyTask {
        data {
            inputs {
                { source: "local://data", path: "/data" }
            }
        }
        model M {
            input(10)
            Dense(10)
        }
        train {
            batch_size: 64
        }
    }
    """
    script = parser.parse(code)
    assert len(script.tasks) == 1
    task = script.tasks[0]
    assert task.name == "MyTask"
    assert task.data is not None
    assert task.data.inputs[0]["path"] == "/data"
    assert task.model.name == "M"


if __name__ == "__main__":
    test_data_block_parsing()
    test_task_block_parsing()
    print("Tests passed!")
