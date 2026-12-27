# Contributing to PatchCross

The most helpful starting point is a verdict that surprised you. Please search existing issues first. A small synthetic repository or a pair of public commits helps us reproduce the result.

Include the Python, pytest, Git and PatchCross versions, your operating system, the command you ran and the verdict you expected. Tell us which of the four combinations surprised you. Redact local paths, test parameters and private values. Avoid sharing raw logs or test diffs from private repositories.

For a patch, add a focused regression test and run these checks in a new virtual environment from the repository root.

```sh
python -m pip install . ruff==0.17.8
python -m pytest -q
ruff check .
ruff format --check .
python examples/checkout_demo.py
```

Explain what a reviewer will see before and after the change. If your patch touches verdicts, include an example where PatchCross should withhold a positive verdict. For new runners or changes to the report format, please discuss the intended use in an issue first.
