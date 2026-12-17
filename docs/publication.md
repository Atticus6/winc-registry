# Maintainer guide

English · [简体中文](publication.zh-CN.md) · [Home](../README.md)

## Index publication

[Registry checks](../.github/workflows/validate.yml) runs two read-only checks on pull requests. `Registry check` checks the proposal. `Registration review` uses the base branch’s tools to verify changed sources.

Actions jobs and run summaries use English. After each PR check, [Registry review comment](../.github/workflows/review-comment.yml) updates a single `github-actions[bot]` comment with the result, review flags and a link to the run. The English section appears first, followed by Simplified Chinese. The job uses `pull-requests: write` and runs code from the default branch only, including for fork PRs. It requires no GitHub App. A failed comment does not change check results. To refresh a comment, rerun the checks for the current PR head.

On a push to `main`, GitHub Actions builds the index, verifies its SHA-256 and source commit, and commits [index.json](https://raw.githubusercontent.com/DEEIX-AI/winc-registry/main/index.json) when its contents change. The first build with no registrations publishes an empty list.

- Enable [GitHub Actions](https://github.com/DEEIX-AI/winc-registry/settings/actions). Keep default workflow permissions read-only. Only the publication job requests `contents: write` through the built-in `GITHUB_TOKEN`.
- Branch rules must allow the publication job to push to `main`. The workflow skips superseded builds and never force-pushes.
- Check [Registry checks](https://github.com/DEEIX-AI/winc-registry/actions/workflows/validate.yml) → **Publish index**. To retry a failed publication, select **Run workflow** on the latest `main`. The last published index remains available.

## Official plugin updates

[Official plugin updates](https://github.com/DEEIX-AI/winc-registry/actions/workflows/update.yml) checks registered official plugins every four hours at minute 17 UTC. It skips the scan when there are no official registrations. A scheduled check reuses the last clean scan for the same registry commit. An HTTP 304 or unchanged upstream SHA skips cloning and PR queries.

### Enable update PRs

1. [Create an organization GitHub App](https://github.com/organizations/DEEIX-AI/settings/apps/new). Set the homepage to this repository, disable webhooks and grant **Contents** and **Pull requests** read and write access. Install it only on `DEEIX-AI/winc-registry`.
2. Under [Settings → Environments](https://github.com/DEEIX-AI/winc-registry/settings/environments), create `registry-updates`. Select **Selected branches and tags** and allow only the branch `main`.
3. Add the following values to that environment. Generate the private key in the app settings. Store the entire PEM file as a secret.

| Kind | Name | Value |
| --- | --- | --- |
| Variable | `REGISTRY_APP_CLIENT_ID` | GitHub App **Client ID** |
| Secret | `REGISTRY_APP_PRIVATE_KEY` | PEM private key including the header and footer |
| Variable | `REGISTRY_AUTO_MERGE` | Set to `false` for manual merging. The default enables squash merging for routine updates. |

Without a client ID, the workflow runs in preview mode. To test it, select **Run workflow** on `main`, leave **Preview changes** checked and read the summary. Clear the checkbox to submit eligible updates.

### Review updates

| Change | Result |
| --- | --- |
| Stable release changing only version, name, description, translations, README or changelog | Routine PR. Automatic merging requires squash merging, successful checks, unchanged revisions and branch approval. |
| Commands, permissions, dependencies, other files or manifest fields, or a prerelease | Separate PR for manual review. |
| New directory, missing manifest, conflicting ID, invalid version, same-version edits or failed validation | Retain the published version and report the issue in the summary. |
| Open PR for the plugin | Skip the plugin. Identical bot proposals link to the original PR, including closed PRs. |

The bot edits only `version` and `commit`. It leaves PRs open after a check timeout. Reads respect GitHub rate limits. Write requests are spaced at least one second apart and never retried automatically.

## Setup

Use Git and Python 3.11.4 or later on macOS or Linux. Run from the repository root.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r registry/requirements.txt
.venv/bin/python -m registry check
.venv/bin/python -m registry build
.venv/bin/python -m registry verify
```

The empty registry builds offline. For registered official plugins, run `bash .github/prepare-ci.sh` once before building. Refresh the cache with `git -C .cache/winc-plugins.git fetch origin refs/heads/main:refs/heads/main`. Community source checks require a `GH_TOKEN` with read access to public repositories.

For official review and update previews, use an authenticated GitHub CLI and the upstream cache.

```sh
gh api repos/DEEIX-AI/winc-plugins > .cache/upstream.json
.venv/bin/python -m registry review --metadata .cache/upstream.json
.venv/bin/python -m registry preview --metadata .cache/upstream.json
```

Use `check --upstream` to verify pinned sources and `check --complete` to compare official registrations with upstream directories. Run `.venv/bin/python -m registry --help` for all commands.

## Catalog format

Build output lives in `dist/plugins/v1/`. Actions retains the `winc-registry-<commit>` artifact for 14 days. Incremental builds reuse unchanged index entries and include details only for entries rebuilt in that run.

| File | Contents |
| --- | --- |
| `index.json` | Listings, versions, source commits, download digests, compatibility, permissions, translations, status and withdrawn IDs. |
| `snapshots/<sha256>.json` | Exact copy of the index. |
| `details/<detailSha256>.json` | Registration, credits, original manifest, license, localized READMEs and file digests. |

`registryCommit` identifies the source revision. A dirty or uncommitted checkout produces `null`. `publishedAt` identifies the snapshot time. `source.committedAt` identifies the upstream commit time.

Winc downloads the GitHub archive from `download.url` and verifies all files under `source.path`. Map relative paths to lowercase SHA-256 hex digests. Sort keys, indent by two spaces, preserve Unicode and append a newline. The SHA-256 of those UTF-8 JSON bytes must equal `download.filesSha256`. Obtain the index from a trusted source.

## Separate static origin

These commands operate on a separate POSIX release directory and leave GitHub unchanged. Use a full build with all detail files. Set `CANDIDATE` to the build directory, `ORIGIN` to the release directory, `DIGEST` to the trusted index SHA-256 and `REVIEW` to the approval reference.

```sh
.venv/bin/python -m registry verify --source "${CANDIDATE:?}" --sha256 "${DIGEST:?}" &&
.venv/bin/python -m registry publish --source "$CANDIDATE" --root "${ORIGIN:?}" --sha256 "$DIGEST" --reason "${REVIEW:?}" &&
.venv/bin/python -m registry verify --source "$ORIGIN/public" --sha256 "$DIGEST"
```

Serve only `public/`. Keep `history/` private and back up both directories with symlinks intact. Use `--restore <id>` for each approved restoration. To roll back, select a previously published digest from `history/<timestamp>/registry.release.json`, review its revocations and record the reason.

```sh
.venv/bin/python -m registry rollback --root "${ORIGIN:?}" --sha256 "${PREVIOUS:?}" --reason "${REASON:?}" &&
.venv/bin/python -m registry verify --source "$ORIGIN/public" --sha256 "$PREVIOUS"
```
