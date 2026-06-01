from setuptools import find_packages, setup

setup(
    name="sage-store",
    version="1.0.2",
    description="Artifact and log storage service for Sage clusters",
    url="https://github.com/jarrettandrulis/sage",
    license="MIT",
    packages=find_packages(),
    install_requires=[
        "aiohttp",
        "aiofiles",
        "pydantic",
        "PyYAML",
        "python-dateutil",
        "zeroconf",
        "azure-storage-blob",
    ],
    python_requires=">=3.10",
    entry_points={
        "console_scripts": [
            "sage-store=sage_store.main:run_main",
        ],
    },
    classifiers=[
        "License :: OSI Approved :: MIT License",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.10",
        "Topic :: System :: Distributed Computing",
    ],
)
