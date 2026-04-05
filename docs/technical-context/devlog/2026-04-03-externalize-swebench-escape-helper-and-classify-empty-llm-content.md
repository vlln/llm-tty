## Context

一次新的 batch run 暴露了两个问题：

- `attach-swebench-instance.sh` 仍然通过 shell 字符串拼接生成 helper 脚本，导致 `escape` 注入时再次出现语法错误
- 上游模型网关返回了合法 JSON，但 `choices[0].message` 中没有 `content`，之前只会被归类为笼统的 `unexpected response payload`

## Change

- 将 swebench tell/escape helper 抽成独立文件 `attach-swebench-helper.sh`
- launcher 改为通过 `docker cp` 将 helper 注入容器，再用软链接暴露 `escape`
- batch 输入 snapshot 现在会一并复制该 helper，保证 run 目录自洽
- `LLMClient` 将缺失 `message.content` 的响应单独识别为 `empty assistant content`

## Result

- swebench launcher 不再依赖大段内联脚本拼接来生成 helper
- `escape` 相关故障更容易被定位到真实 helper 文件
- 上游“空 assistant 响应”不再和其他 payload 结构错误混在一起
