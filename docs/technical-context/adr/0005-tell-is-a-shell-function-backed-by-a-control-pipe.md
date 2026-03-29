# ADR 0005: `tell` 作为 shell function，通过控制管道通知宿主

## 状态

Superseded by ADR 0006

## 背景

ADR 0004 确立了 `tell` 是唯一的人机切换命令，但早期实现仍然由 runtime 直接检查 LLM 文本是否形如 `tell "..."`。

这种做法有两个问题：

- `tell` 不是真正存在于 tty 中的命令，模型与真实 shell 环境不一致
- 一旦模型把 `tell "..."` 当成普通命令执行，就会出现 shell 报错与宿主拦截并存的混乱行为

项目目标是让 LLM 面对尽量真实的终端，因此 `tell` 应该存在于 shell runtime 中，而不是只存在于宿主代码的字符串判断里。

## 决策

启动 session 时，宿主进程为交互式 `bash` 注入一段 runtime rcfile，其中定义 shell function：

```bash
tell() {
  local message="$*"
  printf 'TELL\t%s\n' "$message" >&${LLM_TTY_CONTROL_FD}
}
```

同时，宿主在 pty 之外额外创建一条控制管道：

- shell 中的 `tell` 把消息写入 `LLM_TTY_CONTROL_FD`
- `PTYBridge` 同时监听 pty master 和控制管道
- runtime 读取到 `tell` 控制事件后，更新 TUI 状态并等待用户输入

控制流变为：

`LLM 输出 -> shell 执行 tell -> control pipe -> runtime -> TUI`

而不是：

`LLM 输出 -> runtime 直接解析 tell 字符串 -> TUI`

## 结果

优点：

- `tell` 成为真正存在于 tty 内的命令
- shell 输出和控制信号分离，不污染普通终端文本
- 模型面对的环境更接近真实终端

代价：

- `PTYBridge` 需要维护额外 fd 和控制事件解析
- 当前注入方案与 `bash --rcfile` 绑定，其他 shell 需要单独适配
