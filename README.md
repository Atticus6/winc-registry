# Winc Registry

English · [简体中文](README.zh-CN.md)

Winc Registry publishes the [plugin index](https://raw.githubusercontent.com/DEEIX-AI/winc-registry/main/index.json) for [Winc](https://github.com/DEEIX-AI/Winc). It lists official and community plugins that use the v1 declarative manifest.

[Register a plugin](.github/CONTRIBUTING.md) · [Plugin specification](docs/plugins/README.md) · [Maintainer guide](docs/publication.md)

## How it works

1. **Register.** Open a pull request with one `plugins/<id>.toml` file. It pins the plugin’s directory, version and full commit SHA in a public GitHub repository.
2. **Review.** GitHub Actions checks the source and manifest. Maintainers review the plugin’s commands, permissions and dependencies.
3. **Publish.** After merge, GitHub Actions updates `index.json` on `main` when the catalog changes.

Winc reads the index to find plugins and check for updates. It downloads the pinned GitHub archive, verifies the selected directory against the index and installs only that plugin. Plugins in the same repository can release independently.

## Publish with wp

[wp](https://github.com/Niox1337/wp) is a command-line tool for plugin authors. It prepares releases and opens registration PRs. Install it with npm and sign in to [GitHub CLI](https://cli.github.com) with `gh auth login`.

```sh
npm install -g winc-wp
```

For a first registration, push the plugin to the default branch and publish it.

```sh
wp publish plugins/example
```

For an update, release the new version first.

```sh
wp release plugins/example --bump minor
wp publish plugins/example
```

- **`wp release`** raises the version, adds a changelog section, checks and tests the plugin, then commits and tags it. It asks before it pushes and creates the GitHub release.
- **`wp publish`** checks and tests the plugin, then shows the registration file and the PR. It asks before it opens the PR from your fork. Add `--status` to see the registration and the checks of its newest PR.

Both commands accept `--dry-run` to print the steps without carrying them out.

## Updates

Submit community updates by pull request. The [update bot](docs/publication.md#official-plugin-updates) checks registered official plugins every four hours. New plugins always require a registration PR.

## License

This repository uses the [MIT License](LICENSE). Each plugin has its own license.
