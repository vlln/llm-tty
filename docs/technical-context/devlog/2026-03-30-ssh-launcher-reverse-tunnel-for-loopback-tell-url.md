# 2026-03-30 ssh launcher reverse tunnel for loopback tell url

## 背景

当 `LLM_TTY_TELL_URL` 配成 `http://127.0.0.1:<port>` 时，本地 shell 可以直接访问宿主 tell server，但远端 SSH shell 里的 `127.0.0.1` 指向远端自己。

此前 `start-ssh.sh` 只是把原始 `LLM_TTY_TELL_URL` 原样导出到远端环境，因此远端 `tell` 会直接连接失败。

## 修复

- `start-ssh.sh` 现在会识别 loopback tell URL:
  - `127.0.0.1`
  - `localhost`
  - `0.0.0.0`
- 对这些地址，launcher 自动增加 `ssh -R`
- 同时把远端环境里的 `LLM_TTY_TELL_URL` 改写成远端 `127.0.0.1:<port>`

## 结果

- 本地默认 tell server 无需额外公网暴露，也能被远端 shell 内的 `tell` 使用
- 非 loopback URL 仍保持原样，不强行建立反向转发
