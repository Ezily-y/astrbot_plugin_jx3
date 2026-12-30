# 合入原项目的后续更新

本仓库保留了原项目的提交历史，因此可以正常合并上游更新，同时保留本分支的改动。默认分支是 `main`。

- `origin`：自己的仓库 `https://github.com/Ezily-y/astrbot_plugin_jx3.git`
- `upstream`：原项目 `https://github.com/qsc20001102/astrbot_plugin_jx3.git`

## 首次准备

在源码工作目录操作，不要在机器人运行目录中直接合并。

```bash
git clone https://github.com/Ezily-y/astrbot_plugin_jx3.git
cd astrbot_plugin_jx3
git remote add upstream https://github.com/qsc20001102/astrbot_plugin_jx3.git
git remote -v
```

如果已经配置 `upstream`，无需重复添加。

## 每次同步

先提交或暂存自己尚未保存的源码修改，让工作区保持干净。以下同步分支名中的日期每次换成实际日期。

```bash
git switch main
git pull --ff-only origin main
git fetch upstream
git switch -c codex/sync-upstream-20261105
git merge upstream/main
```

- 没有冲突：Git 自动保留双方不冲突的修改。
- 有冲突：用 `git status` 查看文件，逐一合并双方需要保留的内容，删除冲突标记。处理完成后 `git add` 对应文件并 `git commit`。
- 如果决定暂不处理本次冲突，可用 `git merge --abort` 放弃本次合并。

本分支与上游都可能修改 `main.py`、`core/message.py`、团队模块、配置和文档。处理时需要保留上游新增查询/接口适配，也保留本分支的本地渲染入口、聚焦解析和共享范围。不要单纯整份选择一边覆盖另一边。版本号及仓库地址也需按维护分支用途保留。

完成检查后推送同步分支：

```bash
git push -u origin codex/sync-upstream-20261105
gh pr create --repo Ezily-y/astrbot_plugin_jx3 --base main --head codex/sync-upstream-20261105 --title "同步上游更新" --body "合入 upstream/main，并保留本地渲染、团队聚焦、会话共享及功能说明注入。"
```

在 PR 中查看差异，确认功能符合预期，再合并到自己的 `main`，然后从自己的仓库更新机器人插件。上游同步和机器人安装更新是两个独立步骤。

## GitHub 网页操作

Fork 仓库页面的 **Sync fork → Update branch** 可用于简单同步；出现冲突时，按上面的本地分支流程处理。已有自定义改动时，不要选择丢弃自己的提交或强制覆盖。

GitHub 官方说明：[同步 Fork](https://docs.github.com/en/pull-requests/how-tos/work-with-forks/syncing-a-fork)、[配置 upstream](https://docs.github.com/en/pull-requests/how-tos/work-with-forks/configuring-a-remote-repository-for-a-fork)。

也可以直接让 Codex“同步这个插件的上游更新，保留本地渲染、团队聚焦、会话共享和功能说明注入”。同步时应按提交与冲突内容合并，避免直接复制上游目录覆盖维护分支。

## 自动同步

每 6 小时检查一次。发现新提交时，从上游提交创建独立的 `sync/upstream-<完整 SHA>` 分支和草稿 PR。冲突在 PR 页面显示，不再由定时任务尝试合并。处理冲突时在该分支合入维护版 main，保留定制改动并测试，再以合并提交方式合入 main。

同一时间只保留一个待审的自动同步 PR。处理完后，下一次检查会提议最新版本。主动关闭的同一版本不会反复开单，需要时可重新打开原 PR。查询、权限和网络错误仍会使任务失败。
