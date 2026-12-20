# Winc plugin specification v1

English · [简体中文](README.zh-CN.md) · [Registration guide](../../.github/CONTRIBUTING.md)

Winc Registry accepts declarative plugins. The [manifest schema](../../schemas/plugin.schema.json) defines the plugin’s metadata and contributions. The [registration schema](../../schemas/registration.schema.json) defines how the registry pins the source.

## Repository layout

Official and community repositories use one directory per plugin, even when the repository contains a single plugin.

```text
plugins/
└── example/
    ├── plugin.json
    ├── README.md
    ├── LICENSE
    ├── README.zh-CN.md   # optional
    ├── CHANGELOG.md      # optional
    └── locales/          # optional
```

Keep all referenced files inside the plugin directory. Each plugin has its own ID, version and license. The root README describes the repository. A plugin’s README describes its features, requirements and usage.

## Manifest

Write `plugin.json` as UTF-8 JSON with unique keys. All seven fields below are required.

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

| Field | Rule |
| --- | --- |
| `manifestVersion` | Integer `1`. Registry rejects missing and unknown versions. |
| `type` | `declarative`. Declare features in `contributes` and omit top-level `main`. The `code` type is reserved and excluded from v1 registration. |
| `id` | Globally unique. Use at least two dot-separated segments of lowercase letters, digits, `_` or `-`. The `winc.*` namespace belongs to official plugins. |
| `name` | Non-empty display name. |
| `version` | SemVer matching the registration exactly. |
| `winc` | Comma-separated version constraints. All must match. Use `>=`, `>`, `<=`, `<` or `=` with a full SemVer. A bare version requires an exact match. |
| `license` | Non-empty license declaration, at most 512 characters. Use an SPDX expression when available. |

Optional fields include `description`, `permissions`, `platforms`, `requires` and `contributes`. Each contribution type must appear in the schema. Registry stores the original manifest in the plugin details.

## Localized descriptions

Provide a default `README.md` in any language. Use `README.<locale>.md` for translations, such as `README.zh-CN.md` or `README.zh-Hant-TW.md`. Each file must contain non-empty UTF-8 text up to 1 MiB. Official plugins provide an English default and Simplified Chinese translation.

Clients select an exact locale match, then the language alone, then the default. Render Markdown as untrusted content. Registry details store these files under `readmes.default` and their locale keys. Interface translations use string maps in `locales/<locale>.json`.

## Licensing and credit

The registry uses the [MIT License](../../LICENSE). Each plugin includes its own non-empty UTF-8 `LICENSE` file of at most 1 MiB and all required third-party notices. Plugins in one repository can use different licenses. Keep the license text consistent with the manifest.

List authors explicitly in the registration. Repository ownership and commit history alone do not establish authorship.

## Identity and distribution

Each registration pins a directory to a full commit SHA. Published versions cannot change file contents. A repository rename preserves identity when both GitHub IDs match. A transfer requires proof of authorization, the previous IDs and a higher version. See [plugin status and ownership](../../.github/CONTRIBUTING.md#plugin-status-and-ownership) for withdrawals, revocations and restoration.

Winc reads a trusted `index.json` (16 MiB maximum), downloads the pinned GitHub source archive and verifies the [file digest](../publication.md#catalog-format) for `source.path`. Only that directory is installed. No separate GitHub Release or package upload is required. Reject unsafe paths, duplicate files, links and digest mismatches. Verify `detailSha256` before using a separate detail file.

## Validation

- Registry checks repository identity, commit history, version consistency, manifest structure, required files, translations and references to themes, grammar fragments, snippets, interface languages and button icons. It verifies catalog and file digests without running plugin commands.
- Maintainers review the source, license, commands, permissions and external dependencies.
- Winc checks runtime constraints, compatibility and local tools when loading a plugin.
