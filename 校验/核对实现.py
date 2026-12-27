#!/usr/bin/env python3
"""只读比对本地三仓的菜单、迁移文件与机器接口声明。无需启动应用。"""
from __future__ import annotations

import argparse
import difflib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPECS = ROOT / "业务/租洗/共用规范"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def compare(title: str, documented: list[str], actual: list[str]) -> None:
    if not actual:
        raise ValueError(f"{title}未解析到源码声明，请检查目录或源码格式")
    if documented != actual:
        diff = difflib.unified_diff(documented, actual, "规范", "源码", lineterm="")
        raise ValueError(f"{title}与源码不一致\n" + "\n".join(diff))


def check_menu(web: Path) -> str:
    source = read(web / "apps/customer-console/src/pages/applications/applicationPreviewManifest.tsx")
    # 只读 rental-prototype 分组，避免把后续示例应用计入租洗。
    groups = re.split(r'id:\s*"([^"]+)"\s*,\s*name:\s*"[^"]+"\s*,\s*applications:\s*\[', source)
    pairs = list(zip(groups[1::2], groups[2::2]))
    rental = [body for key, body in pairs if key == "rental-prototype"]
    if len(rental) != 1:
        raise ValueError("无法唯一定位租洗演示应用组，请复核菜单声明格式")
    apps = re.split(r'id:\s*"[^"]+"\s*,\s*name:\s*"([^"]+)"', rental[0])
    entries = []
    total = 0
    for name, body in zip(apps[1::2], apps[2::2]):
        pages = re.findall(r'\{\s*key:\s*"[^"]+"\s*,\s*label:\s*"([^"]+)"\s*,?\s*\}', body)
        # 每个父菜单和子页面各有一个 key，无法识别的新结构必须人工核对。
        if not pages or len(re.findall(r'\bkey\s*:', body)) != len(pages) + len(re.findall(r'\bchildren\s*:', body)):
            raise ValueError(f"{name} 的菜单结构已变化，请核对页面和解析规则")
        entries.append(f"{name} | {'、'.join(pages)}")
        total += len(pages)
    doc = read(SPECS / "页面与字段覆盖清单.md").partition('<a id="DEMO-MENU"></a>')[2]
    section = doc.lstrip().partition("\n## ")[0]
    rows = [line.strip("| ") for line in section.splitlines() if line.startswith("| ")][1:]
    compare("租洗应用、页面名称或顺序", rows, entries)
    count = f"{len(entries)} 个应用共 {total} 个演示入口"
    if count not in section:
        raise ValueError(f"请核对演示入口总数，源码为 {count}")
    return count


def check_versions(saas: Path) -> str:
    root = saas / "app/yixi-server/src/main"
    versions = []
    for schema in ("platform", "company"):
        files = [p for folder in ("resources", "java")
                 for p in (root / folder / "db/migration" / schema).glob("V*")
                 if p.suffix in (".sql", ".java")]
        numbers = []
        for path in files:
            match = re.fullmatch(r"V(\d+)__.+", path.stem)
            if not match:
                raise ValueError(f"需要人工核对迁移文件名 {path.name}")
            numbers.append(int(match[1]))
        if not numbers or len(set(numbers)) != len(numbers):
            raise ValueError(f"{schema} 未找到迁移或版本重复，请核对完整源码")
        versions.append(max(numbers))
    current = f"平台 V{versions[0]}、企业 V{versions[1]}"
    doc = read(SPECS / "领域与技术设计.md").partition('<a id="CODE-BASELINE"></a>')[2]
    compare("迁移最高版本", re.findall(r"平台 V\d+、企业 V\d+", doc.split('id="REPLACE-BASELINE"')[0]), [current])
    return current


def check_open(saas: Path) -> str:
    source = read(saas / "modules/open/src/main/java/com/yixi/module/open/controller/OpenAccessController.java")
    mappings = re.findall(r'@(\w+)Mapping\(\s*"([^"]+)"\s*\)', source)
    if len(mappings) != len(re.findall(r'@\w+Mapping\b', source)) or "@RequestMapping" in source:
        raise ValueError("OpenAccessController 映射形式有变，请人工核对")
    actual = sorted(f"{method.upper()} {path}" for method, path in mappings)
    doc = read(ROOT / "全局规范/系统边界与共用约定.md")
    compare("OpenAccessController 接口", sorted(re.findall(r"`([A-Z]+ /open/[^`\s]+)`", doc)), actual)
    return "、".join(actual)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--web", type=Path, default=ROOT.parent / "yixi-web")
    parser.add_argument("--saas", type=Path, default=ROOT.parent / "yixi-saas")
    args = parser.parse_args()
    failed = False
    for check, path in ((check_menu, args.web), (check_versions, args.saas), (check_open, args.saas)):
        try:
            print("一致", check(path))
        except (OSError, ValueError) as error:
            print("需复核", error, file=sys.stderr)
            failed = True
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
