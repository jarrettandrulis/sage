from setuptools import find_packages, setup

setup(
    name="sage-server",
    version="1.0.2",
    description="Sage coordinator service for distributed compute clusters",
    url="https://github.com/jarrettandrulis/sage",
    license="MIT",
    packages=find_packages(),
    install_requires=[
        "aiohttp",
        "asyncpg",
        "croniter",
        "cryptography",
        "pydantic",
        "PyYAML",
        "zeroconf",
        "alembic",
        "psycopg2-binary",
        "sqlalchemy",
    ],
    python_requires=">=3.10",
    entry_points={
        "console_scripts": [
            "sage-server=sage_server.main:run_main",
        ],
    },
    classifiers=[
        "License :: OSI Approved :: MIT License",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.10",
        "Topic :: System :: Distributed Computing",
    ],
)
