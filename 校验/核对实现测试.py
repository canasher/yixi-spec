"""公开 CI 只用合成片段验证检查器，真实代码由各自仓库核对。"""
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import 核对实现 as checker


class TestChecks(unittest.TestCase):
    def test_pin(self):
        sha = "a" * 40
        text = "  repository: canasher/yixi-spec\n  ref: " + sha + "\n"
        with patch.object(checker.subprocess, "check_output", return_value=sha):
            for value in ("", text * 2, text.replace(sha, "main"), text.replace(sha, "b" * 40),
                          text.replace("canasher", "other")):
                with patch.object(checker, "read", return_value=value), self.assertRaises(ValueError):
                    checker.check_pin(Path("candidate"))
            with patch.object(checker, "read", return_value=text):
                self.assertIn(sha, checker.check_pin(Path("candidate")))

    def test_agents(self):
        for scope in ("web", "saas"):
            intro = "## 开始工作前\n" if scope == "saas" else ""
            fields = ["canasher/yixi-spec", ".github/workflows/yixi-spec.yml", "AGENTS.md",
                      "大模型研发流程/开发与验证门禁.md", "yixi-spec-verify", "docs/a.md", "docs/adr/",
                      f"python3 -I -B ../yixi-spec/校验/核对实现.py --only {scope} --{scope} ."]
            intro += " ".join(f"`{field}`" for field in fields)
            targets = {"docs/a.md", "docs/adr/README.md"}
            checker.check_agents(scope, intro, targets)
            for field in fields:
                with self.subTest(scope=scope, missing=field), self.assertRaises(ValueError):
                    checker.check_agents(scope, intro.replace(field, "过期"), targets)
            wrong = intro.replace(f"--{scope} .", "--other .")
            with self.assertRaises(ValueError):
                checker.check_agents(scope, wrong, targets)

    def test_mapping_comments(self):
        annotation = '@GetMapping("/open/example")'
        source = 'String url = "https://example.invalid";\n' + annotation
        doc = "`GET /open/example`"
        with patch.object(checker, "read", side_effect=[source, doc]):
            self.assertEqual(checker.check_open(Path(".")), "GET /open/example")
        for comment in ("// " + annotation, "/*\n" + annotation + "\n*/"):
            disabled = source.replace(annotation, comment)
            with patch.object(checker, "read", side_effect=[disabled, doc]), self.assertRaises(ValueError):
                checker.check_open(Path("."))

    def test_formal_menu(self):
        # 合成七个入口，校验真实目录、授权、路由三处的约束及恢复。
        menus = "export const customerConsoleMenuManifest: Item[] = ["
        router = ("<RequireCompanySession><CompanyPermissionBoundary><CustomerConsoleLayout />"
                  "</CompanyPermissionBoundary></RequireCompanySession>"
                  'path: "/login", path: "/", path: "*", path: "*",')
        for key in ["applications", "home"] + [f"test{n}" for n in range(5)]:
            code = "application" if key == "applications" else key
            perm = "null" if key == "home" else f"COMPANY_PERMISSION_CODES.{code}.view"
            menus += (f'{{key: "{key}",label: "{key}",routePath: "/{key}",'
                      f'serverMenuResourceCode: "company.console.{code}",requiredPermission: {perm}}},')
            router += (f'path: "{key}", element: (<RequireCustomerMenuItem menuKey="{key}">'
                       f'<{key.capitalize()}Page /></RequireCustomerMenuItem>),')
        fixture = [menus + "];", router,
                   'if (!item || !isCustomerConsoleMenuItemAllowed(item, menu, grantedCodeSet)) { return <Result status="403"',
                   "queryFn: () => companyApi.listApplications()"]
        with TemporaryDirectory() as folder:
            web = Path(folder)
            for index, old, replacement in (
                (0, "COMPANY_PERMISSION_CODES.application.view", "null"),
                (0, 'routePath: "/test1"', 'routePath: "/test0"'),
                (1, '<ApplicationsPage />', '<OtherPage />'),
                (1, 'menuKey="test1"', 'menuKey="test2"'),
                (1, '<CompanyPermissionBoundary>', ''),
                (2, 'status="403"', 'status="200"'),
                (3, "companyApi.listApplications()", "[]"),
                (3, "queryFn:", "RentalPrototypeWorkspace queryFn:"),
            ):
                broken = fixture.copy()
                self.assertIn(old, broken[index])
                broken[index] = broken[index].replace(old, replacement)
                with self.subTest(old=old), patch.object(checker, "read", side_effect=broken), self.assertRaises(ValueError):
                    checker.check_formal_menu(web)
            demo = web / "apps/customer-console/src/pages/laundry/demo"
            demo.mkdir(parents=True)
            with self.assertRaises(ValueError):
                checker.check_formal_menu(web)
            demo.rmdir()
            with patch.object(checker, "read", side_effect=fixture):
                self.assertIn("7 个正式入口", checker.check_formal_menu(web))
            with self.assertRaises(FileNotFoundError):
                checker.check_menu(web)


if __name__ == "__main__":
    unittest.main()
