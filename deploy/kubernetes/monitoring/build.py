#!/usr/bin/env python3
"""Reuse verified OCI controls with a separate monitoring recipe/output lock."""
import hashlib
import importlib.util
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("forge_monitoring_addons", HERE.parent / "addons.py")
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)
a.RECIPE = HERE / "images"
a.CACHE = a.p.CACHE / "monitoring-images"


def recipe_files():
    files = [Path(__file__), Path(a.__file__), a.RECIPE / "inputs.lock.json", a.RECIPE / ".dockerignore",
             *sorted(a.RECIPE.glob("*Dockerfile")), *sorted((a.RECIPE / "patches").glob("*"))]
    return {str(f.relative_to(HERE.parent)): hashlib.sha256(f.read_bytes()).hexdigest() for f in files if f.is_file()}


original_flags = a.flags
def flags(item, binary):
    value = original_flags(item, binary)
    if binary == "ksm":
        value += " -X github.com/prometheus/common/version.Version=" + item["version"].removeprefix("v")
        value += " -X github.com/prometheus/common/version.Revision=" + item["commit"]
    return value


a.recipe_files = recipe_files
a.flags = flags
if __name__ == "__main__":
    a.main()
