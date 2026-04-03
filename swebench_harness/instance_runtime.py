from __future__ import annotations

import json
import logging
import subprocess
from pathlib import Path
from typing import Any


def fetch_dataset_rows(*, dataset_name: str, split: str) -> list[dict[str, Any]]:
    from datasets import load_dataset

    dataset = load_dataset(dataset_name, split=split)
    return [dict(row) for row in dataset]


def fetch_instance(*, dataset_name: str, split: str, instance_id: str) -> dict[str, Any]:
    for row in fetch_dataset_rows(dataset_name=dataset_name, split=split):
        if str(row.get("instance_id")) == instance_id:
            return row
    raise SystemExit(f"SWE-bench instance not found: {instance_id}")


def get_test_spec(*, instance: dict[str, Any], namespace: str | None = None):
    from swebench.harness.docker_build import get_test_specs_from_dataset

    return get_test_specs_from_dataset([instance], namespace=namespace)[0]


def _create_logger(log_path: Path) -> logging.Logger:
    logger = logging.getLogger(f"swebench-instance-runtime:{log_path}")
    logger.handlers.clear()
    logger.setLevel(logging.INFO)
    logger.propagate = False

    log_path.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(log_path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))
    logger.addHandler(handler)
    return logger


def ensure_instance_container(
    *,
    instance: dict[str, Any],
    run_id: str,
    log_dir: Path,
    namespace: str | None = None,
    force_rebuild: bool = False,
) -> tuple[str, dict[str, str]]:
    import docker
    from swebench.harness.docker_build import build_container

    test_spec = get_test_spec(instance=instance, namespace=namespace)
    client = docker.from_env()
    logger = _create_logger(log_dir / "instance_runtime.log")
    container = build_container(
        test_spec=test_spec,
        client=client,
        run_id=run_id,
        logger=logger,
        nocache=False,
        force_rebuild=force_rebuild,
    )
    return container.name, {
        "base_image": test_spec.base_image_key,
        "env_image": test_spec.env_image_key,
        "instance_image": test_spec.instance_image_key,
        "install_repo_script": test_spec.install_repo_script,
    }


def remove_container(container_name: str) -> None:
    subprocess.run(
        ["docker", "rm", "-f", container_name],
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def export_git_diff(*, container_name: str, repo_path: str = "/testbed") -> str:
    command = [
        "docker",
        "exec",
        container_name,
        "git",
        "-C",
        repo_path,
        "diff",
        "--binary",
    ]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout


def write_predictions_jsonl(*, record_path: Path, record: dict[str, Any]) -> None:
    record_path.write_text(json.dumps(record, ensure_ascii=False) + "\n", encoding="utf-8")
