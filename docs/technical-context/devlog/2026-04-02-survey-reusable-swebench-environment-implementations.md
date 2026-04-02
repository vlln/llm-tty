## Context

The current SWE-bench harness in this repo reuses the official SWE-bench env image, but still leaves repository activation largely to the agent.

That raises the wrong design question.

The target is not to invent a custom activation strategy. The target is to minimize self-implementation and align with the standard ecosystem around SWE-bench.

So the first step is to inventory what already exists and should likely be reused.

## Survey

### 1. Official SWE-bench already provides execution-oriented environment preparation

The official harness is not just a scorer. It already exposes environment and image preparation primitives:

- `build_base_images`
- `get_env_configs_to_build`
- `build_env_images`
- `build_instance_images`

The official documentation explicitly frames SWE-bench as a Docker-based execution environment rather than a patch diff checker.

Relevant references:

- SWE-bench harness API: `https://www.swebench.com/SWE-bench/api/harness/`
- SWE-bench evaluation guide: `https://www.swebench.com/SWE-bench/guides/evaluation/`
- SWE-bench quickstart: `https://www.swebench.com/SWE-bench/guides/quickstart/`

What this means:

- image building and caching are already a solved layer in the official stack
- we should not independently re-create image preparation logic beyond thin orchestration

### 2. SWE-agent treats environment setup and caching as first-class infrastructure

SWE-agent does not rely on the model to bootstrap every task environment from scratch.

Its public docs and changelog show:

- task-environment caching via `--cache_task_images`
- explicit environment setup support via `environment_setup`
- task image names derived from repo, base commit, and setup config

Relevant references:

- SWE-agent changelog (`--cache_task_images`): `https://swe-agent.com/latest/installation/changelog/`
- SWE-agent environment reference: `https://swe-agent.com/0.7/reference/env/`

What this means:

- mainstream SWE-bench agents already treat "clone/install/setup/cache" as runtime infrastructure
- leaving repo activation fully to the model is not the standard practice

### 3. mini-SWE-agent also exposes environment backends and startup hooks

mini-SWE-agent documentation shows:

- multiple environment backends (`local`, `docker`, `singularity`, `swerex_docker`)
- isolated backends recommended for SWE-bench evaluation
- `env_startup_command` support for running setup commands before the agent starts

Relevant references:

- Environments: `https://mini-swe-agent.com/latest/advanced/environments/`
- SWE-bench usage: `https://mini-swe-agent.com/latest/usage/swebench/`

What this means:

- even the "minimal" branch of the SWE-agent ecosystem still treats environment startup as a supported system feature
- the minimality target is agent-control simplicity, not "force the model to rediscover setup every time"

### 4. OpenHands benchmarks also treat runtime/image preparation as a reusable layer

OpenHands benchmarks documentation shows:

- two workspace types: local Docker workspace and remote workspace
- local images built on demand
- remote evaluation requiring pre-built images
- selective image layering for SWE-bench edge cases such as `sphinx-doc`

Relevant references:

- OpenHands benchmarks README: `https://github.com/OpenHands/benchmarks`
- Docker sandbox docs: `https://docs.openhands.dev/openhands/usage/sandboxes/docker`

What this means:

- OpenHands also pushes environment readiness into the benchmark/runtime layer
- repo-specific or benchmark-specific environment quirks are handled by image preparation, not left entirely to the agent policy

## Conclusion

There is already a clear ecosystem pattern:

- official SWE-bench owns image-oriented execution semantics
- benchmark agents own environment startup, setup reuse, and caching
- repo activation is generally treated as infrastructure, not as a reasoning tax on every run

Therefore, the current llm-tty SWE-bench harness is under-reusing the existing ecosystem.

The gap is not "we need a better custom setup design".
The gap is "we need to choose which existing setup model to align with, then only write the thinnest integration layer".

## Immediate Design Implication

Before any new implementation work, choose one of these alignment targets:

1. Official SWE-bench only:
   reuse official image/build machinery as far as possible, but keep a very thin agent runtime
2. SWE-agent-style task environment:
   add explicit setup + cached task environments
3. OpenHands-style workspace/runtime:
   align with prebuilt workspace images and benchmark runtime conventions

The next step should be comparative selection, not custom environment invention.
