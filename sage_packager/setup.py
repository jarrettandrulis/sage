from setuptools import find_packages, setup

setup(
    name="sage-packager",
    version="1.0.2",
    description="Packaging helper for Sage task and component archives",
    url="https://github.com/jarrettandrulis/sage",
    license="MIT",
    packages=find_packages(),
    install_requires=[
        "shiv",
        "click",
        "tomli",
    ],
    python_requires=">=3.10",
    entry_points={
        "console_scripts": [
            "sage-packager=sage_packager.main:main",
        ],
    },
    classifiers=[
        "License :: OSI Approved :: MIT License",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.10",
        "Topic :: Software Development :: Build Tools",
    ],
)
