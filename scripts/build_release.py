"""Package only tracked source and compiled UI; never local secrets/state."""

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

parser = argparse.ArgumentParser(description=__doc__)
candidate = parser.add_mutually_exclusive_group()
candidate.add_argument(
    "--r2-candidate", action="store_true", help="Build an R2 preview for manual acceptance"
)
candidate.add_argument(
    "--r2-final-rc",
    action="store_true",
    help="Package the verified R2 hardware acceptance candidate",
)
candidate.add_argument(
    "--r3-final", action="store_true", help="Package the reviewed R3 live-gated release"
)
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
output = root / "release"
output.mkdir(exist_ok=True)
version = (
    "v0.3.4-live-gated"
    if args.r3_final
    else "v0.2.0-r2-final-rc1"
    if args.r2_final_rc
    else "v0.2.0-r2-candidate"
    if args.r2_candidate
    else "v0.1.0-paper"
)
if args.r3_final and subprocess.check_output(
    ["git", "status", "--porcelain", "--untracked-files=no"], cwd=root
):
    raise SystemExit("Package R3 from a clean checkout of the reviewed commit.")
filename = f"BTC-Quant-OS-{version}.zip"
name = output / filename
tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=root).decode().split("\0")
compiled = root / "frontend" / "dist"
if not (compiled / "index.html").is_file():
    raise SystemExit("Compile the frontend before packaging the release.")
manifest = {
    "version": version,
    "sha": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip(),
    "schema": "0002" if args.r2_candidate or args.r2_final_rc or args.r3_final else "0001",
    "environment": "INTERNAL_PAPER",
    **({"live_enabled": False} if args.r3_final else {}),
}
with ZipFile(name, "w", ZIP_DEFLATED) as archive:
    for file in tracked:
        if file and not file.startswith((".git/", ".env")):
            archive.write(root / file, "BTC-Quant-OS/" + file)
    archive.write(root / ".env.example", "BTC-Quant-OS/.env.example")
    archive.writestr("BTC-Quant-OS/release-manifest.json", json.dumps(manifest, indent=2))
    for path in compiled.rglob("*"):
        if path.is_file():
            archive.write(path, "BTC-Quant-OS/" + str(path.relative_to(root)))
if args.r3_final:
    with ZipFile(name) as packaged:
        prefix = "BTC-Quant-OS/"
        members = set(packaged.namelist())
        required = {
            "START_PAPER.bat",
            "START.bat",
            "START_DEMO_30H.bat",
            "scripts/readiness.py",
            "src/btc_os/demo_login.py",
            "STOP_DEMO.bat",
            "scripts/start_demo.ps1",
            "src/btc_os/demo_runner.py",
            "src/btc_os/demo.html",
            "src/btc_os/demo.js",
            "STOP_PAPER.bat",
            "UPGRADE_R3.bat",
            "TEST_PAPER_30H.bat",
            "scripts/paper_trial.py",
            "src/btc_os/multifactor.py",
            "scripts/upgrade_r3.ps1",
            "src/btc_os/paper_history.py",
            "frontend/dist/index.html",
        }
        if packaged.testzip() or any(prefix + item not in members for item in required):
            raise SystemExit("R3 archive is damaged or incomplete.")
        if prefix + ".env" in members or len(members) != len(packaged.namelist()):
            raise SystemExit("Unexpected local config or duplicate entries in archive.")
        index = packaged.read(prefix + "frontend/dist/index.html").decode()
        assets = re.findall(r'"/(assets/[^"]+)"', index)
        if not assets or any(prefix + "frontend/dist/" + asset not in members for asset in assets):
            raise SystemExit("The compiled UI references a missing asset.")
        if json.loads(packaged.read(prefix + "release-manifest.json")) != manifest:
            raise SystemExit("R3 manifest mismatch.")
        print(f"Verified R3 archive contents and compiled UI for {manifest['sha']}")
digest = hashlib.sha256(name.read_bytes()).hexdigest()
(name.with_suffix(".zip.sha256")).write_text(f"{digest}  {name.name}\n")
print(f"Created {name.name} ({name.stat().st_size} bytes); SHA-256 {digest}")
