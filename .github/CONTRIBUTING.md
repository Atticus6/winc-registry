# Register a Winc plugin

English · [简体中文](CONTRIBUTING.zh-CN.md) · [Home](../README.md)

## First registration

1. Put `plugin.json`, `README.md`, `LICENSE` and all referenced files in `plugins/<directory>/` in a public GitHub repository. Use the [v1 declarative manifest](../docs/plugins/README.md).
2. Merge the plugin into the default branch and copy the full commit SHA.
3. Open one PR per plugin in this repository. Add `plugins/<id>.toml` and link the upstream commit. Describe the commands, permissions and tools the plugin needs.

Leave `index.json` to GitHub Actions. Submit only the registration file for a new plugin.

## Registration file

For a community plugin with ID `acme.example`, create `plugins/acme.example.toml`. Replace the sample values with the upstream repository’s data.

```toml
repository = "acme/tools"
owner_id = 67890
repository_id = 12345
path = "plugins/example"
version = "1.0.0"
commit = "0123456789abcdef0123456789abcdef01234567"
```

Look up the repository name and numeric IDs with GitHub CLI.

```sh
gh api repos/OWNER/REPO --jq '{repository: .full_name, owner_id: .owner.id, repository_id: .id}'
```

- Match the filename to the manifest ID and the version to the manifest’s SemVer. Register each source directory once.
- Use the exact repository name and directory, including case. The commit must be in the default branch’s history.
- Only [official plugins](https://github.com/DEEIX-AI/winc-plugins) use `winc.*`. Omit both numeric IDs for the official repository.
- Optional [registration fields](../schemas/registration.schema.json) include public credits. Add one block per author after all top-level fields. Credit changes require evidence and keep the version and commit unchanged.

```toml
[[authors]]
name = "Example Tools"
github = "example"
```

## Updates

For community plugins, submit a PR with the new `version` and `commit`. For official plugins, update the manifest and changelog on upstream `main`. The [update bot](../docs/publication.md#official-plugin-updates) checks registered official plugins.

Source changes require a higher SemVer. Changing only `+build` metadata does not qualify. A directory move with identical files can retain the version after review.

## Plugin status and ownership

Explain the impact in the PR. For status changes, add a `review` link to the GitHub issue or PR. Put these fields before any TOML tables.

| Field | Effect in Winc |
| --- | --- |
| `status = "active"` | Listed and available for installation and updates. Default. |
| `status = "deprecated"` | New installations require confirmation. Set `replacement` to an active plugin ID to suggest an alternative. |
| `status = "unlisted"` | Hidden from the list. Installed copies keep running. |
| `status = "blocked"` | Hidden from the list. Winc disables installed copies on the next successful index refresh. |
| `blocked_commits = ["<sha>"]` | Disables only the specified commits. Keep all previously revoked SHAs. |

```toml
status = "deprecated"
replacement = "acme.new-plugin"
review = "https://github.com/DEEIX-AI/winc-register/pull/123"
```

- **Removal.** Deleting a registration also unlists the plugin. The index retains its ID, last published version, source, download record and revocations. IDs cannot be reassigned.
- **Restoration.** Reuse the ID and link the review. A blocked plugin requires a new commit, a higher version and the old SHA in `blocked_commits`.
- **Rename.** If both numeric IDs match, update `repository` and keep the plugin ID.
- **Transfer.** If either numeric ID changes, provide the new IDs, a higher version, a `review` link and proof of authorization. Include the previous IDs below. Public credits do not grant ownership.

```toml
[transfer]
from_owner_id = 67890
from_repository_id = 12345
```

## Checks

GitHub Actions validates the proposed registration files. A separate check uses the base branch’s tools to verify the pinned source, repository identity, manifest and referenced files. Maintainers review first registrations and community updates.

For a local check, follow [Setup](../docs/publication.md#setup) and run `.venv/bin/python -m registry check` from the repository root.
