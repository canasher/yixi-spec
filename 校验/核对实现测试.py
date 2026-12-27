"""公开 CI 只用合成片段验证检查器，真实代码由各自仓库核对。"""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import 核对实现 as checker


class TestChecks(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
