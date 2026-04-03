from __future__ import annotations

import json
import logging
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any
from urllib.error import HTTPError

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


DATASET_SERVER = "https://datasets-server.huggingface.co"
ROWS_PAGE_SIZE = 100
MAX_FETCH_RETRIES = 3
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATASET_CACHE_ROOT = PROJECT_ROOT / "swebench_harness" / "cache" / "datasets"


def fetch_json(url: str) -> dict[str, object]:
    last_error: HTTPError | None = None
    for attempt in range(MAX_FETCH_RETRIES):
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                data = json.load(response)
            if not isinstance(data, dict):
                raise ValueError("dataset server returned a non-object payload")
            return data
        except HTTPError as exc:
            last_error = exc
            if exc.code not in {429, 500, 502, 503, 504} or attempt == MAX_FETCH_RETRIES - 1:
                raise
            time.sleep(1.5 * (attempt + 1))
    raise last_error or RuntimeError("dataset fetch failed")


def dataset_cache_path(*, dataset_name: str, split: str) -> Path:
    dataset_key = dataset_name.replace("/", "__")
    split_key = split.replace("/", "__")
    return DATASET_CACHE_ROOT / f"{dataset_key}__{split_key}.json"


def load_cached_dataset_rows(*, dataset_name: str, split: str) -> list[dict[str, object]] | None:
    cache_path = dataset_cache_path(dataset_name=dataset_name, split=split)
    if not cache_path.exists():
        return None
    data = json.loads(cache_path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError(f"dataset cache is not a row list: {cache_path}")
    return [row for row in data if isinstance(row, dict)]


def write_dataset_rows_cache(*, dataset_name: str, split: str, rows: list[dict[str, object]]) -> None:
    cache_path = dataset_cache_path(dataset_name=dataset_name, split=split)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def fetch_dataset_rows(*, dataset_name: str, split: str, prefer_cache: bool = True) -> list[dict[str, object]]:
    cached_rows = load_cached_dataset_rows(dataset_name=dataset_name, split=split)
    if cached_rows is not None and prefer_cache:
        return cached_rows

    rows_accumulated: list[dict[str, object]] = []
    offset = 0
    try:
        while True:
            query = urllib.parse.urlencode(
                {
                    "dataset": dataset_name,
                    "config": "default",
                    "split": split,
                    "offset": offset,
                    "length": ROWS_PAGE_SIZE,
                }
            )
            data = fetch_json(f"{DATASET_SERVER}/rows?{query}")
            rows = data.get("rows", [])
            if not isinstance(rows, list) or not rows:
                break
            rows_accumulated.extend(row for row in rows if isinstance(row, dict))
            if len(rows) < ROWS_PAGE_SIZE:
                break
            offset += ROWS_PAGE_SIZE
        write_dataset_rows_cache(dataset_name=dataset_name, split=split, rows=rows_accumulated)
        return rows_accumulated
    except HTTPError:
        if cached_rows is not None:
            return cached_rows
        raise


def fetch_instance(*, dataset_name: str, split: str, instance_id: str) -> dict[str, object]:
    for row in fetch_dataset_rows(dataset_name=dataset_name, split=split):
        record = row.get("row", {})
        if isinstance(record, dict) and record.get("instance_id") == instance_id:
            return record
    raise ValueError(f"instance {instance_id!r} not found in {dataset_name}:{split}")


def get_test_spec(*, instance: dict[str, object]):
    from swebench.harness.docker_build import get_test_specs_from_dataset

    return get_test_specs_from_dataset([instance])[0]


def create_logger(log_path: Path) -> logging.Logger:
    logger = logging.getLogger(f"swebench_harness.{log_path.stem}.{log_path.parent.name}")
    logger.handlers.clear()
    logger.setLevel(logging.INFO)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(log_path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    logger.propagate = False
    return logger


def close_logger(logger: logging.Logger) -> None:
    for handler in list(logger.handlers):
        handler.close()
        logger.removeHandler(handler)


def ensure_instance_container(*, instance: dict[str, object], run_id: str, log_dir: Path) -> tuple[str, dict[str, str]]:
    import docker
    from swebench.harness.docker_build import build_container

    spec = get_test_spec(instance=instance)
    logger = create_logger(log_dir / "instance_runtime.log")
    client = docker.from_env()
    try:
        container = build_container(
            test_spec=spec,
            client=client,
            run_id=run_id,
            logger=logger,
            nocache=False,
            force_rebuild=False,
        )
        return str(container.name), {
            "base_image": str(spec.base_image_key),
            "env_image": str(spec.env_image_key),
            "instance_image": str(spec.instance_image_key),
        }
    finally:
        close_logger(logger)
        close = getattr(client, "close", None)
        if callable(close):
            close()


def remove_container(container_name: str) -> None:
    subprocess.run(["docker", "rm", "-f", container_name], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def export_git_diff(*, container_name: str) -> str:
    result = subprocess.run(
        [
            "docker",
            "exec",
            container_name,
            "/bin/bash",
            "-lc",
            "cd /testbed && git diff --binary",
        ],
        check=True,
        text=True,
        capture_output=True,
    )
    return result.stdout
