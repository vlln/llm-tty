from __future__ import annotations

import argparse
import importlib
import json
import os
import shlex
import subprocess
import sys
from datetime import datetime
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from swebench_harness.prepare_instance import fetch_dataset_rows, fetch_instance, resolve_official_image_keys


PROJECT_ROOT = Path(__file__).resolve().parent.parent
OFFICIAL_IMAGE_TAG = "latest"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Prepare one SWE-bench instance, run llm-tty, then hand the patch to the official SWE-bench harness.")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--instance-id", help="SWE-bench instance id.")
    target.add_argument("--list-instances", action="store_true", help="List available instances for the selected dataset and exit.")
    parser.add_argument("--limit", type=int, help="Maximum number of instances printed by --list-instances. Defaults to all instances in an interactive terminal and 50 otherwise.")
    parser.add_argument("--work-dir", help="Working directory for prepared repo, exported patch, and predictions. Defaults to a fresh directory under swebench_harness/runs/.")
    parser.add_argument("--dataset-name", default="princeton-nlp/SWE-bench_Lite", help="Official dataset name.")
    parser.add_argument("--split", default="test", help="Dataset split.")
    parser.add_argument("--model-name", help="Optional model_name_or_path override written into predictions.")
    parser.add_argument("--run-id", help="Official SWE-bench evaluation run id. Defaults to llm-tty-<instance_id>.")
    parser.add_argument("--max-workers", default="1", help="Value forwarded to the official harness.")
    parser.add_argument("--timeout", help="Optional per-instance timeout in seconds for the official harness.")
    parser.add_argument("--eval-mode", choices=("auto", "remote", "local-build"), default="auto", help='Official eval mode. "auto" prefers local-build when Docker is available; "local-build" maps to "--namespace none".')
    parser.add_argument("--official-arg", action="append", default=[], help="Extra raw argument token forwarded to official_eval.py. Repeat as needed.")
    parser.add_argument("--skip-eval", action="store_true", help="Only prepare the instance and run the agent; do not invoke the official harness.")
    return parser.parse_args()


def load_dotenv(dotenv_path: Path) -> None:
    if not dotenv_path.exists():
        return
    for line in dotenv_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"): continue
        if line.startswith("export "): line = line[7:].strip()
        if "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


def iter_instances(*, dataset_name: str, split: str):
    for row in fetch_dataset_rows(dataset_name=dataset_name, split=split):
        record = row.get("row", {})
        if isinstance(record, dict):
            yield record


