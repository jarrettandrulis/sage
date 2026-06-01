from setuptools import find_packages, setup

setup(
    name="sage-sidecar",
    version="0.1.0",
    description="Per-task sidecar service for Sage task progress and logging",
    url="https://github.com/jarrettandrulis/sage",
    license="MIT",
    packages=find_packages(),
    install_requires=[
        "aiohttp",
    ],
    python_requires=">=3.10",
    entry_points={
        "console_scripts": [
            "sage-sidecar=sage_sidecar.main:main",
        ],
    },
    classifiers=[
        "License :: OSI Approved :: MIT License",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.10",
        "Topic :: System :: Distributed Computing",
    ],
)
