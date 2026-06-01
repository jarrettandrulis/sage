import argparse
import json
import os
import tarfile
from pathlib import Path
from typing import cast

from .backends.jax_backend import JaxBackend
from .backends.onnx_backend import ONNXBackend
from .backends.pytorch_backend import PyTorchBackend
from .compiler.converter import Converter
from .compiler.parser import SageParser
from .compiler.sir import SIRTask


def compile_script(input_file: str, output_dir: str, backend_name: str = "pytorch"):
    """
    Compile a .sage script into a directory of executable code.
    """
    print(f"Compiling {input_file} using {backend_name} backend...")

    # 1. Parse
    parser = SageParser()
    ast = parser.parse_file(input_file)

    # 2. Convert to SIR
    converter = Converter()
    sir = converter.convert(ast)

    from .backends.base import Backend
    from .compiler.sir import SIRTrainingConfig

    # 3. Generate Code
    backend: Backend
    if backend_name.lower() == "pytorch":
        backend = PyTorchBackend()
    elif backend_name.lower() == "onnx":
        backend = ONNXBackend()
    elif backend_name.lower() == "jax":
        backend = JaxBackend()
    else:
        raise ValueError(f"Unknown backend: {backend_name}")

    # 3. Generate Code for each task
    pass  # all_task_files = []

    # Handle single-task scripts (legacy compatibility)
    if not sir.tasks and sir.model and sir.training:
        sir.tasks = [
            SIRTask(
                name="default",
                model=sir.model,
                training=cast(SIRTrainingConfig, sir.training),
                data=sir.data,
            )
        ]

    for task in sir.tasks:
        task_output_dir = os.path.join(output_dir, task.name)
        os.makedirs(task_output_dir, exist_ok=True)

        task_files = backend.generate_for_task(task, task_output_dir)

        # Resource Profiling
        params = task.model.estimate_parameters()
        vram = task.model.estimate_vram_usage(task.training.batch_size)
        print(f"--- Task: {task.name} Resource Profile ---")
        print(f"Estimated Parameters: {params:,}")
        print(
            f"Estimated VRAM:       {vram / (1024**2):.2f} MB (at batch size {task.training.batch_size})"
        )
        print(f"------------------------")

        # Write task files
        for filename, content in task_files.items():
            with open(os.path.join(task_output_dir, filename), "w") as f:
                f.write(content)

        # Create MANIFEST.json for Sage Task
        entrypoint = (
            "python3 main.py" if backend_name == "pytorch" else "python3 export_onnx.py"
        )

        manifest = {
            "entrypoint": entrypoint,
            "resources": {
                "gpu": 1 if not task.training.distributed else 2,
                "image": "sage-base-gpu:latest",
            },
        }
        with open(os.path.join(task_output_dir, "MANIFEST.json"), "w") as f:
            json.dump(manifest, f, indent=2)

        # 6. Generate Sidecar Artifact JSON in .sage/ directory
        if task.data:
            dot_sage_dir = os.path.join(os.getcwd(), ".sage")
            os.makedirs(dot_sage_dir, exist_ok=True)

            artifact_mapping = {
                "inputs": task.data.inputs,
                "outputs": task.data.outputs,
            }
            sidecar_path = os.path.join(dot_sage_dir, f"artifacts_{task.name}.json")
            with open(sidecar_path, "w") as f:
                json.dump(artifact_mapping, f, indent=2)
            print(f"Generated artifact sidecar: {sidecar_path}")

    print(f"Compilation complete. Output in {output_dir}")


def package_task(source_dir: str, output_file: str):
    """
    Package a compiled directory into a .tar.gz for Sage execution.
    """
    with tarfile.open(output_file, "w:gz") as tar:
        tar.add(source_dir, arcname=os.path.basename(source_dir))
    print(f"Packaged task to {output_file}")


def main():
    parser = argparse.ArgumentParser(description="Sage Script Compiler")
    subparsers = parser.add_subparsers(dest="command")

    # Compile command
    compile_parser = subparsers.add_parser("compile", help="Compile a .sage script")
    compile_parser.add_argument("file", help="Input .sage file")
    compile_parser.add_argument(
        "-o", "--output", default="build", help="Output directory"
    )
    compile_parser.add_argument(
        "--backend",
        default="pytorch",
        choices=["pytorch", "onnx", "jax"],
        help="Target framework",
    )

    # Run command (Compile + Package + Submit stub)
    run_parser = subparsers.add_parser("run", help="Compile and run a .sage script")
    run_parser.add_argument("file", help="Input .sage file")
    run_parser.add_argument(
        "--backend",
        default="pytorch",
        choices=["pytorch", "onnx"],
        help="Target framework",
    )

    args = parser.parse_args()

    if args.command == "compile":
        compile_script(args.file, args.output, args.backend)

    elif args.command == "run":
        # Temporary build dir
        build_dir = "build_" + Path(args.file).stem
        compile_script(args.file, build_dir, args.backend)
        package_task(build_dir, "task.tar.gz")
        print("To submit: sage deploy task.tar.gz")  # Hook into sage_cli later


if __name__ == "__main__":
    main()
