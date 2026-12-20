# Winc 插件规范 v1

[English](README.md) · 简体中文 · [收录指南](../../.github/CONTRIBUTING.zh-CN.md)

Winc Registry 收录声明式插件。[清单规范](../../schemas/plugin.schema.json)定义插件的基本信息和功能，[注册规范](../../schemas/registration.schema.json)定义如何固定插件来源。

## 仓库结构

官方插件和社区插件都使用独立目录。单插件仓库也采用相同结构。

```text
plugins/
└── example/
    ├── plugin.json
    ├── README.md
    ├── LICENSE
    ├── README.zh-CN.md   # 可选
    ├── CHANGELOG.md      # 可选
    └── locales/          # 可选
```

每个插件都有独立的 ID、版本和许可证，引用的文件都放在自己的目录内。根目录的 README 介绍仓库，插件目录的 README 说明该插件的功能、依赖和用法。

## 插件清单

`plugin.json` 使用 UTF-8 编码的 JSON，字段名不得重复。以下七个字段均为必填项。

```json
{
  "manifestVersion": 1,
  "type": "declarative",
  "id": "acme.example",
  "name": "Example",
  "version": "1.0.0",
  "winc": ">=0.2.713",
  "license": "MIT"
}
```

| 字段 | 规则 |
| --- | --- |
| `manifestVersion` | 整数 `1`。缺失或未知版本会被拒绝。 |
| `type` | 填写 `declarative`，通过 `contributes` 声明功能，禁止顶层 `main`。保留类型 `code` 不在 v1 收录范围内。 |
| `id` | 全局唯一。至少两段，用英文句点分隔。每段由小写字母、数字、`_` 或 `-` 组成。`winc.*` 仅供官方插件使用。 |
| `name` | 非空的显示名称。 |
| `version` | SemVer 版本，必须与注册文件完全一致。 |
| `winc` | 支持 `>=`、`>`、`<=`、`<` 或 `=` 加完整 SemVer。省略比较符表示精确匹配。多个条件以逗号分隔，须同时满足。 |
| `license` | 非空许可证声明，最长 512 个字符。优先使用 SPDX 表达式。 |

可选字段包括 `description`、`permissions`、`platforms`、`requires` 和 `contributes`。贡献类型须在清单规范中列出。Registry 在插件详情中保留原始清单。

## 多语言插件介绍

默认介绍使用 `README.md`，语言不限。翻译文件使用 `README.<语言标识>.md`，例如 `README.zh-CN.md` 或 `README.zh-Hant-TW.md`。每份文件须为非空 UTF-8 文本，最大 1 MiB。官方插件提供英文默认介绍和简体中文翻译。

客户端依次匹配完整语言标识、纯语言代码和默认介绍。渲染时将 Markdown 视为不可信内容。Registry 详情用 `readmes.default` 保存默认介绍，按语言标识保存翻译。界面翻译使用 `locales/<语言标识>.json` 中的字符串映射。

## 许可证与署名

本仓库采用 [MIT 许可证](../../LICENSE)。每个插件须在自己的目录内提供非空的 UTF-8 `LICENSE` 文件，最大 1 MiB，并附上必要的第三方声明。同一仓库的插件可以采用不同的许可证。许可证文本须与清单声明一致。

作者在注册文件中明确署名。不能仅凭仓库所有权或提交记录认定作者身份。

## 身份与分发

每份注册文件用完整提交 SHA 固定插件目录。已发布版本的文件内容不得变更。GitHub 所有者和仓库的数字 ID 均不变时，改名保留原身份。转交须提供授权证明、原 ID 和更高版本。下架、封禁与恢复规则见[插件状态与维护权](../../.github/CONTRIBUTING.zh-CN.md#插件状态与维护权)。

Winc 从可信来源读取 `index.json`（最大 16 MiB），下载指定提交的 GitHub 源码归档，核对 `source.path` 的[文件摘要](../publication.zh-CN.md#索引格式)，只安装该目录。插件无需单独发布 GitHub Release 或上传安装包。客户端须拒绝非法路径、重复文件、链接和摘要不一致的内容。单独读取详情文件时，先核验 `detailSha256`。

## 校验职责

- Registry 核验仓库身份、提交历史、版本一致性、清单结构、必需文件、翻译文件，以及主题、语法片段、代码片段、界面语言和按钮图标的引用。构建时校验索引和文件摘要，不运行插件命令。
- 维护者审核来源、许可证、命令、权限和外部依赖。
- Winc 加载插件时检查运行条件、兼容性和本机工具。
