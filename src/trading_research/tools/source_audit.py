from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import subprocess
import sys
import zipfile
from typing import Any

from trading_research.utils.hashing import sha256_bytes, sha256_file


RQALPHA_KEY_ENTRIES = [
    "rqalpha-master/rqalpha/mod/rqalpha_mod_sys_simulation/mod.py",
    "rqalpha-master/rqalpha/__main__.py",
    "rqalpha-master/tests/integration_tests/test_api/test_order_target_portfolio_smart_api.py",
]

QLIB_KEY_ENTRIES = [
    "qlib-main/qlib/workflow/record_temp.py",
    "qlib-main/qlib/contrib/workflow/record_temp.py",
]

EXPECTED_BACKTEST_PACKAGES = ["rqalpha", "duckdb", "polars"]
EXPECTED_RESEARCH_PACKAGES = ["pyqlib", "pandas", "numpy", "lightgbm", "tushare", "pyarrow", "scikit-learn"]


def run_command(args: list[str], timeout: int = 30) -> dict[str, Any]:
    try:
        completed = subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)
    except FileNotFoundError as exc:
        return {"args": args, "available": False, "returncode": None, "stdout": "", "stderr": str(exc)}
    except subprocess.TimeoutExpired as exc:
        return {
            "args": args,
            "available": True,
            "returncode": None,
            "stdout": exc.stdout or "",
            "stderr": f"timeout after {timeout}s",
        }
    return {
        "args": args,
        "available": True,
        "returncode": completed.returncode,
        "stdout": completed.stdout,
        "stderr": completed.stderr,
    }


def parse_freeze(stdout: str) -> dict[str, str]:
    packages: dict[str, str] = {}
    for line in stdout.splitlines():
        if "==" not in line:
            if " @ " in line:
                name, reference = line.split(" @ ", 1)
                packages[name.lower()] = reference
            continue
        name, version = line.split("==", 1)
        packages[name.lower()] = version
    return packages


def collect_pip_freeze(python_executable: str) -> dict[str, Any]:
    result = run_command([python_executable, "-m", "pip", "freeze"], timeout=60)
    result["packages"] = parse_freeze(result.get("stdout", ""))
    return result


def hash_zip_entries(zip_path: Path, entries: list[str]) -> dict[str, Any]:
    if not zip_path.exists():
        return {"path": str(zip_path), "exists": False, "sha256": None, "entries": {}}

    entry_hashes: dict[str, Any] = {}
    with zipfile.ZipFile(zip_path) as archive:
        names = set(archive.namelist())
        for entry in entries:
            if entry not in names:
                entry_hashes[entry] = {"exists": False, "sha256": None}
                continue
            entry_hashes[entry] = {"exists": True, "sha256": sha256_bytes(archive.read(entry))}

    return {"path": str(zip_path), "exists": True, "sha256": sha256_file(zip_path), "entries": entry_hashes}


def read_zip_text(zip_path: Path, entry: str) -> str:
    if not zip_path.exists():
        return ""
    with zipfile.ZipFile(zip_path) as archive:
        if entry not in archive.namelist():
            return ""
        return archive.read(entry).decode("utf-8", errors="replace")


def inspect_rqalpha_source(zip_path: Path) -> dict[str, Any]:
    simulation_mod = read_zip_text(zip_path, "rqalpha-master/rqalpha/mod/rqalpha_mod_sys_simulation/mod.py")
    return {
        "daily_next_bar_downgrade_detected": (
            'frequency == "1d"' in simulation_mod
            and "NEXT_BAR_OPEN" in simulation_mod
            and "CURRENT_BAR_CLOSE" in simulation_mod
            and "matching_type = 'next_bar' is abandoned" in simulation_mod
        ),
        "sys_simulation_mod_entry": "rqalpha-master/rqalpha/mod/rqalpha_mod_sys_simulation/mod.py",
    }


def package_gaps(packages: dict[str, str], expected: list[str]) -> dict[str, bool]:
    normalized = {name.lower() for name in packages}
    return {name: name.lower() in normalized for name in expected}


def collect_audit(
    project_root: Path,
    qlib_source_zip: Path,
    rqalpha_source_zip: Path,
    qlib_venv_python: Path,
) -> dict[str, Any]:
    current_freeze = collect_pip_freeze(sys.executable)
    qlib_freeze = collect_pip_freeze(str(qlib_venv_python)) if qlib_venv_python.exists() else None

    rqalpha_version = run_command(["rqalpha", "--version"])
    rqalpha_version_command = run_command(["rqalpha", "version"])
    rqalpha_help = run_command(["rqalpha", "run", "-h"])
    help_text = rqalpha_help.get("stdout", "") + rqalpha_help.get("stderr", "")

    qlib_packages = qlib_freeze.get("packages", {}) if qlib_freeze else {}
    current_packages = current_freeze.get("packages", {})

    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "project_root": str(project_root),
        "python": {
            "executable": sys.executable,
            "version": sys.version,
            "platform": platform.platform(),
        },
        "source_archives": {
            "rqalpha": hash_zip_entries(rqalpha_source_zip, RQALPHA_KEY_ENTRIES),
            "qlib": hash_zip_entries(qlib_source_zip, QLIB_KEY_ENTRIES),
        },
        "source_static_inspection": {
            "rqalpha": inspect_rqalpha_source(rqalpha_source_zip),
        },
        "commands": {
            "rqalpha_version": rqalpha_version,
            "rqalpha_version_command": rqalpha_version_command,
            "rqalpha_run_help": rqalpha_help,
            "current_pip_freeze": current_freeze,
            "upstream_qlib_pip_freeze": qlib_freeze,
        },
        "rqalpha_cli_probe": {
            "matching_type_short_available": "-mt" in help_text,
            "matching_type_long_available": "--matching-type" in help_text,
            "match_engine_short_available": "-me" in help_text,
            "match_engine_long_available": "--match-engine" in help_text,
        },
        "dependency_presence": {
            "current_environment_research": package_gaps(current_packages, EXPECTED_RESEARCH_PACKAGES),
            "current_environment_backtest": package_gaps(current_packages, EXPECTED_BACKTEST_PACKAGES),
            "upstream_qlib_environment_research": package_gaps(qlib_packages, EXPECTED_RESEARCH_PACKAGES),
            "upstream_qlib_environment_backtest": package_gaps(qlib_packages, EXPECTED_BACKTEST_PACKAGES),
        },
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="采集本项目 Qlib/RQAlpha 源码与运行环境审计信息。")
    parser.add_argument("--project-root", default=".", help="项目根目录")
    parser.add_argument("--qlib-source-zip", default="qlib-main.zip", help="Qlib 源码压缩包路径")
    parser.add_argument("--rqalpha-source-zip", default="rqalpha-master.zip", help="RQAlpha 源码压缩包路径")
    parser.add_argument(
        "--qlib-venv-python",
        default="/Users/liuyuan/Documents/qlib/.venv/bin/python",
        help="上游 Qlib 虚拟环境 Python 路径",
    )
    parser.add_argument("--output", default="artifacts/environment/source_audit.json", help="审计 JSON 输出路径")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    project_root = Path(args.project_root).resolve()
    audit = collect_audit(
        project_root=project_root,
        qlib_source_zip=(project_root / args.qlib_source_zip).resolve(),
        rqalpha_source_zip=(project_root / args.rqalpha_source_zip).resolve(),
        qlib_venv_python=Path(args.qlib_venv_python),
    )

    output_path = (project_root / args.output).resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(output_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
