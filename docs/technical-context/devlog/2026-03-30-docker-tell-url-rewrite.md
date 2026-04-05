# 2026-03-30 docker tell URL rewrite

## 问题

当 `LLM_TTY_TELL_URL` 配成 `http://127.0.0.1:<port>` 或 `http://localhost:<port>` 时，本地 shell 可以直接访问宿主 tell server，但 docker 容器里的 `127.0.0.1` 只指向容器自身。

结果是容器内执行 `tell` 时会报：

- `ConnectionRefusedError`
- `urllib.error.URLError: <urlopen error [Errno 111] Connection refused>`

## 本次修复

- `start-docker.sh` 在容器启动后读取该容器所属网络的 gateway
- 如果 `LLM_TTY_TELL_URL` 的 host 是 `127.0.0.1` / `localhost` / `0.0.0.0`
- 则在注入容器环境前，把该 URL 的 host 改写成容器可达的宿主 gateway 地址

## 结果

- `LLM_TTY_TELL_URL` 仍然保持为唯一真值
- docker launcher 负责把这个真值映射成“容器内可达”的等价地址
- 本地 shell 和 docker shell 可以继续共享同一个外部 tell URL 入口约定
