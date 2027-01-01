#!/usr/bin/env python3
"""只检查首批收口记录的一致性，不签发验收结论或发布许可。"""
import argparse
from copy import deepcopy
from datetime import datetime
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import 检查执行记录 as records

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "业务/租洗/共用规范/首批开发与验收.md"
SPEC, API, WEB = ("canasher/yixi-" + x for x in ("spec", "saas", "web"))
IDS = [f"AT{i:02}" for i in range(1, 19)]
TASKS = ["TASK-00", "TASK-01", "TASK-02", "TASK-03", "TASK-18"]
RULES = {"BR-R001", "BR-R002", "BR-R003", "BR-R029", "BR-R030", "BR-R031"}
CI = {"spec": SPEC, "saas": API, "web": WEB, "verify": API, "integration": API}
need = records.need


def template():
    body = DOC.read_text(encoding="utf-8")
    rows = re.findall(r"^\| (AT\d\d) \| ([^|\n]+) \|$", body, re.M)
    need([x for x, _ in rows] == IDS, "主版须逐条定义 AT01 至 AT18")
    cards = re.findall(r"^\| (T\d\d) ", body, re.M)
    need(cards == [f"T{i:02}" for i in range(1, 9)], "主版工作卡发生变化")
    return dict(execution_id=None, rule_set_version=None, revisions={},
                ci={k: dict(check_id=None, commit=None, status="NOT_RUN", evidence=None) for k in CI},
                items=[dict(id=k, criterion=v, status="NOT_RUN", environment=None, scope=None,
                            sample=None, action=None, actual=None, time=None, evidence=None,
                            reviewer=None, revisions={}) for k, v in rows])


def verify(record, data):
    records.validate(record, "verify")
    need(record["kind"] == "BUSINESS" and record["mode"] == "IMPLEMENTATION", "只接收正式业务执行记录")
    need(set(TASKS) <= set(record["task_ids"]), "缺少首批关联任务")
    need(RULES <= {x["id"] for x in record["rule_decisions"]}, "缺首批规则的切片采纳依据")
    need(all(data[k] == record[k] for k in ("execution_id", "rule_set_version")), "执行编号或规则版本不符")
    need({API, WEB} <= record["candidates"].keys(), "首批收口必须含前后端两份实际交付")
    versions = {r: record["candidates"].get(r, record["baselines"][r]) for r in (SPEC, API, WEB)}
    expected = template()
    need(data.keys() == expected.keys() and versions == data["revisions"], "首批三仓版本不一致")
    need(data["ci"].keys() == CI.keys(), "三仓检查或后端构建记录缺失")
    checks = {x["id"]: x for x in record["checks"]}
    seen = set()
    for name, repo in CI.items():
        item = data["ci"][name]
        need(item.keys() == expected["ci"][name].keys() and item["status"] == "PASS"
             and item["commit"] == versions[repo] and records.text(item["evidence"]),
             f"{name} 检查状态、证据或候选版本不符")
        key = item["check_id"]
        if repo == SPEC and SPEC not in record["candidates"]:
            need(key is None, "只读规范基线须独立绑定证据")
            continue
        need(records.text(key) and key not in seen and key in record["required_checks"],
             f"{name} 缺少独立的必需检查")
        seen.add(key)
        check = checks[key]
        need(check["repository"] == repo and check["evidence_ref"] == item["evidence"],
             f"{name} 检查的仓库或证据不符")
    need(type(data["items"]) is list and len(data["items"]) == len(IDS), "验收项数量不符")
    for item, base in zip(data["items"], expected["items"]):
        label = base["id"]
        need(item.keys() == base.keys() and item["id"] == label and item["criterion"] == base["criterion"],
             f"{label} 编号、字段或判据已改变")
        need(item["status"] == "PASS" and item["revisions"] == versions, f"{label} 未通过或使用旧版本")
        need(all(records.text(v) for key, v in item.items() if key != "revisions"), f"{label} 证据不完整")
        need(datetime.fromisoformat(item["time"].replace("Z", "+00:00")).tzinfo is not None,
             f"{label} 时间缺时区")


