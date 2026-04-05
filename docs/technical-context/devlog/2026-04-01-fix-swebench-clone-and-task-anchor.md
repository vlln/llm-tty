# 2026-04-01 Fix SWE-bench Clone And Task Anchor

## Issues

Two concrete problems showed up in a real SWE-bench run:

1. The prepared repo used `git clone --shared`, which left `.git/objects/info/alternates` pointing at the host-side cache path.
   Inside the agent container that absolute path did not exist, so git operations such as checkout and status became unreliable.
2. After context compaction, the original SWE task description could disappear from `context.jsonl`.
   The first user task was treated like ordinary history and could be summarized away.

## Fixes

- changed repo preparation to use `git clone --reference-if-able <cache> --dissociate ...`
- this still reuses the local cache for speed, but produces a self-contained working repo
- pinned the first user task as an anchor in `ContextManager`
- strengthened the SWE compact prompt so the summary keeps task, findings, changes, verification, and blockers
- added SWE SYSTEM few-shot examples for comment-style thinking and `escape "report"`

## Result

- the repo remains usable inside the container without host-path alternates
- the original task prompt stays visible across compaction
- SWE prompt guidance is clearer about safe shell reasoning and explicit completion
