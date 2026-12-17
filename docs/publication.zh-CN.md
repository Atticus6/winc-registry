# 维护指南

[English](publication.md) · 简体中文 · [项目首页](../README.zh-CN.md)

## 索引发布

[注册校验工作流](../.github/workflows/validate.yml)对 PR 执行两项只读检查。`Registry check` 检查拟合并的文件，`Registration review` 使用目标分支的工具核验变更来源。

GitHub Actions 的任务和运行摘要使用英文。PR 校验结束后，[收录审核评论](../.github/workflows/review-comment.yml)会在同一条 `github-actions[bot]` 评论中更新校验结果、人工复核项和报告链接。评论上半部分为英文，下半部分为简体中文。评论任务使用 `pull-requests: write` 权限，仅运行默认分支的代码，支持来自 fork 的 PR，无需配置 GitHub App。评论失败不影响校验结果。重新运行 PR 最新提交的校验可刷新评论。

推送到 `main` 后，GitHub Actions 构建索引，核对 SHA-256 和来源提交。索引内容发生变化时，工作流自动提交 [index.json](https://raw.githubusercontent.com/DEEIX-AI/winc-registry/main/index.json)。首次构建时没有注册文件，索引中的插件列表为空。

- 启用 [GitHub Actions](https://github.com/DEEIX-AI/winc-registry/settings/actions)，保留工作流默认只读权限。只有发布任务通过内置的 `GITHUB_TOKEN` 申请 `contents: write`。
- 分支规则须允许发布任务向 `main` 推送。主分支有新提交时，工作流跳过旧构建，不执行强制推送。
- 在[注册校验](https://github.com/DEEIX-AI/winc-registry/actions/workflows/validate.yml)中查看 **Publish index**。发布失败时保留原索引。修复后，选择最新的 `main`，点击 **Run workflow** 重新构建。

## 官方插件更新

[官方插件更新](https://github.com/DEEIX-AI/winc-registry/actions/workflows/update.yml)每 4 小时检查已收录的官方插件，按 UTC 时间在第 17 分钟运行。没有官方注册项时跳过扫描。注册仓库提交相同且上次扫描没有待处理项时，定时任务复用缓存。GitHub 返回 304 或上游 SHA 不变时，跳过克隆和 PR 查询。

### 启用自动提 PR

1. [创建组织 GitHub App](https://github.com/organizations/DEEIX-AI/settings/apps/new)。主页填写本仓库地址，关闭 Webhook，将 **Contents** 和 **Pull requests** 设为 **Read and write**。仅安装到 `DEEIX-AI/winc-registry`。
2. 在 [Settings → Environments](https://github.com/DEEIX-AI/winc-registry/settings/environments) 创建 `registry-updates`，选择 **Selected branches and tags**，只允许 `main` 分支。
3. 在该环境中添加下表的变量和密钥。私钥在 GitHub App 设置中生成，完整的 PEM 文件内容只填入 Secret。

| 类型 | 名称 | 值 |
| --- | --- | --- |
| Variable | `REGISTRY_APP_CLIENT_ID` | GitHub App 的 **Client ID** |
| Secret | `REGISTRY_APP_PRIVATE_KEY` | 包含首尾标记的完整 PEM 私钥 |
| Variable | `REGISTRY_AUTO_MERGE` | 设为 `false` 后手动合并。默认允许常规更新自动压缩合并。 |

未配置 Client ID 时只预览。在 `main` 上点击 **Run workflow**，保留 **Preview changes** 勾选，查看运行摘要。取消勾选后运行，机器人会为符合条件的更新提交 PR。

### 审核更新

| 变更 | 处理方式 |
| --- | --- |
| 正式版仅更改版本、名称、简介、翻译、README 或更新日志 | 提交常规 PR。自动合并要求开启压缩合并、检查通过、提交未变并满足分支审批规则。 |
| 命令、权限、依赖、其他文件或清单字段变化，或目标是预发布版 | 单独提交 PR，交由人工审核。 |
| 新增目录、缺失清单、ID 冲突、版本异常、同版本修改或校验失败 | 保留已发布版本，在摘要中列出原因。 |
| 已有待处理的 PR | 跳过该插件。相同的机器人提案会链接到原 PR，包括已关闭的 PR。 |

机器人只改 `version` 和 `commit`。等待检查超时后保留 PR。读取请求遵循 GitHub 限流规则，写入请求至少间隔一秒，失败后不自动重试。

## 环境准备

在 macOS 或 Linux 上使用 Git 和 Python 3.11.4 及以上版本，从仓库根目录运行。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r registry/requirements.txt
.venv/bin/python -m registry check
.venv/bin/python -m registry build
.venv/bin/python -m registry verify
```

空索引可离线构建。有官方注册项时，首次构建前运行 `bash .github/prepare-ci.sh`，后续用 `git -C .cache/winc-plugins.git fetch origin refs/heads/main:refs/heads/main` 刷新缓存。核验社区插件来源需要有公开仓库读取权限的 `GH_TOKEN`。

审核官方插件和预览更新需准备上游缓存并登录 GitHub CLI。

```sh
gh api repos/DEEIX-AI/winc-plugins > .cache/upstream.json
.venv/bin/python -m registry review --metadata .cache/upstream.json
.venv/bin/python -m registry preview --metadata .cache/upstream.json
```

使用 `check --upstream` 核验固定提交，使用 `check --complete` 对照官方上游目录检查收录范围。运行 `.venv/bin/python -m registry --help` 查看全部命令。

## 索引格式

构建产物位于 `dist/plugins/v1/`。Actions 将 `winc-registry-<commit>` 保留 14 天。增量构建沿用未变的索引条目，仅生成本次重新核验的插件详情。

| 文件 | 内容 |
| --- | --- |
| `index.json` | 插件列表、版本、来源提交、下载摘要、兼容范围、权限、翻译、状态和下架记录。 |
| `snapshots/<sha256>.json` | 索引的完整副本。 |
| `details/<detailSha256>.json` | 注册文件、署名、原始清单、许可证、多语言 README 和文件摘要。 |

`registryCommit` 表示构建所用的注册仓库提交。仓库没有提交或工作区有改动时，该值为 `null`。`publishedAt` 为快照时间，`source.committedAt` 为上游提交时间。

Winc 从 `download.url` 下载 GitHub 归档，校验 `source.path` 内的全部文件。以相对路径为键、文件 SHA-256 小写十六进制值为值生成 JSON，按键排序、缩进两空格、保留 Unicode、末尾加换行。对其 UTF-8 字节计算 SHA-256，结果须等于 `download.filesSha256`。索引必须来自可信来源。

## 独立静态源站

以下命令只操作独立的 POSIX 发布目录，GitHub 索引保持不变。使用包含全部详情的完整构建。`CANDIDATE` 指向构建目录，`ORIGIN` 指向发布目录，`DIGEST` 为可信的索引 SHA-256，`REVIEW` 为审核依据。

```sh
.venv/bin/python -m registry verify --source "${CANDIDATE:?}" --sha256 "${DIGEST:?}" &&
.venv/bin/python -m registry publish --source "$CANDIDATE" --root "${ORIGIN:?}" --sha256 "$DIGEST" --reason "${REVIEW:?}" &&
.venv/bin/python -m registry verify --source "$ORIGIN/public" --sha256 "$DIGEST"
```

只对外提供 `public/`，保持 `history/` 私有。备份两个目录时保留符号链接。每个获准恢复的插件都须指定 `--restore <id>`。回滚时从 `history/<timestamp>/registry.release.json` 选择已发布的摘要，核对封禁记录并填写原因。

```sh
.venv/bin/python -m registry rollback --root "${ORIGIN:?}" --sha256 "${PREVIOUS:?}" --reason "${REASON:?}" &&
.venv/bin/python -m registry verify --source "$ORIGIN/public" --sha256 "$PREVIOUS"
```
