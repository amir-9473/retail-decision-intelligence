"""Launch and supervise the local API and Streamlit dashboard."""

import argparse
import os
import socket
import subprocess
import sys
import time
import webbrowser
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, build_opener

from retail_intelligence.data.demo import write_fixture

HOST = "127.0.0.1"
LOCAL_HTTP = build_opener(ProxyHandler({}))


@contextmanager
def data_environment(root: Path, force_demo: bool) -> Iterator[dict[str, str]]:
    env = os.environ.copy()
    processed = root / "data/processed"
    if not force_demo and (
        env.get("RETAIL_DATA_ROOT")
        or env.get("RETAIL_SNAPSHOT_ID")
        or any(processed.glob("*/manifest.json"))
    ):
        yield env
        return

    demo_parent = (root / "data/interim").resolve()
    demo_parent.relative_to(root)
    demo_parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="retail-demo-", dir=demo_parent) as demo:
        data, artifacts, _ = write_fixture(Path(demo))
        # A demo uses its own snapshot and runs even when real artifacts are pinned.
        demo_env = {
            key: value
            for key, value in env.items()
            if not (key.startswith("RETAIL_") and key.endswith("_RUN_ID"))
        }
        demo_env.update(
            RETAIL_DATA_ROOT=str(data),
            RETAIL_ARTIFACT_ROOT=str(artifacts),
            RETAIL_SNAPSHOT_ID="",
            RETAIL_ANALYTICS_MODE="parquet",
            RETAIL_DATASET_LABEL="Synthetic test data",
            RETAIL_EXPOSE_HOUSEHOLD_ROWS="false",
        )
        print("Using synthetic demonstration data.", flush=True)
        yield demo_env


def available_port(preferred: int) -> int:
    with socket.socket() as listener:
        if os.name == "nt":
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            listener.bind((HOST, preferred))
        except OSError:
            listener.bind((HOST, 0))
        return listener.getsockname()[1]


def wait_for_service(process: subprocess.Popen, url: str, name: str) -> None:
    deadline = time.monotonic() + 40
    while process.poll() is None and time.monotonic() < deadline:
        try:
            with LOCAL_HTTP.open(url, timeout=1) as response:
                if response.status == 200:
                    return
        except HTTPError as error:
            if error.code == 503 and name == "API":
                raise RuntimeError(
                    "The API started, but one or more prepared outputs are missing. "
                    "Open the launcher with --demo or finish data preparation in README.md."
                ) from error
        except (URLError, TimeoutError):
            pass
        time.sleep(0.25)
    raise RuntimeError(f"{name} could not start. See the service output above.")


def stop_service(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    if os.name == "nt":
        # Windows virtual environment launchers may also own a child Python process.
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    else:
        process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="use synthetic demo data")
    parser.add_argument("--check", action="store_true", help="verify startup and exit")
    args = parser.parse_args()
    root = Path.cwd().resolve()
    if not (root / "pyproject.toml").is_file():
        parser.error("start the launcher from the extracted project directory")

    with data_environment(root, args.demo) as env, ExitStack() as services:
        api_port = available_port(8000)
        api_url = f"http://{HOST}:{api_port}"
        api = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "retail_intelligence.api.app:app",
                "--host",
                HOST,
                "--port",
                str(api_port),
            ],
            env=env,
        )
        services.callback(stop_service, api)
        wait_for_service(api, f"{api_url}/health", "API")

        dashboard_port = available_port(8501)
        dashboard_url = f"http://{HOST}:{dashboard_port}"
        dashboard = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "retail_intelligence.dashboard",
                "--server.address",
                HOST,
                "--server.port",
                str(dashboard_port),
                "--server.headless",
                "true",
                "--server.fileWatcherType",
                "none",
            ],
            env={**env, "RETAIL_API_URL": api_url},
        )
        services.callback(stop_service, dashboard)
        wait_for_service(dashboard, f"{dashboard_url}/_stcore/health", "Dashboard")
        print(f"Dashboard is ready at {dashboard_url}", flush=True)
        if not args.check:
            print(
                "Keep this window open. Press Ctrl+C to stop the services.", flush=True
            )
            webbrowser.open(dashboard_url)
            while api.poll() is None and dashboard.poll() is None:
                time.sleep(0.5)
            raise RuntimeError("A service exited. See the service output above.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except (OSError, RuntimeError, ValueError) as error:
        sys.exit(str(error))
