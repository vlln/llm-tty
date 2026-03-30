# 2026-03-29 global launch script

## 背景

项目原本主要通过 `python3 -m llm_tty.main` 启动，不方便在任意目录直接调用。

## 变更

- 新增 `bin/llm-tty`
- 脚本通过 `PYTHONPATH` 指向仓库根目录
- 脚本不切换当前目录，前台 shell 继续继承用户启动时所在目录

## 结果

可以把 `bin/llm-tty` 软链接到 `PATH`，然后在任意目录执行 `llm-tty`。
