from setuptools import setup

setup(
    name="sage-script",
    version="1.0.3",
    description="Sage task scripting compiler and runtime helpers",
    url="https://github.com/jarrettandrulis/sage",
    license="MIT",
    packages=[
        "sage_script",
        "sage_script.backends",
        "sage_script.compiler",
        "sage_script.plugins",
    ],
    package_dir={
        "sage_script": ".",
        "sage_script.backends": "backends",
        "sage_script.compiler": "compiler",
        "sage_script.plugins": "plugins",
    },
    package_data={"sage_script.compiler": ["sage.lark"]},
    install_requires=[
        "click",
        "lark",
    ],
    python_requires=">=3.10",
    entry_points={
        "console_scripts": [
            "sage-script=sage_script.main:main",
        ],
    },
    classifiers=[
        "License :: OSI Approved :: MIT License",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.10",
        "Topic :: Software Development :: Compilers",
    ],
)
