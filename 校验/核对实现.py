#!/usr/bin/env python3
"""只读核对工程入口、菜单、迁移与机器接口声明。默认需要本地三仓，不启动应用。"""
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


def documented_menu() -> tuple[list[str], list[str]]:
    """规范仓可独立比对各应用的页面集合；实际菜单顺序与页面键另查前端。"""
    doc = read(SPECS / "页面与字段覆盖清单.md").partition('<a id="DEMO-MENU"></a>')[2]
    section = doc.lstrip().partition("\n## ")[0]
    rows = [line.strip("| ") for line in section.splitlines() if line.startswith("| ")][1:]
    menus = {}
    for row in rows:
        name, _, labels = row.partition(" | ")
        pages = labels.split("、")
        if not name or name in menus or not all(pages) or len(set(pages)) != len(pages):
            raise ValueError(f"请核对演示应用和页面名称 {row}")
        menus[name] = sorted(pages)

    routes = documented_routes(doc)
    grouped = {}
    paths = set()
    for route in routes:
        path, _, label = route.partition(" | ")
        if path in paths:
            raise ValueError(f"演示页面路径重复 {path}")
        paths.add(path)
        grouped.setdefault(path.split("/")[0], []).append(label)
    if not rows or sorted(menus.values()) != sorted(sorted(pages) for pages in grouped.values()):
        raise ValueError("演示菜单与路径表中的页面名称或应用分组不一致")
    counts = re.findall(r"(\d+) 个应用共 (\d+) 个演示入口", section)
    if counts != [(str(len(rows)), str(len(routes)))]:
        raise ValueError(f"请核对演示入口总数，表内为 {len(rows)} 个应用共 {len(routes)} 个演示入口")
    return rows, routes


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
    rows, documented = documented_menu()
    compare("租洗应用、页面名称或顺序", rows, entries)
    compare("租洗页面路径与菜单名称", documented, sorted(routes))
    workspace = read(directory / "ApplicationWorkspacePage.tsx")
    branch = re.search(r"if\s*\(([^()]+)\)\s*\{\s*return\s+<RentalPrototypeWorkspace\s+pageId=\{page\.key\}", workspace)
    if not branch:
        raise ValueError("请核对租洗工作区分支与页面键传递方式")
    mounted = re.findall(r'application\.id\s*===\s*"([^"]+)"', branch[1])
    compare("租洗工作区挂载的应用", sorted(apps[1::3]), sorted(mounted))
    return f"{len(entries)} 个应用共 {len(routes)} 个演示入口"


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
    # 保留字符串（含 URL），避免把注释掉的接口当成有效映射。
    source = re.sub(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/', r'\1', source, flags=re.S)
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


def engineering_docs(scope: str) -> tuple[set[str], str]:
    """只读规范内的工程链接和命令，不推断链接指向的私有文件是否存在。"""
    rules = read(ROOT / "全局规范/系统边界与共用约定.md")
    section = rules.partition('id="ENGINEERING-RULES"')[2].partition('id="BACKEND-BOUNDARY"')[0]
    checks = read(ROOT / "大模型研发流程/开发与验证门禁.md").partition('<a id="CODE-CHECKS"></a>')[2]
    checks = checks.lstrip().partition("\n## ")[0]
    if not checks:
        raise ValueError("缺少 CODE-CHECKS 验证清单")
    link = rf"\]\(https://github\.com/canasher/yixi-{scope}/blob/([^/)\s]+)/([^#)\s]+)(?:#[^)\s]+)?\)"
    if not any(path == "AGENTS.md" for _, path in re.findall(link, section)):
        raise ValueError(f"编码规范须链接到 yixi-{scope} 的 AGENTS.md")
    targets = set()
    for sha, path in re.findall(link, section + checks):
        if not re.fullmatch(r"[0-9a-f]{40}", sha) or Path(path).is_absolute() or ".." in Path(path).parts:
            raise ValueError(f"请核对 yixi-{scope} 工程链接的固定提交和相对路径 {sha}/{path}")
        targets.add(path)
    return targets, checks


def check_spec() -> str:
    rows, routes = documented_menu()
    links = sum(len(engineering_docs(scope)[0]) for scope in ("web", "saas"))
    return f"规范内 {len(rows)} 个应用、{len(routes)} 个演示入口、{links} 个工程链接（未核对源码）"


def check_agents(scope: str, agents: str, targets: set[str]) -> None:
    """两仓开工清单要和规范表双向一致，示例命令从代码仓根目录执行。"""
    repo = f"yixi-{scope}"
    start = agents if scope == "web" else agents.partition("## 开始工作前")[2]
    intro = start.partition("\n## ")[0]
    required = {path + "README.md" if path.endswith("/") else path
                for path in re.findall(r"`(docs/[\w./-]+(?:\.md|/))`", intro)}
    expected = {path for path in targets if path.startswith("docs/")}
    if not required or required != expected:
        raise ValueError(f"请复核 {repo}/AGENTS.md 的开工必读路径和规范入口 {sorted(required ^ expected)}")
    fields = set(re.findall(r"`([^`\n]+)`", intro))
    command = f"python3 -I -B ../yixi-spec/校验/核对实现.py --only {scope} --{scope} ."
    missing = {"canasher/yixi-spec", "AGENTS.md", "大模型研发流程/开发与验证门禁.md",
               ".github/workflows/yixi-spec.yml", "yixi-spec-verify", command} - fields
    if missing:
        raise ValueError(f"{repo}/AGENTS.md 开工段缺少规范入口或核对命令 {sorted(missing)}")


def check_engineering(scope: str, root: Path) -> str:
    """按目标仓开工段落反查规范入口，并验证本地文件和脚本声明。"""
    targets, checks = engineering_docs(scope)
    repo = f"yixi-{scope}"
    for path in sorted(targets):
        if not (root / path).is_file():
            raise ValueError(f"本地工程入口无效 {repo}/{path}")
    agents = read(root / "AGENTS.md")
    check_agents(scope, agents, targets)
    if not re.search(r"`AGENTS\.md`|\[AGENTS\.md\]\(AGENTS\.md\)", read(root / "CLAUDE.md")):
        raise ValueError(f"{repo}/CLAUDE.md 应指向根目录 AGENTS.md")
    summary = f"{repo} 的 {len(targets)} 个工程入口"
    if scope == "saas":
        check_backend_commands(root, checks)
        return f"{summary}、后端验证命令"
    examples = re.findall(r'\]\((apps/[^)\s]+\.tsx)\)', agents)
    for path in examples:
        if ".." in Path(path).parts or not (root / path).is_file():
            raise ValueError(f"前端参考组件不存在 {path}")
    check_web_commands(root, checks)
    return f"{summary}、{len(examples)} 个组件示例、前端脚本"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--only", choices=("spec", "web", "saas"), action="append",
                        help="spec 只查规范内部一致性，web 或 saas 分别核对规范与指定源码仓")
    parser.add_argument("--web", type=Path, default=ROOT.parent / "yixi-web")
    parser.add_argument("--saas", type=Path, default=ROOT.parent / "yixi-saas")
    args = parser.parse_args()
    if args.only and len(args.only) > 1:
        parser.error("--only 只能指定一次。核对三仓时省略该参数")
    scope = args.only[0] if args.only else None
    failed = False
    items = []
    if scope == "spec":
        items.append((check_spec, ()))
    if scope in (None, "web"):
        items.extend(((check_engineering, ("web", args.web)), (check_menu, (args.web,))))
    if scope in (None, "saas"):
        items.extend(((check_engineering, ("saas", args.saas)),
                      (check_versions, (args.saas,)), (check_open, (args.saas,))))
    for check, paths in items:
        try:
            print("一致", check(*paths))
        except (OSError, ValueError, ET.ParseError) as error:
            print("需复核", error, file=sys.stderr)
            failed = True
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
