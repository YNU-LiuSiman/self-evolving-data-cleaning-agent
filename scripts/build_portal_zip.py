"""Build a portal-compliant offline Docker Compose delivery ZIP (groupXX.zip) for http://10.50.1.241:17000/."""
from __future__ import annotations

import argparse
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_COVER = Path(
    r"C:\Users\LCY\.gemini\antigravity\brain\06a41991-386e-4246-aa39-12cd45ef0316\browser_sandbox\screenshots\step_4_shot_1.png"
)


def build_compose_yaml(group: str, port: int, image_tag: str) -> str:
    return (
        "services:\n"
        "  web:\n"
        f"    image: {image_tag}\n"
        "    pull_policy: never\n"
        "    restart: unless-stopped\n"
        "    ports:\n"
        f'      - "{port}:8000"\n'
        "    env_file:\n"
        "      - .env\n"
        "    volumes:\n"
        f"      - {group}_cleanvault_data:/app/data/web\n"
        "    networks:\n"
        "      - internal\n"
        "\n"
        "volumes:\n"
        f"  {group}_cleanvault_data:\n"
        "\n"
        "networks:\n"
        "  internal:\n"
        "    driver: bridge\n"
    )


def build_env_file(nvidia_key: str) -> str:
    return (
        "# CleanVault DataVerse 校内成果展示平台运行配置\n"
        "CLEANVAULT_AUTH_REQUIRED=0\n"
        "CLEANVAULT_MAX_CONCURRENT=3\n"
        "CLEANVAULT_DAILY_LIMIT=200\n"
        "NVIDIA_BASE_URL=https://integrate.api.nvidia.com/v1\n"
        "MEMAGENT_MODEL=nvidia/nemotron-3.5-lightning-30b-a3b\n"
        f"NVIDIA_API_KEY={nvidia_key}\n"
    )


def build_readme(group: str, port: int) -> str:
    return (
        f"项目名称：CleanVault DataVerse —— 多源大数据自进化安全清洗与可视化平台\n"
        f"小组目录：{group}/\n"
        f"访问端口：{port}\n"
        f"预计启动时间：约 5–10 秒（容器启动后可直接访问 http://<服务器IP>:{port}/ ）\n\n"
        "一、离线与免密使用说明\n"
        "1. 本容器镜像已预置完整前端静态资源、7 个 UniClean 学术基准数据集、93 次真实实验归档、\n"
        "   L2 SQLite 版本化记忆库（v2）及 18 颗公开 API 星球的真实抓包快照。\n"
        "2. 校内访问默认免密直连（CLEANVAULT_AUTH_REQUIRED=0），无需输入解锁口令即可直接使用全部功能：\n"
        "   - 探索广场：浏览 25 颗数据星球并查看原生健康体检图表（断外网时自动平滑降级为内置快照）。\n"
        "   - 历史重放：点击右上角「重放历史」可秒级复现真实清洗过程、单元格 Diff 与洁净 CSV 下载。\n"
        "   - 记忆工坊：支持蓝图浏览、状态切换、版本回滚与 CEGAR 真实反例纠偏演示。\n"
        "   - 安全红队测试：3 套攻防剧本均由后端真实 AST 防火墙、子进程沙箱与零信任门禁执行拦截。\n"
        "   - 学术实验报告：交互式查看 93 次零接触受控盲测统计结果。\n\n"
        "二、联网说明\n"
        "- 若服务器可访问外网，点击「召唤 CleanBot 开始净化」将直接调用 .env 中配置的 NVIDIA NIM\n"
        "  免费推理网关执行实时流式清洗，并实时拉取 18 个公开 API 最新数据。\n"
        "- 若测试环境完全断开外网，实时大模型推理与在线 URL 抓取将受限，请使用「重放历史」「记忆工坊」\n"
        "  「安全红队测试」与「学术实验报告」完成全流程离线验收。\n"
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--group", default="group02", help="Portal group directory name, e.g. group02")
    ap.add_argument("--port", type=int, default=8002, help="Assigned host Web port, e.g. 8002")
    ap.add_argument("--skip-build", action="store_true", help="Skip docker build if image already exists")
    ap.add_argument("--out", default="", help="Output ZIP path (defaults to dist_portal/<group>.zip)")
    args = ap.parse_args()

    group = args.group.strip()
    port = int(args.port)
    image_tag = f"{group}/cleanvault:1.0"

    nv_path = ROOT / ".secrets" / "nvidia.key"
    nvidia_key = nv_path.read_text(encoding="utf-8").strip() if nv_path.exists() else ""

    out_zip = Path(args.out) if args.out else (ROOT / "dist_portal" / f"{group}.zip")
    out_zip.parent.mkdir(parents=True, exist_ok=True)

    if not args.skip_build:
        print(f"[1/4] Building linux/amd64 image {image_tag} ...")
        subprocess.run(
            ["docker", "build", "--platform", "linux/amd64", "-t", image_tag, str(ROOT)],
            check=True,
        )

    # Verify architecture is amd64
    arch = subprocess.check_output(
        ["docker", "image", "inspect", "-f", "{{.Os}}/{{.Architecture}}", image_tag],
        text=True,
    ).strip()
    print(f"[2/4] Verified image platform: {arch}")
    if arch != "linux/amd64":
        raise RuntimeError(f"Expected linux/amd64, got {arch}")

    with tempfile.TemporaryDirectory(prefix="portal_pkg_") as td:
        pkg_dir = Path(td) / group
        pkg_dir.mkdir(parents=True, exist_ok=True)

        (pkg_dir / "compose.yaml").write_text(build_compose_yaml(group, port, image_tag), encoding="utf-8")
        (pkg_dir / ".env").write_text(build_env_file(nvidia_key), encoding="utf-8")
        (pkg_dir / "README.txt").write_text(build_readme(group, port), encoding="utf-8")
        if DEFAULT_COVER.exists():
            shutil.copy2(DEFAULT_COVER, pkg_dir / "cover.png")

        tar_path = pkg_dir / "images.tar"
        print(f"[3/4] Exporting {image_tag} -> {tar_path.name} ...")
        subprocess.run(["docker", "save", "-o", str(tar_path), image_tag], check=True)

        print(f"[4/4] Creating {out_zip} (single top-level folder {group}/) ...")
        with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for item in sorted(pkg_dir.iterdir()):
                zf.write(item, arcname=f"{group}/{item.name}")

    print(f"DONE: {out_zip} ({out_zip.stat().st_size / (1024*1024):.2f} MB)")


if __name__ == "__main__":
    main()