def self_test():
    # 所有记录仅存在内存，绝不写入业务验收数据。
    record = records.read_record(ROOT / "大模型研发流程/模板/任务执行记录.json")
    v = {r: x * 40 for r, x in zip((SPEC, API, WEB), "abc")}
    record.update(kind="BUSINESS", mode="IMPLEMENTATION", is_template=False, execution_id="fixture",
                  goal="内存自测", authorization_ref="合成", baselines={r: "d"*40 for r in v},
                  candidates={API: v[API], WEB: v[WEB]}, task_ids=TASKS, rule_set_version="fixture",
                  rule_decisions=[dict(id=k, status="ADOPTED", evidence_ref="合成") for k in sorted(RULES)],
                  allowed_paths=[r + ":fixture" for r in (API, WEB)],
                  required_checks=[k for k in CI if k != "spec"])
    record["baselines"][SPEC] = v[SPEC]
    when = "2027-01-01T00:00:00Z"
    record["checks"] = [dict(id=k, repository=r, commit=v[r], status="PASS", exit_code=0,
                             command="fixture", environment="memory", executed_at=when,
                             evidence_ref=k, reason=None) for k, r in CI.items() if r != SPEC]
    record["review"].update(status="PASS", candidates=record["candidates"], reviewer="fixture", evidence_ref="内存")
    data = template()
    data.update(execution_id="fixture", rule_set_version="fixture", revisions=v,
                ci={k: dict(check_id=k if r != SPEC else None, status="PASS", commit=v[r], evidence=k)
                    for k, r in CI.items()})
    for item in data["items"]:
        item.update(status="PASS", revisions=v, environment="memory", scope="fixture", sample="合成",
                    action="合成", actual="合成", time=when, evidence="内存", reviewer="fixture")
    verify(record, data)
    mutations = [
        lambda r, d: d.update(template()),
        lambda r, d: r.update(mode="SIMULATION"),
        lambda r, d: r.update(task_ids=TASKS[:-1]),
        lambda r, d: r["review"].update(status="BLOCKED"),
        lambda r, d: d["ci"].pop("verify"),
        lambda r, d: d["ci"]["web"].update(status="NOT_RUN"),
        lambda r, d: d["ci"]["saas"].update(commit="a"*40),
        lambda r, d: d["items"].pop(),
        lambda r, d: d["items"][1].update(id="AT01"),
        lambda r, d: d["items"][2].update(criterion="跳过越权"),
        lambda r, d: d["items"][3].update(status="BLOCKED"),
        lambda r, d: d["items"][4].update(revisions={**v, API: "e"*40}),
        lambda r, d: d["items"][5].update(evidence=" "),
        lambda r, d: d["items"][6].update(time="2027-01-01"),
        lambda r, d: r["rule_decisions"][0].update(status="PENDING"),
        lambda r, d: r["rule_decisions"][0].update(id="BR-R999"),
        lambda r, d: r.update(execution_id="different"),
        lambda r, d: r.update(rule_set_version="different"),
        lambda r, d: d["ci"]["verify"].update(check_id="saas"),
        lambda r, d: d["ci"]["web"].update(evidence="other"),
        lambda r, d: r["required_checks"].remove("verify"),
        lambda r, d: r["checks"][2].update(status="NOT_RUN", executed_at=None, exit_code=None),
    ]
    for i, mutate in enumerate(mutations, 1):
        a, b = deepcopy(record), deepcopy(data)
        mutate(a, b)
        try:
            verify(a, b)
        except ValueError:
            continue
        raise ValueError(f"未能拒绝反例 {i}")
    verify(record, data)
    print(f"首批收口自测通过。8 张卡，18 条判据，{len(mutations)} 个反例，恢复后复核通过。仅合成证据。")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--self-test", action="store_true")
    group.add_argument("--template", action="store_true")
    group.add_argument("--verify", nargs=2, type=Path, metavar=("RECORD", "CASES"))
    args = parser.parse_args()
    if args.self_test:
        self_test()
    elif args.template:
        print(json.dumps(template(), ensure_ascii=False, indent=2))
    else:
        verify(*(records.read_record(p) for p in args.verify))
        print("首批记录声明一致。仍需人工核查证据、授权、覆盖及审批。")


if __name__ == "__main__":
    try:
        main()
    except (KeyError, TypeError, ValueError, AttributeError, OSError, RecursionError) as exc:
        sys.exit(f"首批记录未通过 {exc}")
