"""Download the pinned SkyWater sky130 PDK build with ciel.

Only the primitive device library (sky130_fd_pr) is fetched, about 210 MB
unpacked. The destination is SKY130_PDK_ROOT, else ~/pdks.

I use `ciel fetch` and not `ciel enable`: enable creates a symbolic link,
which Windows refuses without administrator rights or developer mode
(WinError 1314). The code reads the version folder directly, so the link
is not needed.

    python tools/fetch_pdk.py
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from opamp_bench import pdk  # noqa: E402


def main() -> int:
    root = pdk.pdk_root()
    try:
        pdk.combined_dir(root)
        print(f"sky130A {pdk.PDK_VERSION[:7]} already present under {root}")
        return 0
    except pdk.PdkNotFoundError:
        pass

    ciel = shutil.which("ciel")
    if ciel is None:
        print("ciel not found: pip install -r requirements-dev.txt", file=sys.stderr)
        return 1
    root.mkdir(parents=True, exist_ok=True)
    cmd = [ciel, "fetch", "--pdk-family", "sky130", "--pdk-root", str(root),
           "-l", "sky130_fd_pr", pdk.PDK_VERSION]
    print(" ".join(cmd))
    subprocess.run(cmd, check=True)

    combined = pdk.combined_dir(root)  # raises if the layout is not the expected one
    print(f"PDK ready: {combined}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
