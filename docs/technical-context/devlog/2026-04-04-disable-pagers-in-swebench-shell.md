## Context

一次 batch run 中，主线程卡在 `as_completed(futures)`，表面看像 `run_batch` 自己挂住。

复盘 session 发现真正的问题是：

- `pallets__flask-4992` 没有正常结束
- agent 在 shell 中执行 `git diff -- ...`
- 该命令把输出切进 pager，session 停在前台 pager 中，没有返回普通 shell prompt

于是对应 worker 永远不完成，主线程持续等待剩余 future。

## Change

- 在 swebench attach launcher 中显式禁用 pager：
  - `GIT_PAGER=cat`
  - `PAGER=cat`
  - `LESS=`

## Result

- `git diff`、`git show` 等命令默认不再进入 pager
- agent 更不容易被前台 pager 卡住
- batch runner 不会因为单个 worker 被 pager 吞掉而长时间卡在 `as_completed`
