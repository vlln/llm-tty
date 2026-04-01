from __future__ import annotations

import argparse
import importlib
import json
from pathlib import Path
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from urllib.error import HTTPError

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

DATASET_SERVER = "https://datasets-server.huggingface.co"
ROWS_PAGE_SIZE = 100
MAX_FETCH_RETRIES = 3
PROJECT_ROOT = Path(__file__).resolve().parent.parent
CACHE_ROOT = PROJECT_ROOT / "swebench_harness" / "cache" / "repos"
DATASET_CACHE_ROOT = PROJECT_ROOT / "swebench_harness" / "cache" / "datasets"


def fetch_json(url: str) -> dict[str, object]:
    for attempt in range(MAX_FETCH_RETRIES):
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                data = json.load(response)
            if not isinstance(data, dict):
                raise ValueError("dataset server returned a non-object payload")
            return data
        except HTTPError as exc:
            if exc.code not in {429, 500, 502, 503, 504} or attempt == MAX_FETCH_RETRIES - 1:
                raise
            last_error = exc
            time.sleep(1.5 * (attempt + 1))
    raise last_error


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
    rows: list[dict[str, object]] = []
    for row in data:
        if isinstance(row, dict):
            rows.append(row)
    return rows


def write_dataset_rows_cache(*, dataset_name: str, split: str, rows: list[dict[str, object]]) -> None:
    cache_path = dataset_cache_path(dataset_name=dataset_name, split=split)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def fetch_dataset_rows(*, dataset_name: str, split: str, prefer_cache: bool = True) -> list[dict[str, object]]:
    cached_rows = load_cached_dataset_rows(dataset_name=dataset_name, split=split)
    if cached_rows is not None and prefer_cache:
        return cached_rows

    offset = 0
    rows_accumulated: list[dict[str, object]] = []
    try:
        while True:
            query = urllib.parse.urlencode({"dataset": dataset_name, "config": "default", "split": split, "offset": offset, "length": ROWS_PAGE_SIZE})
            data = fetch_json(f"{DATASET_SERVER}/rows?{query}")
            rows = data.get("rows", [])
            if not isinstance(rows, list) or not rows:
                break
            for row in rows:
                if isinstance(row, dict):
                    rows_accumulated.append(row)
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


def repo_cache_dir(repo: str) -> Path:
    return CACHE_ROOT / f"{repo.replace('/', '__')}.git"


def ensure_repo_cache(*, repo: str, cache_dir: Path) -> None:
    cache_dir.parent.mkdir(parents=True, exist_ok=True)
    if cache_dir.exists():
        subprocess.run(["git", "-C", str(cache_dir), "remote", "update", "--prune"], check=True)
        return
    subprocess.run(["git", "clone", "--mirror", f"https://github.com/{repo}.git", str(cache_dir)], check=True, text=True, capture_output=True)


def clone_repo(*, repo: str, base_commit: str, repo_dir: Path, cache_dir: Path | None = None) -> None:
    repo_dir.parent.mkdir(parents=True, exist_ok=True)
    if cache_dir is not None:
        ensure_repo_cache(repo=repo, cache_dir=cache_dir)
        subprocess.run(
            [
                "git",
                "clone",
                "--no-checkout",
                "--reference-if-able",
                str(cache_dir),
                "--dissociate",
                f"https://github.com/{repo}.git",
                str(repo_dir),
            ],
            check=True,
            text=True,
            capture_output=True,
        )
    else:
        subprocess.run(["git", "clone", "--filter=blob:none", f"https://github.com/{repo}.git", str(repo_dir)], check=True, text=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo_dir), "checkout", "-q", base_commit], check=True)


def write_agent_inputs(*, instance: dict[str, object], output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    problem_statement = str(instance["problem_statement"])
    agent_fields = {k: str(instance[k]) for k in ("instance_id", "repo", "base_commit", "problem_statement")}
    eval_fields = {**agent_fields, **{k: str(instance[k]) for k in ("test_patch", "FAIL_TO_PASS", "PASS_TO_PASS", "patch")}}
    
    (output_dir / "problem_statement.txt").write_text(problem_statement + "\n", encoding="utf-8")
    (output_dir / "agent_input.json").write_text(json.dumps(agent_fields, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (output_dir / "eval_metadata.json").write_text(json.dumps(eval_fields, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def normalize_namespace(namespace: str | None) -> str | None:
    if namespace is None:
        return None
    value = namespace.strip()
    return None if value in {"", "none"} else value


def resolve_official_env_image(*, instance: dict[str, object], namespace: str | None) -> str | None:
    return resolve_official_image_keys(instance=instance, namespace=namespace)["env_image"]


def resolve_official_image_keys(*, instance: dict[str, object], namespace: str | None) -> dict[str, str]:
    try:
        docker_build = importlib.import_module("swebench.harness.docker_build")
        get_test_specs_from_dataset = getattr(docker_build, "get_test_specs_from_dataset")
    except (ImportError, AttributeError):
        raise RuntimeError("official `swebench` package with harness helpers is required to resolve the env image")

    specs = get_test_specs_from_dataset([instance], namespace=normalize_namespace(namespace))
    if not specs:
        raise RuntimeError(f"official SWE-bench harness returned no test spec for instance {instance.get('instance_id')!r}")
    env_image = getattr(specs[0], "env_image_key", None)
    instance_image = getattr(specs[0], "instance_image_key", None)
    if not env_image:
        raise RuntimeError(f"official SWE-bench harness returned no env image key for instance {instance.get('instance_id')!r}")
    if not instance_image:
        raise RuntimeError(f"official SWE-bench harness returned no instance image key for instance {instance.get('instance_id')!r}")
    return {"env_image": str(env_image), "instance_image": str(instance_image)}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Prepare one strict SWE-bench instance for agent-only inference.")
    parser.add_argument("--instance-id", required=True, help="SWE-bench instance id.")
    parser.add_argument("--dataset-name", default="princeton-nlp/SWE-bench_Lite", help="Official dataset name.")
    parser.add_argument("--split", default="test", help="Dataset split.")
    parser.add_argument("--namespace", help='Optional SWE-bench image namespace used when resolving the official env image. Use "none" for local image keys.')
    parser.add_argument("--output-dir", required=True, help="Directory where the repo and metadata will be written.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    output_dir = Path(args.output_dir).resolve()
    instance = fetch_instance(dataset_name=args.dataset_name, split=args.split, instance_id=args.instance_id)
    repo_dir = output_dir / "repo"
    
    if repo_dir.exists():
        raise SystemExit(f"output repo already exists: {repo_dir}")
        
    clone_repo(repo=str(instance["repo"]), base_commit=str(instance["base_commit"]), repo_dir=repo_dir, cache_dir=repo_cache_dir(str(instance["repo"])))
    write_agent_inputs(instance=instance, output_dir=output_dir)
    official_env_image = resolve_official_env_image(instance=instance, namespace=args.namespace)
    
    manifest_record = {
        "instance_id": str(instance["instance_id"]),
        "repo": str(repo_dir),
        "problem_statement_file": str(output_dir / "problem_statement.txt"),
        "dataset_name": args.dataset_name,
        "split": args.split,
        "official_env_image": official_env_image,
    }
    (output_dir / "manifest.json").write_text(json.dumps(manifest_record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
