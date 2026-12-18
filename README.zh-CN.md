# Winc Registry

[English](README.md) · 简体中文

Winc Registry 为 [Winc](https://github.com/DEEIX-AI/Winc) 发布[插件索引](https://raw.githubusercontent.com/DEEIX-AI/winc-registry/main/index.json)，收录使用 v1 声明式清单的官方和社区插件。

[提交插件](.github/CONTRIBUTING.zh-CN.md) · [插件规范](docs/plugins/README.zh-CN.md) · [维护指南](docs/publication.zh-CN.md)

## 收录与安装

1. **提交**　为每个插件提交一份 `plugins/<id>.toml`，指定公开的 GitHub 仓库、插件目录、版本和完整提交 SHA。
2. **审核**　GitHub Actions 校验来源和清单，维护者审核插件的命令、权限和外部依赖。
3. **发布**　PR 合入 `main` 后，GitHub Actions 在索引内容变化时自动更新 `index.json`。

Winc 通过索引展示插件和检查更新。安装时，Winc 从 GitHub 下载指定提交的源码归档，按索引校验所选插件的目录，只安装该插件。同一仓库中的插件可以独立发布版本。

## 使用 wp 发布

[wp](https://github.com/Niox1337/wp) 是面向插件作者的命令行工具，用于发布新版本和提交收录 PR。先通过 npm 安装，再用 `gh auth login` 登录 [GitHub CLI](https://cli.github.com)。

```sh
npm install -g winc-wp
```

首次收录时，将插件推送到默认分支，然后提交收录。

```sh
wp publish plugins/example
```

更新插件时，先发布新版本。

```sh
wp release plugins/example --bump minor
wp publish plugins/example
```

- **`wp release`**　提升版本，在更新日志中添加新的一节，检查并测试插件，然后提交并打标签。推送和创建 GitHub Release 前会先询问。
- **`wp publish`**　检查并测试插件，显示注册文件和 PR 内容，确认后从你的 fork 提交 PR。加上 `--status` 可查看收录信息和最新 PR 的检查结果。

两个命令都支持 `--dry-run`，只显示步骤，不实际执行。

## 更新

社区插件通过 PR 更新。[更新机器人](docs/publication.zh-CN.md#官方插件更新)每 4 小时检查一次已收录的官方插件。所有新插件都须先提交收录 PR。

## 许可证

本仓库采用 [MIT 许可证](LICENSE)。各插件遵循各自的许可证。
