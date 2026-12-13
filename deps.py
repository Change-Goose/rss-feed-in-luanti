import importlib
import subprocess
import sys


def ensure_packages(packages):
    """Ensure required packages are available, handling PEP 668 environments safely."""
    for import_name, pip_name in packages.items():
        try:
            importlib.import_module(import_name)
        except ImportError:
            print(f"[Setup] Installing missing package '{pip_name}'...")
            cmd = [sys.executable, "-m", "pip", "install", "--quiet", pip_name]
            result = subprocess.run(cmd, capture_output=True, text=True)
            if result.returncode != 0:
                if "externally-managed-environment" in (result.stderr or ""):
                    fallback_cmd = [
                        sys.executable,
                        "-m",
                        "pip",
                        "install",
                        "--quiet",
                        "--break-system-packages",
                        pip_name,
                    ]
                    fb_result = subprocess.run(fallback_cmd, capture_output=True, text=True)
                    if fb_result.returncode != 0:
                        print(f"[Setup] Warning: Could not install '{pip_name}'.")
                else:
                    print(f"[Setup] Warning: Failed to install '{pip_name}': {result.stderr.strip()}")
