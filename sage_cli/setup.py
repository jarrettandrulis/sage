from setuptools import find_namespace_packages, setup

setup(
    name="sage-cli",
    version="1.0.6",
    description="Command-line interface for Sage distributed compute clusters",
    url="https://github.com/jarrettandrulis/sage",
    license="MIT",
    packages=find_namespace_packages(
        include=["sage_cli*", "sage_api*", "sage_script*"],
        exclude=["*.tests", "*.tests.*", "tests", "tests.*", "build", "build.*"],
    ),
    include_package_data=True,
    package_data={
        "sage_cli": ["scripts/*.sh"],
        "sage_api": ["*.yaml", "specs/*.yaml"],
        "sage_script.compiler": ["sage.lark"],
    },
    install_requires=[
        "click",
        "requests",
        "httpx[http2]",
        "aiofiles",
        "black",
        "isort",
        "zeroconf",
        "rich",
        "lark",
        "PyYAML",
    ],
    python_requires=">=3.10",
    entry_points={
        "console_scripts": [
            "sage=sage_cli.main:cli",
        ],
    },
    classifiers=[
        "License :: OSI Approved :: MIT License",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.10",
        "Topic :: System :: Distributed Computing",
    ],
)
