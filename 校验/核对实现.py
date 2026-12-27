#!/usr/bin/env python3
"""只读核对本地三仓的工程入口、菜单、迁移与机器接口声明。无需启动应用。"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import shlex
import sys
import xml.etree.ElementTree as ET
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


def documented_routes(doc: str) -> list[str]:
    """按名称核对 PC、依赖及终端入口，保留名称与页面路径的对应关系。"""
    current = re.sub(r"<details>.*?</details>", "", doc, flags=re.S)
    # 原功能名与菜单名相同时取原名。改名、附加页面与依赖入口用「当前菜单名」标明。
    routes = re.findall(r"^\| SRC-\d+ \| ([^|\n]+) \| `(rental-[\w-]+/[\w-]+)`", current, re.M)
    routes += re.findall(r"「([^」\n]+)」\s*`(rental-[\w-]+/[\w-]+)`", current)
    known = {path for _, path in routes}
    extra = set(re.findall(r"`(rental-[\w-]+/[\w-]+)(?:\?[^`]+)?`", current)) - known
    if extra:
        raise ValueError(f"页面路径缺少对应菜单名 {sorted(extra)}")
    for section in ("SRC-PRODUCTION", "SRC-LOGISTICS"):
        body = current.partition(f'<a id="{section}"></a>')[2].partition('<a id="')[0]
        intro = body.partition("| SRC |")[0]
        prefix = re.search(r"`/applications/(rental-[\w-]+)/`", intro)
        if not prefix:
            raise ValueError(f"请核对 {section} 的应用路径前缀")
        # 生产表均有入口。物流表还列出规划页面，只取引言中列出的已接入项。
        active = set(re.findall(r"SRC-\d+", intro))
        for number, label, key in re.findall(r"^\| (SRC-\d+) \| ([^|\n]+) \| `([\w-]+)`", body, re.M):
            if section == "SRC-PRODUCTION" or number in active:
                routes.append((label, f"{prefix[1]}/{key}"))
    return sorted(f"{path} | {label}" for label, path in routes)


def check_menu(web: Path) -> str:
    directory = web / "apps/customer-console/src/pages/applications"
    source = read(directory / "applicationPreviewManifest.tsx")
    # 只读 rental-prototype 分组，避免把后续示例应用计入租洗。
    groups = re.split(r'id:\s*"([^"]+)"\s*,\s*name:\s*"[^"]+"\s*,\s*applications:\s*\[', source)
    pairs = list(zip(groups[1::2], groups[2::2]))
    rental = [body for key, body in pairs if key == "rental-prototype"]
    if len(rental) != 1:
        raise ValueError("无法唯一定位租洗演示应用组，请复核菜单声明格式")
    apps = re.split(r'id:\s*"([^"]+)"\s*,\s*name:\s*"([^"]+)"', rental[0])
    entries, routes = [], []
    for app_id, name, body in zip(apps[1::3], apps[2::3], apps[3::3]):
        pages = re.findall(r'\{\s*key:\s*"([^"]+)"\s*,\s*label:\s*"([^"]+)"\s*,?\s*\}', body)
        # 每个父菜单和子页面各有一个 key，无法识别的新结构必须人工核对。
        if not pages or len(re.findall(r'\bkey\s*:', body)) != len(pages) + len(re.findall(r'\bchildren\s*:', body)):
            raise ValueError(f"{name} 的菜单结构已变化，请核对页面和解析规则")
        entries.append(f"{name} | {'、'.join(label for _, label in pages)}")
        routes.extend(f"{app_id}/{key} | {label}" for key, label in pages)
    doc = read(SPECS / "页面与字段覆盖清单.md").partition('<a id="DEMO-MENU"></a>')[2]
    section = doc.lstrip().partition("\n## ")[0]
    rows = [line.strip("| ") for line in section.splitlines() if line.startswith("| ")][1:]
    compare("租洗应用、页面名称或顺序", rows, entries)
    compare("租洗页面路径与菜单名称", documented_routes(doc), sorted(routes))
    workspace = read(directory / "ApplicationWorkspacePage.tsx")
    branch = re.search(r"if\s*\(([^()]+)\)\s*\{\s*return\s+<RentalPrototypeWorkspace\s+pageId=\{page\.key\}", workspace)
    if not branch:
        raise ValueError("请核对租洗工作区分支与页面键传递方式")
    mounted = re.findall(r'application\.id\s*===\s*"([^"]+)"', branch[1])
    compare("租洗工作区挂载的应用", sorted(apps[1::3]), sorted(mounted))
    count = f"{len(entries)} 个应用共 {len(routes)} 个演示入口"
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


def check_backend_commands(saas: Path, checks: str) -> None:
    """只读核对后端手册列出的最低命令及 -pl 引用的模块。"""
    design = read(saas / "docs/software-design.md")
    section = design.partition("## 11. 测试与验证")[2].partition("\n## ")[0]
    commands = re.findall(r"^(?:mvn .+|git diff --check)$", section, re.M)
    row = next((line for line in checks.splitlines() if "`mvn " in line), "")
    compare("后端 mvn 与差异检查命令", re.findall(r"`(mvn [^`]+|git diff --check)`", row), commands)
    pom = ET.fromstring(read(saas / "pom.xml"))
    modules = {node.text for node in pom.findall("./{*}modules/{*}module")}
    for module in re.findall(r"-pl\s+([\w/-]+)", row):
        if module not in modules or not (saas / module / "pom.xml").is_file():
            raise ValueError(f"后端验证命令引用的模块不存在 {module}")


def check_web_commands(web: Path, checks: str) -> None:
    """识别已核对的脚本形式。定义发生变化时只提示复核，绝不执行脚本。"""
    def scripts(folder: str) -> dict:
        package = json.loads(read(web / folder / "package.json"))
        if not isinstance(package, dict) or not isinstance(package.get("scripts"), dict):
            raise ValueError(f"请核对 {folder}/package.json 的 scripts")
        return package["scripts"]

    root = scripts(".")
    commands = set(re.findall(r"`pnpm ([\w:-]+)`", checks))
    missing = {"check", "generate:api", "smoke"} - commands
    unknown = {name for name in commands if not root.get(name)}
    if missing or unknown:
        raise ValueError(f"前端验证清单缺少 {sorted(missing)}，根脚本未定义 {sorted(unknown)}")
    steps = {
        "check:architecture": "node scripts/check-architecture.mjs",
        "check:format": "prettier --check",
        "typecheck": "turbo typecheck",
        "lint": "turbo lint",
        "test": "turbo test",
    }
    chain = root["check"]
    if not isinstance(chain, str) or set(re.split(r"\s*&&\s*", chain)) != {f"pnpm {name}" for name in steps}:
        raise ValueError("请核对 pnpm check 的架构、格式、类型、Lint 和单测步骤")
    for name, command in steps.items():
        script = root.get(name)
        parts = [shlex.split(part) for part in script.split("&&")] if isinstance(script, str) else []
        expected = command.split()
        if not any(args[:len(expected)] == expected for args in parts):
            raise ValueError(f"请核对 pnpm check 中的 {name} 脚本")
    smoke = {
        ".": "turbo smoke",
        "apps/platform-admin": "playwright test --grep @smoke",
        "apps/customer-console": "playwright test --config playwright.config.ts",
        "apps/mobile": 'echo "mobile smoke pending"',
    }
    for directory, expected in smoke.items():
        if scripts(directory).get("smoke") != expected:
            raise ValueError(f"请核对 {directory} 的 smoke 范围和验收说明")
    generate = scripts("packages/api-client").get("generate")
    if root.get("generate:api") != "pnpm --filter @frontend/api-client generate" or not isinstance(generate, str):
        raise ValueError("请核对 pnpm generate:api 与客户端生成入口")
    args = shlex.split(generate)
    if args[:7] != ["cd", "../..", "&&", "openapi-generator-cli", "generate", "-g", "typescript-fetch"]:
        raise ValueError("请核对 generate 使用的生成器与目标语言")
    for flag, path in (("-i", "openapi.json"), ("-o", "src/generated")):
        values = [value for key, value in zip(args, args[1:]) if key == flag]
        if values != [f"./packages/api-client/{path}"]:
            raise ValueError(f"请核对 generate 使用的 {flag} {path}")


def check_engineering(web: Path, saas: Path) -> str:
    """按文档链接检查所选工作区，避免旧示例继续指向已移除的文件。"""
    rules = read(ROOT / "全局规范/系统边界与共用约定.md")
    section = rules.partition('id="ENGINEERING-RULES"')[2].partition('id="BACKEND-BOUNDARY"')[0]
    checks = read(ROOT / "大模型研发流程/开发与验证门禁.md").partition('<a id="CODE-CHECKS"></a>')[2]
    checks = checks.lstrip().partition("\n## ")[0]
    targets = set(re.findall(r'https://github\.com/canasher/(yixi-web|yixi-saas)/blob/[0-9a-f]{40}/([^#)\s]+)',
                             section + checks))
    repos = {"yixi-web": web, "yixi-saas": saas}
    if any((repo, "AGENTS.md") not in targets for repo in repos):
        raise ValueError("前后端编码规范须分别链接到已核对提交的 AGENTS.md")
    for repo, path in sorted(targets):
        if Path(path).is_absolute() or ".." in Path(path).parts or not (repos[repo] / path).is_file():
            raise ValueError(f"本地工程入口无效 {repo}/{path}")

    # 按目标仓开工段落反查规范入口，防止旧文件仍在、必读路径已经改变。
    web_rules = read(web / "AGENTS.md")
    backend = read(saas / "AGENTS.md").partition("## 开始工作前")[2]
    for repo, source in (("yixi-web", web_rules), ("yixi-saas", backend)):
        intro = source.partition("\n## ")[0]
        required = set(re.findall(r"`(docs/[\w./-]+\.md)`", intro))
        missing = sorted(path for path in required if (repo, path) not in targets)
        if not required or missing:
            raise ValueError(f"请复核 {repo}/AGENTS.md 的开工必读路径和规范入口 {missing}")
    examples = re.findall(r'\]\((apps/[^)\s]+\.tsx)\)', web_rules)
    for path in examples:
        if ".." in Path(path).parts or not (web / path).is_file():
            raise ValueError(f"前端参考组件不存在 {path}")
    check_web_commands(web, checks)
    check_backend_commands(saas, checks)
    return f"{len(targets)} 个工程入口、{len(examples)} 个组件示例、前端脚本和后端验证命令"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--web", type=Path, default=ROOT.parent / "yixi-web")
    parser.add_argument("--saas", type=Path, default=ROOT.parent / "yixi-saas")
    args = parser.parse_args()
    failed = False
    items = (
        (check_engineering, (args.web, args.saas)),
        (check_menu, (args.web,)),
        (check_versions, (args.saas,)),
        (check_open, (args.saas,)),
    )
    for check, paths in items:
        try:
            print("一致", check(*paths))
        except (OSError, ValueError, ET.ParseError) as error:
            print("需复核", error, file=sys.stderr)
            failed = True
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
