import os
from dataclasses import dataclass, field
from typing import List, Optional

from lark import Lark, Transformer, v_args
from lark.exceptions import UnexpectedInput, LarkError


class SageSyntaxError(Exception):
    def __init__(self, message, line, column, context=None):
        msg = f"Syntax error at line {line}, column {column}: {message}"
        if context:
            msg += f"\n\nContext:\n{context}"
        super().__init__(msg)
        self.line = line
        self.column = column
        self.context = context


# Define the AST Nodes
@dataclass
class ModelBlock:
    name: str
    input_shape: List[int]
    layers: List["Layer"]


@dataclass
class Layer:
    name: str
    args: dict


@dataclass
class TrainBlock:
    config: dict


@dataclass
class DataBlock:
    inputs: List[dict] = field(default_factory=list)
    outputs: List[dict] = field(default_factory=list)


@dataclass
class PythonBlock:
    code: str


@dataclass
class TaskBlock:
    name: str
    model: ModelBlock
    train: TrainBlock
    data: Optional[DataBlock] = None
    depends_on: List[str] = field(default_factory=list)
    python_blocks: List[PythonBlock] = field(default_factory=list)


@dataclass
class Script:
    imports: List[str]
    plugins: List[str]
    model: Optional[ModelBlock] = None
    train: Optional[TrainBlock] = None
    data: Optional[DataBlock] = None
    tasks: List[TaskBlock] = field(default_factory=list)
    python_blocks: List[PythonBlock] = field(default_factory=list)


# Transformer to convert Lark Tree to AST
class SageTransformer(Transformer):

    def start(self, items):
        imports = []
        plugins = []
        model = None
        train = None
        data = None
        tasks = []
        python_blocks = []

        for item in items:
            if isinstance(item, tuple) and item[0] == "import":
                imports.append(item[1])
            elif isinstance(item, tuple) and item[0] == "plugin":
                plugins.append(item[1])
            elif isinstance(item, ModelBlock):
                model = item
            elif isinstance(item, TrainBlock):
                train = item
            elif isinstance(item, DataBlock):
                data = item
            elif isinstance(item, TaskBlock):
                tasks.append(item)
            elif isinstance(item, PythonBlock):
                python_blocks.append(item)

        return Script(
            imports=imports,
            plugins=plugins,
            model=model,
            train=train,
            data=data,
            tasks=tasks,
            python_blocks=python_blocks,
        )

    def data_block(self, items):
        inputs = []
        outputs = []
        for item in items:
            if isinstance(item, dict):
                if "inputs" in item:
                    inputs = item["inputs"]
                elif "outputs" in item:
                    outputs = item["outputs"]
        return DataBlock(inputs=inputs, outputs=outputs)

    def inputs_block(self, items):
        return {"inputs": items}

    def outputs_block(self, items):
        return {"outputs": items}

    def data_entry(self, items):
        entry = {}
        for item in items:
            entry.update(item)
        return entry

    @v_args(inline=True)
    def data_item(self, key, value):
        return {str(key): value}

    @v_args(inline=True)
    def python_block(self, code=None):
        return PythonBlock(str(code).strip() if code is not None else "")

    @v_args(inline=True)
    def task_block(self, name, *items):
        depends_on = []
        data = None
        model = None
        train = None
        python_blocks = []

        for item in items:
            if isinstance(item, list):
                depends_on = item
            elif isinstance(item, DataBlock):
                data = item
            elif isinstance(item, ModelBlock):
                model = item
            elif isinstance(item, TrainBlock):
                train = item
            elif isinstance(item, PythonBlock):
                python_blocks.append(item)

        return TaskBlock(str(name), model, train, data, depends_on, python_blocks)

    @v_args(inline=True)
    def depends_on_stmt(self, deps):
        return deps

    @v_args(inline=True)
    def import_lib(self, name):
        return ("import", name[1:-1])

    @v_args(inline=True)
    def load_plugin(self, name):
        return ("plugin", name[1:-1])

    @v_args(inline=True)
    def model_block(self, name, input_layer, layers):
        return ModelBlock(str(name), input_layer, layers)

    @v_args(inline=True)
    def input_layer(self, shape):
        return shape

    def layer_list(self, layers):
        return layers

    @v_args(inline=True)
    def layer(self, name, args=None):
        return Layer(str(name), args if args else {})

    def shape_list(self, items):
        return [int(x) for x in items]

    @v_args(inline=True)
    def arg(self, key, value=None):
        if value is None:
            return ("_", key)
        return (str(key), value)

    def arg_list(self, args):
        kwargs = {}
        args_list = []
        for a in args:
            if a[0] == "_":
                args_list.append(a[1])
            else:
                kwargs[a[0]] = a[1]

        if args_list:
            kwargs["_args"] = args_list
        return kwargs

    def train_block(self, configs):
        config_dict = {}
        for c in configs:
            config_dict.update(c)
        return TrainBlock(config_dict)

    @v_args(inline=True)
    def train_config(self, key, value):
        return {str(key): value}

    @v_args(inline=True)
    def list(self, *values):
        return list(values)

    @v_args(inline=True)
    def value(self, val):
        # Lark passes tokens, need to convert
        if hasattr(val, "type"):
            if val.type == "INT":
                return int(val)
            elif val.type == "FLOAT":
                return float(val)
            elif val.type == "STRING":
                return val[1:-1]
            elif val.type == "BOOLEAN":
                return val == "true"
        return val

    @v_args(inline=True)
    def object_init(self, name, args=None):
        return {"type": str(name), "params": args if args else {}}


class SageParser:
    def __init__(self):
        grammar_path = os.path.join(os.path.dirname(__file__), "sage.lark")
        with open(grammar_path, "r") as f:
            self.grammar = f.read()
        self.parser = Lark(self.grammar, parser="lalr", transformer=SageTransformer())

    def parse(self, text: str) -> Script:
        try:
            return self.parser.parse(text)
        except UnexpectedInput as e:
            # Wrap Lark's input errors with context
            context = e.get_context(text)
            raise SageSyntaxError(str(e).split("\n")[0], e.line, e.column, context)
        except LarkError as e:
            # Generic Lark errors (like parser errors)
            line = getattr(e, "line", 0)
            column = getattr(e, "column", 0)
            raise SageSyntaxError(str(e), line, column)

    def parse_file(self, path: str) -> Script:
        with open(path, "r") as f:
            return self.parse(f.read())
