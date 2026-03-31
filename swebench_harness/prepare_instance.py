from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import urllib.parse
import urllib.request


DATASET_SERVER = "https://datasets-server.huggingface.co"


def dataset_alias(dataset_name: str) -> str:
    return dataset_name.split("/")[-1].replace("-", "_")


def fetch_instance(*, dataset_name: str, split: str, instance_id: str) -> dict[str, object]:
    query = urllib.parse.urlencode(
        {
            "dataset": dataset_name,
            "config": "default",
            "split": split,
        }
    )
    url = f"{DATASET_SERVER}/first-rows?{query}"
    with urllib.request.urlopen(url, timeout=60) as response:
        data = json.load(response)
    for row in data.get("rows", []):
        record = row.get("row", {})
        if isinstance(record, dict) and record.get("instance_id") == instance_id:
            return record
    raise ValueError(f"instance {instance_id!r} not found in {dataset_name}:{split}")


def clone_repo(*, repo: str, base_commit: str, repo_dir: Path) -> None:
    repo_dir.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["git", "clone", "--filter=blob:none", f"https://github.com/{repo}.git", str(repo_dir)],
        check=True,
        text=True,
        capture_output=True,
    )
    subprocess.run(["git", "-C", str(repo_dir), "checkout", "-q", base_commit], check=True)


def write_agent_inputs(*, instance: dict[str, object], output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    allowed_agent_fields = {
        "instance_id": str(instance["instance_id"]),
        "repo": str(instance["repo"]),
        "base_commit": str(instance["base_commit"]),
        "problem_statement": str(instance["problem_statement"]),
    }
    eval_fields = {
        "instance_id": str(instance["instance_id"]),
        "repo": str(instance["repo"]),
        "base_commit": str(instance["base_commit"]),
        "problem_statement": str(instance["problem_statement"]),
        "test_patch": str(instance["test_patch"]),
        "FAIL_TO_PASS": str(instance["FAIL_TO_PASS"]),
        "PASS_TO_PASS": str(instance["PASS_TO_PASS"]),
        "patch": str(instance["patch"]),
    }
    (output_dir / "problem_statement.txt").write_text(allowed_agent_fields["problem_statement"] + "\n", encoding="utf-8")
    (output_dir / "agent_input.json").write_text(json.dumps(allowed_agent_fields, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (output_dir / "eval_metadata.json").write_text(json.dumps(eval_fields, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Prepare one strict SWE-bench instance for agent-only inference.")
    parser.add_argument("--instance-id", required=True, help="SWE-bench instance id.")
    parser.add_argument("--dataset-name", default="princeton-nlp/SWE-bench_Lite", help="Official dataset name.")
    parser.add_argument("--split", default="test", help="Dataset split.")
    parser.add_argument("--output-dir", required=True, help="Directory where the repo and metadata will be written.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    output_dir = Path(args.output_dir).resolve()
    instance = fetch_instance(dataset_name=args.dataset_name, split=args.split, instance_id=args.instance_id)
    repo_dir = output_dir / "repo"
    if repo_dir.exists():
        raise SystemExit(f"output repo already exists: {repo_dir}")
    clone_repo(repo=str(instance["repo"]), base_commit=str(instance["base_commit"]), repo_dir=repo_dir)
    write_agent_inputs(instance=instance, output_dir=output_dir)
    manifest_record = {
        "instance_id": str(instance["instance_id"]),
        "repo": str(repo_dir),
        "problem_statement_file": str(output_dir / "problem_statement.txt"),
        "dataset_name": args.dataset_name,
        "split": args.split,
    }
    (output_dir / "manifest.json").write_text(json.dumps(manifest_record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
