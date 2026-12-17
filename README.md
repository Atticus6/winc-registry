# Winc Registry

English · [简体中文](README.zh-CN.md)

Winc Registry publishes the [plugin index](https://raw.githubusercontent.com/DEEIX-AI/winc-registry/main/index.json) for [Winc](https://github.com/DEEIX-AI/Winc). It lists official and community plugins that use the v1 declarative manifest.

[Register a plugin](.github/CONTRIBUTING.md) · [Plugin specification](docs/plugins/README.md) · [Maintainer guide](docs/publication.md)

## How it works

1. **Register.** Open a pull request with one `plugins/<id>.toml` file. It pins the plugin’s directory, version and full commit SHA in a public GitHub repository.
2. **Review.** GitHub Actions checks the source and manifest. Maintainers review the plugin’s commands, permissions and dependencies.
3. **Publish.** After merge, GitHub Actions updates `index.json` on `main` when the catalog changes.

Winc reads the index to find plugins and check for updates. It downloads the pinned GitHub archive, verifies the selected directory against the index and installs only that plugin. Plugins in the same repository can release independently.

## Updates

Submit community updates by pull request. The [update bot](docs/publication.md#official-plugin-updates) checks registered official plugins every four hours. New plugins always require a registration PR.

## License

This repository uses the [MIT License](LICENSE). Each plugin has its own license.
