"""Winc Registry / 插件注册、审核与发布"""

import argparse
import html
import json
import os
import subprocess
import tarfile
import zipfile
from pathlib import Path

from . import review
from .build import OUTPUT
from .catalog import artifact, verify, verify_archive
from .propose import propose
from .release import activate, published
from .update import preview, probe


def parse_args():
    parser = argparse.ArgumentParser(prog="python -m registry", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="Validate registrations / 校验注册文件")
    check.add_argument(
        "--directory", dest="candidate", type=Path, help="Registration directory / 注册文件目录"
    )
    check.add_argument("--upstream", action="store_true", help="Verify pinned sources / 核验固定提交")
    audit = commands.add_parser("review", help="Review changes without exporting / 审核变更，不导出目录")
    audit.add_argument("--candidate", type=Path, help="Proposed plugins directory / PR 中的 plugins 目录")
    build = commands.add_parser("build", help="Build the catalog / 构建候选目录")
    commands.add_parser("probe", help="Check for upstream changes in CI / 在 CI 检查上游是否变化")
    scan = commands.add_parser("preview", help="Preview updates without opening PRs / 预览更新，不提交 PR")
    scan.add_argument(
        "--open-prs", action="store_true", help="Check open registry PRs in CI / 在 CI 检查已有 PR"
    )
    scan.add_argument("--head", help="Expected upstream SHA / 预期上游提交")
    scan.add_argument("--output", type=Path, help="Save proposed changes / 保存更新提案")
    for command in (check, build):
        command.add_argument(
            "--complete", action="store_true", help="Verify upstream coverage / 核对上游收录范围"
        )
    for command in (check, build, audit, scan):
        command.add_argument(
            "--metadata",
            type=Path,
            required=command == scan,
            help="Verify GitHub repository metadata / 核验 GitHub 仓库信息文件",
        )
    submit = commands.add_parser("propose", help="Open update PRs in CI / 在 CI 提交更新 PR")
    submit.add_argument("plan", type=Path, help="Saved proposal / 更新提案文件")
    inspect = commands.add_parser("verify", help="Verify the catalog / 核验目录")
    inspect.add_argument("--sha256", help="Expected index digest / 预期索引摘要")
    for command in (inspect, build, check, audit):
        command.add_argument(
            "--incremental", action="store_true", help="Reuse published pins / 沿用已发布的未变注册项"
        )
    archive = commands.add_parser("verify-archive", help="Verify a source archive / 核验源码归档")
    archive.add_argument("--archive", type=Path, required=True, help="GitHub source ZIP / GitHub 源码归档")
    archive.add_argument("--plugin", required=True, help="Registered plugin ID / 插件 ID")
    archive.add_argument("--sha256", required=True, help="Trusted index SHA-256 / 可信索引摘要")
    publish = commands.add_parser("publish", help="Publish a verified candidate / 发布候选目录")
    rollback = commands.add_parser("rollback", help="Restore a published snapshot / 恢复历史快照")
    publish.add_argument(
        "--restore", action="append", default=[], help="Restore a removed ID / 恢复下架的插件 ID，可重复"
    )
    for command in (inspect, archive, publish):
        command.add_argument(
            "--source", type=Path, default=OUTPUT, help="Catalog directory / 目录文件所在路径"
        )
    for command in (publish, rollback):
        command.add_argument(
            "--root", type=Path, required=True, help="Persistent release root / 持久化发布根目录"
        )
        command.add_argument("--sha256", required=True, help="Index SHA-256 / 索引摘要")
        command.add_argument(
            "--reason", required=True, help="Review reference or rollback reason / 审核依据或回滚原因"
        )
    parser.set_defaults(candidate=None, upstream=False, complete=False, source=None, restore=())
    return parser.parse_args()


def execute(args, lines):
    if metadata := getattr(args, "metadata", None):
        review.verify_repository(json.loads(metadata.read_bytes()))
        if args.command in ("review", "build"):
            lines.append(
                f"Verified upstream / 已核验上游仓库 [{review.REPOSITORY}]({review.URL}) · ID {review.REPOSITORY_ID}\n"
            )
    match args.command:
        case "check" | "review" | "build":
            review.run(
                args.command,
                lines,
                candidate=args.candidate,
                upstream=args.upstream,
                complete=args.complete,
                verified=metadata is not None,
                incremental=args.incremental,
            )
        case "probe":
            return probe()
        case "preview":
            return preview(head=args.head, open_prs=args.open_prs, output=args.output)
        case "propose":
            propose(json.loads(args.plan.read_bytes()))
        case "verify":
            digest, index = verify(args.source, args.sha256, reused=published() if args.incremental else None)
            return f"Plugins verified / 已核验插件 {len(index['plugins'])}\nIndex SHA-256 / 索引摘要 {digest}"
        case "verify-archive":
            _, index = verify(args.source, args.sha256)
            matches = [item for item in index["plugins"] if item["id"] == args.plugin]
            if not matches:
                raise ValueError(f"Plugin not found / 未找到插件 — {args.plugin}")
            item = matches[0]
            detail = artifact(args.source, "details", item["detailSha256"])
            count = verify_archive(args.archive.read_bytes(), item, detail)
            return f"Source files verified / 已核验源文件 {count}"
        case "publish" | "rollback":
            activate(
                args.root,
                args.sha256,
                args.source,
                restored=args.restore,
                reason=args.reason,
            )
            return f"Active snapshot / 当前快照 — {args.sha256}"


def main():
    args = parse_args()
    lines = []
    try:
        result = execute(args, lines)
        if result:
            lines.append(result.rstrip())
        failed = False
    except (
        ValueError,
        TypeError,
        OSError,
        KeyError,
        subprocess.SubprocessError,
        tarfile.TarError,
        zipfile.BadZipFile,
    ) as error:
        lines.append(f"### Operation failed / 操作失败\n<pre>{html.escape(str(error))}</pre>")
        failed = True
    if lines:
        summary = "\n".join(lines)
        print(summary)
        if path := os.getenv("GITHUB_STEP_SUMMARY"):
            with open(path, "a", encoding="utf-8") as stream:
                print(summary, file=stream)
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