def write_list_output(lines: list[str]) -> None:
    text = "\n".join(lines)
    if text:
        text += "\n"
    if not sys.stdout.isatty():
        sys.stdout.write(text)
        return

    pager = os.environ.get("PAGER", "less -FRX")
    try:
        subprocess.run(shlex.split(pager), input=text, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        sys.stdout.write(text)


def print_instance_list(*, dataset_name: str, split: str, limit: int) -> int:
    lines: list[str] = []
    for count, record in enumerate(iter_instances(dataset_name=dataset_name, split=split)):
        if count >= limit: break
        title = str(record.get("problem_statement", "")).splitlines()[0]
        lines.append(f"{record['instance_id']}\t{record['repo']}\t{title}")
    write_list_output(lines)
    return 0


def resolve_list_limit(limit: int | None) -> int:
    if limit is not None:
        return limit
    return sys.maxsize if sys.stdout.isatty() else 50


def default_work_dir(instance_id: str) -> Path:
    runs_dir = PROJECT_ROOT / "swebench_harness" / "runs"
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    base_name = f"{instance_id}-{stamp}"
    candidate = runs_dir / base_name
    suffix = 2
    while candidate.exists():
        candidate = runs_dir / f"{base_name}-{suffix}"
        suffix += 1
    return candidate


def build_paths(instance_id: str, work_dir: str | None) -> dict[str, Path]:
    base = Path(work_dir).resolve() if work_dir else default_work_dir(instance_id)
    return {
        "work_dir": base,
        "repo": base / "repo",
        "problem_statement": base / "problem_statement.txt",
        "patch": base / "model.patch",
        "prediction": base / "prediction.json",
        "predictions_jsonl": base / "predictions.jsonl",
    }


def build_prepare_command(args: argparse.Namespace, paths: dict[str, Path]) -> list[str]:
    command = [
        sys.executable, str(PROJECT_ROOT / "swebench_harness" / "prepare_instance.py"),
        "--instance-id", args.instance_id, "--dataset-name", args.dataset_name,
        "--split", args.split, "--output-dir", str(paths["work_dir"]),
    ]
    return command


def build_run_instance_command(args: argparse.Namespace, paths: dict[str, Path], image: str) -> list[str]:
    command = [
        sys.executable, str(PROJECT_ROOT / "swebench_harness" / "run_instance.py"),
        "--repo", str(paths["repo"]), "--problem-statement-file", str(paths["problem_statement"]),
        "--patch-output", str(paths["patch"]), "--image", image,
        "--instance-id", args.instance_id, "--predictions-output", str(paths["prediction"]),
    ]
    if args.model_name: command.extend(["--model-name", args.model_name])
    return command


def build_jsonl_command(paths: dict[str, Path]) -> list[str]:
    return [
        sys.executable, "-c",
        f"import json, pathlib; record = json.loads(pathlib.Path({str(paths['prediction'])!r}).read_text('utf-8')); "
        f"pathlib.Path({str(paths['predictions_jsonl'])!r}).write_text(json.dumps(record, ensure_ascii=False) + '\\n', 'utf-8')"
    ]


def build_official_eval_command(args: argparse.Namespace, paths: dict[str, Path]) -> list[str]:
    eval_mode = resolve_eval_mode(
        args.eval_mode,
        dataset_name=args.dataset_name,
        split=args.split,
        instance_id=args.instance_id,
    )
    command = [
        sys.executable, str(PROJECT_ROOT / "swebench_harness" / "official_eval.py"),
        "--dataset-name", args.dataset_name, "--split", args.split,
        "--predictions-path", str(paths["predictions_jsonl"]),
        "--run-id", args.run_id or f"llm-tty-{args.instance_id}",
        "--instance-id", args.instance_id, "--max-workers", str(args.max_workers),
    ]
    if args.timeout: command.extend(["--timeout", str(args.timeout)])
    if eval_mode == "local-build": command.extend(["--namespace", "none"])
    command.extend(args.official_arg)
    return command


def docker_is_available() -> bool:
    try:
        result = subprocess.run(
            ["docker", "info"],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        return False
    return result.returncode == 0


def docker_image_exists(image_key: str) -> bool:
    try:
        result = subprocess.run(
            ["docker", "image", "inspect", image_key],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        return False
    return result.returncode == 0


def ensure_official_env_image(*, dataset_name: str, split: str, instance_id: str, image_key: str) -> None:
    if docker_image_exists(image_key):
        return

    try:
        docker_module = importlib.import_module("docker")
        docker_build = importlib.import_module("swebench.harness.docker_build")
        build_env_images = getattr(docker_build, "build_env_images")
    except (ImportError, AttributeError) as exc:
        raise RuntimeError("official `swebench` package with docker build helpers is required to prepare the env image") from exc

    instance = fetch_instance(dataset_name=dataset_name, split=split, instance_id=instance_id)
    client = docker_module.from_env()
    try:
        _, failed = build_env_images(
            client,
            [instance],
            max_workers=1,
            instance_image_tag=OFFICIAL_IMAGE_TAG,
            env_image_tag=OFFICIAL_IMAGE_TAG,
        )
    finally:
        close = getattr(client, "close", None)
        if callable(close):
            close()

    if image_key in failed or not docker_image_exists(image_key):
        raise RuntimeError(f"official SWE-bench failed to prepare env image: {image_key}")


def resolve_eval_mode(eval_mode: str, *, dataset_name: str | None = None, split: str | None = None, instance_id: str | None = None) -> str:
    if eval_mode != "auto":
        return eval_mode
    if not docker_is_available():
        return "remote"
    if not dataset_name or not split or not instance_id:
        return "local-build"

    try:
        instance = fetch_instance(dataset_name=dataset_name, split=split, instance_id=instance_id)
        local_keys = resolve_official_image_keys(instance=instance, namespace="none")
        if docker_image_exists(local_keys["instance_image"]) or docker_image_exists(local_keys["env_image"]):
            return "local-build"

        remote_keys = resolve_official_image_keys(instance=instance, namespace="swebench")
        if docker_image_exists(remote_keys["instance_image"]) or docker_image_exists(remote_keys["env_image"]):
            return "remote"
    except Exception:
        return "local-build"

    return "local-build"


def read_manifest(paths: dict[str, Path]) -> dict[str, object]:
    return json.loads((paths["work_dir"] / "manifest.json").read_text(encoding="utf-8"))

def has_empty_model_patch(paths: dict[str, Path]) -> bool:
    patch_path = paths["patch"]
    if patch_path.exists():
        return patch_path.read_text(encoding="utf-8").strip() == ""

    prediction_path = paths["prediction"]
    if not prediction_path.exists():
        return False
    try:
        record = json.loads(prediction_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return False
    return str(record.get("model_patch", "")).strip() == ""


def main() -> int:
    load_dotenv(PROJECT_ROOT / ".env")
    args = parse_args()
    if args.list_instances:
        return print_instance_list(
            dataset_name=args.dataset_name,
            split=args.split,
            limit=resolve_list_limit(args.limit),
        )

    paths = build_paths(args.instance_id, args.work_dir)
    paths["work_dir"].mkdir(parents=True, exist_ok=True)

    prepare_command = build_prepare_command(args, paths)
    if (return_code := subprocess.run(prepare_command, check=False, cwd=PROJECT_ROOT).returncode) != 0:
        return return_code

    manifest = read_manifest(paths)
    agent_image = str(manifest.get("official_env_image") or "")
    if not agent_image:
        raise SystemExit("manifest is missing official_env_image")
    ensure_official_env_image(
        dataset_name=args.dataset_name,
        split=args.split,
        instance_id=args.instance_id,
        image_key=agent_image,
    )

    for command in (build_run_instance_command(args, paths, agent_image), build_jsonl_command(paths)):
        if (return_code := subprocess.run(command, check=False, cwd=PROJECT_ROOT).returncode) != 0:
            return return_code

    if has_empty_model_patch(paths):
        print(
            f"[run_pipeline] Empty patch produced for {args.instance_id}; skip official eval. "
            f"Inspect run artifacts under {paths['work_dir']}.",
            file=sys.stderr,
        )
        return 3

    if args.skip_eval:
        return 0

    return subprocess.run(build_official_eval_command(args, paths), check=False, cwd=paths["work_dir"]).returncode


if __name__ == "__main__":
    raise SystemExit(main())
