# 2026-04-02 SWE-bench PASS_TO_PASS Baseline Incompatibility

## Context

在 `psf__requests-2317` 的一次真实 E2E 中，agent 产出了看起来正确的修复，但 official eval 结果仍然是 `resolved: false`。

最初的疑问是：

- agent 是否修错了 bug
- agent 运行环境和 official eval 环境是否不一致
- 当前 harness 是否错误使用了 SWE-bench

## What We Observed

从该次 run 的产物里，先得到三个直接事实：

- agent 收到的任务描述就是修复 `builtin_str(method)` 问题
- model patch 与数据集里的 gold patch 一致，都是把 `requests/sessions.py` 中的 `builtin_str(method)` 改成 `to_native_string(method)`，并删除未使用 import
- official eval 中目标测试已经通过，但最终仍然是 `resolved: false`

这说明问题不在“目标 bug 没修到”，而在评测的其它约束。

## Investigation

### 1. 先确认失败来自哪里

official eval 日志显示：

- `FAIL_TO_PASS` 全部通过
- `PASS_TO_PASS` 有 3 条失败

失败项是：

- `test_auth_is_stripped_on_redirect_off_host`
- `test_connect_timeout`
- `test_total_timeout_connect`

这一步把问题收窄成：当前评测环境里，存在和本次 patch 无关的回归失败。

### 2. 排除 agent 环境和 eval 环境不一致

接着检查 agent phase 和 eval phase 实际使用的环境来源。

结论是：

- agent phase 直接运行在 `manifest.json` 中记录的 `official_env_image`
- eval phase 的 instance image 也是从同一个 `official_env_image` 构建出来
- 这套 env image 中的 `testbed` 实际是 `Python 3.9.25`

因此这次问题不是：

- agent 在一个环境里修复
- eval 在另一个环境里判定

而是两边都共享了同一套官方 env image。

### 3. 用 baseline 检查环境是否合法

这里采用了更稳的判定标准：

- 不要因为 eval 中出现 `PASS_TO_PASS` 失败，就直接断言 harness 错了
- 先在同一套 official env image 里做 baseline
- baseline 不打 model patch，只应用官方 `test_patch`
- 如果 baseline 下 `PASS_TO_PASS` 仍然失败，才能说明当前环境本身不满足该 instance 的 benchmark 约束

baseline 结果很明确：

- `PASS_TO_PASS` 的同样 3 条测试在 baseline 下仍然失败
- `FAIL_TO_PASS` 的目标测试在 baseline 下失败，这符合预期

因此可以确认：

- 这不是 model patch 引入的回归
- 当前 official eval 环境本身就已经违反了 `PASS_TO_PASS`

## Failure Breakdown

这 3 条失败不是同一种原因，而是两类问题叠加。

### 1. Python / stdlib API incompatibility

`test_auth_is_stripped_on_redirect_off_host` 走到了老版本 vendored urllib3 的这段逻辑：

- `conn.getresponse(buffering=True)`

在当前 env image 的 `Python 3.9.25` 里，最小复现可以确认：

- `http.client.HTTPConnection.getresponse` 的签名是 `(self)`
- 传入 `buffering=True` 会报 `TypeError`

这说明至少有一部分失败，不是网络抖动，而是明确的 Python API 不兼容。

同时，`requests 2.4.3` 仓库自身在 `setup.py` 声明的支持范围是：

- Python 2.6
- Python 2.7
- Python 3.3
- Python 3.4

它并没有声明支持 Python 3.9。

### 2. Network semantics mismatch

另外两条失败：

- `test_connect_timeout`
- `test_total_timeout_connect`

都依赖 `TARPIT = http://10.255.255.1`，并期望得到 `ConnectTimeout`。

但在当前 Docker 网络中，实际行为是：

- 立即返回 `No route to host`
- 最终包装成 `ConnectionError`

这说明当前环境除了 Python API 兼容性问题外，还存在网络语义与测试前提不一致的问题。

## What We Checked About SWE-bench

进一步检查 `swebench` 的实现后，确认当前 harness 不是按 `instance_id -> frozen env metadata` 解析环境，而是按：

- `repo + version -> specs`

当前 `swebench` 内部通过 `MAP_REPO_VERSION_TO_SPECS` 维护这张映射表，再由 `specs` 生成环境脚本。

对 `psf/requests` 的 `2.4`，当前官方包里的 spec 是：

- `python = 3.9`
- `packages = pytest`
- `install = python -m pip install .`

继续追 upstream 历史后发现：

- `requests 2.4 -> python 3.9` 不是最近某个版本才引入的回归
- 它从 SWE-bench 公开仓库的早期实现开始就是这样

这使问题从“最近 harness 改坏了”收敛成：

- 这条 spec 是长期存在的设计选择
- 但它对该 instance 并没有形成足够强的、可重复的 benchmark 环境约束

## Conclusion

这次排查最终得到的结论不是“agent 修错了”，而是：

- 对 `psf__requests-2317` 来说，当前 SWE-bench official env image 在 baseline 下就无法满足 `PASS_TO_PASS`
- 因此该 instance 的 `resolved: false` 不能用来说明 model patch 错误
- 当前问题至少同时包含两类失配：
  - Python 3.9 与 `requests 2.4.3` 的 API 兼容性失配
  - Docker / 网络行为与测试前提的语义失配

本次排查中，最关键的证据不是“某个实现细节看起来可疑”，而是：

- baseline 在同一 official env image 下已经违反了 `PASS_TO_PASS`

这足以说明问题在 benchmark 环境解释或环境约束本身，而不在本次 agent patch。

## Follow-up Direction

这次结论只文档化问题，不做特例修复。

后续如果继续处理，方向应该是：

- 把 baseline sanity check 作为 benchmark 使用前的必要验证
- 在 harness 层明确区分“patch 引入的回归”和“official env baseline 已不合法”
- 继续把环境语义当作 benchmark 的一部分来审视，而不是默认其永远正确
