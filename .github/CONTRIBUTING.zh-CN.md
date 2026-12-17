# 提交 Winc 插件

[English](CONTRIBUTING.md) · 简体中文 · [项目首页](../README.zh-CN.md)

## 首次收录

1. 在公开的 GitHub 仓库中，将 `plugin.json`、`README.md`、`LICENSE` 和所有引用文件放在 `plugins/<目录名>/` 下。清单遵循 [v1 声明式插件规范](../docs/plugins/README.zh-CN.md)。
2. 将插件合入默认分支，复制完整提交 SHA。
3. 在本仓库为每个插件单独提交一个 PR，新增 `plugins/<id>.toml`，附上上游提交链接，说明插件运行的命令、申请的权限和依赖的工具。

首次收录只提交注册文件。`index.json` 由 GitHub Actions 自动生成。

## 注册文件

以社区插件 `acme.example` 为例，新建 `plugins/acme.example.toml`，将示例值替换为上游仓库的实际数据。

```toml
repository = "acme/tools"
owner_id = 67890
repository_id = 12345
path = "plugins/example"
version = "1.0.0"
commit = "0123456789abcdef0123456789abcdef01234567"
```

使用 GitHub CLI 查询仓库全名、所有者 ID 和仓库 ID。

```sh
gh api repos/OWNER/REPO --jq '{repository: .full_name, owner_id: .owner.id, repository_id: .id}'
```

- 文件名中的 ID 和 `version` 必须与清单一致。每个来源目录只能登记一次。
- 仓库名和目录名保留原始大小写。提交必须在默认分支的历史中。
- `winc.*` 仅供[官方插件](https://github.com/DEEIX-AI/winc-plugins)使用。官方仓库省略两个数字 ID。
- [注册字段](../schemas/registration.schema.json)中的 `authors` 用于公开署名，可省略。将每位作者的署名放在所有顶层字段之后。更正署名时附上依据，保持版本和提交不变。

```toml
[[authors]]
name = "Example Tools"
github = "example"
```

## 版本更新

社区插件通过 PR 更新 `version` 和 `commit`。官方插件在上游更新清单和更新日志并合入 `main`，由[更新机器人](../docs/publication.zh-CN.md#官方插件更新)检查已收录的插件。

修改源码须提升 SemVer 版本。仅修改 `+build` 元数据不算升版。目录迁移且文件内容完全一致时，经审核可保留原版本。

## 插件状态与维护权

在 PR 中说明变更影响。变更状态时，将 GitHub 议题或 PR 链接填入 `review`。以下字段应放在所有 TOML 表之前。

| 字段 | Winc 的处理方式 |
| --- | --- |
| `status = "active"` | 默认状态，正常展示、安装和更新。 |
| `status = "deprecated"` | 新安装前要求确认。可用 `replacement` 指定正常上架的替代插件 ID。 |
| `status = "unlisted"` | 从列表移除，已安装的插件继续运行。 |
| `status = "blocked"` | 从列表移除，Winc 下次成功刷新索引时禁用已安装的插件。 |
| `blocked_commits = ["<sha>"]` | 只禁用指定提交。已封禁的 SHA 必须保留。 |

```toml
status = "deprecated"
replacement = "acme.new-plugin"
review = "https://github.com/DEEIX-AI/winc-registry/pull/123"
```

- **下架**　删除注册文件也会下架插件。索引保留插件 ID、上次发布的版本、来源、下载信息和封禁记录。其他插件不能复用该 ID。
- **恢复**　沿用原 ID 并附审核链接。恢复整体封禁的插件须使用新提交和更高版本，并在 `blocked_commits` 中保留原 SHA。
- **改名**　两个数字 ID 均不变时，只更新 `repository`，保留插件 ID。
- **转交**　任一数字 ID 变化时，填写新的身份信息，提升版本，提交 `review` 链接和授权证明，并按下例记录原 ID。公开署名不授予维护权。

```toml
[transfer]
from_owner_id = 67890
from_repository_id = 12345
```

## 校验

GitHub Actions 校验拟合并的注册文件，并单独使用目标分支的工具核验固定提交、仓库身份、清单和引用文件。首次收录和社区插件更新均由维护者人工审核。

本地校验请先完成[环境准备](../docs/publication.zh-CN.md#环境准备)，再从仓库根目录运行 `.venv/bin/python -m registry check`。
