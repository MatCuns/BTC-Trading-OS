"""Offline Windows setup checks. No imports of application settings or secrets."""

import hashlib
import re
import sys
import tomllib
from importlib.metadata import PackageNotFoundError, version
from importlib.util import find_spec
from pathlib import Path


def installed(root: Path) -> bool:
    expected = tomllib.loads((root / "pyproject.toml").read_text("utf-8"))["project"]["version"]
    spec = find_spec("btc_os")
    if (
        not spec
        or not spec.origin
        or Path(spec.origin).resolve() != (root / "src/btc_os/__init__.py").resolve()
    ):
        return False
    try:
        if version("btc-quant-os") != expected:
            return False
        for line in (root / "requirements/runtime.txt").read_text("utf-8").splitlines():
            pin, _, marker = line.partition(";")
            if not pin.strip() or pin.startswith("#"):
                continue
            if marker and marker.strip() != "sys_platform == 'win32'":
                return False
            if marker and sys.platform != "win32":
                continue
            name, number = pin.strip().split("==")
            if version(name) != number:
                return False
    except PackageNotFoundError:
        return False
    return True


def dashboard(root: Path, built: bool = False) -> bool:
    front = root / "frontend"
    index = front / "dist/index.html"
    if not index.is_file():
        return False
    refs = re.findall(r'"/(assets/[^"]+)"', index.read_text("utf-8"))
    if not refs or not all((index.parent / ref).is_file() for ref in refs):
        return False
    stamp = root / ".runtime/ui.sha256"
    if not built and not stamp.exists() and not (root / ".git").exists():
        return True  # compiled distribution, including an independently restored dist
    digest = hashlib.sha256()
    for path in sorted(
        [
            *front.glob("*.json"),
            front / "index.html",
            front / "vite.config.ts",
            *(front / "src").rglob("*"),
        ]
    ):
        if path.is_file():
            digest.update(path.relative_to(front).as_posix().encode())
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    if built:
        stamp.write_text(digest.hexdigest(), "ascii")
    return stamp.is_file() and stamp.read_text("ascii") == digest.hexdigest()


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    mode = sys.argv[1]
    ready = installed(root) if mode == "python" else dashboard(root, mode == "built")
    sys.exit(0 if ready else 1)
