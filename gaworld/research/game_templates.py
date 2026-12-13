"""Teaching cases and fixed games. Creating a design here needs neither a model nor storage."""

from __future__ import annotations

import time
from typing import Any

from gaworld.research import game_classics
from gaworld.research import serious_game as sg

TEMPLATE_IDS = ("lift", "library", *game_classics.CLASSIC_IDS)


def _lift() -> dict[str, Any]:
    roles: list[dict[str, Any]] = [
        {
            "id": "ground",
            "name": "一楼住户代表",
            "public": "代表一楼两户，卧室靠近拟建井道。",
            "goal": "让两户免交安装费，争取可复查的隔声承诺。",
            "private": "你愿意看替代方案，但不接受只作口头保证。",
            "private_facts": [
                {"id": "window", "text": "两户都愿意配合入户测噪。", "disclosable": True},
                {"id": "limit", "text": "若隔声措施和复测费用有着落，你可以放弃现金补偿。"},
            ],
        },
        {
            "id": "upper",
            "name": "高层住户代表",
            "public": "受二至六楼十户委托，希望减少上下楼的困难。",
            "goal": "争取尽快开工，拿出各层都付得起的出资办法。",
            "private": "低楼层反对十户均摊。你只能代表本次讨论，不能替各户垫钱。",
            "private_facts": [
                {"id": "tiers", "text": "四至六楼六户愿意按楼层多出一些。", "disclosable": True},
                {"id": "limit", "text": "十户首次出资总额最多 34 万元。"},
            ],
        },
        {
            "id": "manager",
            "name": "物业经理",
            "public": "负责核对施工报价和安排后续维保。",
            "goal": "确保施工和每年维保都有明确的付款人，写清投诉处理办法。",
            "private": "物业没有日常垫付维保费的预算。",
            "private_facts": [
                {"id": "quote", "text": "隔声改造的报价包含一次交付后复测。", "disclosable": True},
                {"id": "limit", "text": "你最多可动用 3000 元机动费处理一次复测争议。"},
            ],
        },
    ]
    return {
        "schema_version": 2,
        "game_type": "negotiation",
        "title": "老楼加装电梯",
        "summary": "虚构教学案例。一楼担心噪声，高层盼着出行方便。三方要谈清安装费、隔声改造和后续维保由谁承担。",
        "setting": (
            "虚构教学案例。梧桐里一栋六层楼共 12 户。电梯安装费 32 万元，另加隔声改造需 2 万元，"
            "维保每年 6000 元。三方最多谈四轮。提案公开后，包括提案人在内的三方都要明确接受同一版本。"
            "改条款后需重新确认，也可以保留分歧。"
        ),
        "roles": roles,
        "negotiation": {"issues": ["费用分摊与噪声补偿"], "required_roles": [r["id"] for r in roles]},
        "rounds": [
            {
                "title": f"第 {i} 轮 · 费用分摊与噪声补偿",
                "event": "三方首次碰面，还没有出资方案。" if i == 1 else "根据已公开的提案与回应继续讨论。",
                "prompt": "提出条件或回应已有方案，说明哪些费用由谁承担。",
            }
            for i in range(1, 5)
        ],
        "indicators": [
            {
                "id": "authors",
                "name": "提出过方案的角色数",
                "initial": 0,
                "min": 0,
                "max": 3,
                "unit": "人",
                "description": "成功提交提案的角色各计一次，同轮编号冲突的提交不计。该人数不代表同意人数。",
                "concept_id": "lift_distinct_proposers",
                "definition_version": "1",
                "method": "registered_rules",
            },
            {
                "id": "coverage",
                "name": "方案覆盖的事项",
                "initial": 0,
                "min": 0,
                "max": 3,
                "unit": "项",
                "description": "取单份公开提案中明确责任方的最多项数。安装出资、噪声处理、年度维保各计一项。",
                "concept_id": "lift_proposal_coverage",
                "definition_version": "1",
                "method": "model_estimate",
            },
        ],
        "rules": [
            {
                "id": "first_proposal_" + r["id"],
                "actor": r["id"],
                "intent": "propose",
                "target": "indicator:authors",
                "delta": 1,
                "once": True,
                "source": "教学案例按角色统计首次提案",
            }
            for r in roles
        ],
        "learning_objectives": ["区分一次性出资与长期责任。", "识别各方能公开的条件和仍需核实的承诺。"],
        "scoring": [
            {"criterion": "方案可行性", "description": "能核对金额和责任人，指出缺口或提出替代方案。"},
            {"criterion": "回应分歧", "description": "回应其他角色的具体顾虑，有依据地接受或拒绝。"},
        ],
        "debrief_questions": ["哪条公开信息改变了讨论？", "来年出现噪声投诉时，哪一方需要做什么？"],
    }


def _library() -> dict[str, Any]:
    return {
        "schema_version": 2,
        "game_type": "scenario",
        "title": "图书馆延时开放试点",
        "summary": "虚构教学案例。用 1.2 万元安排四周夜场。先选开放范围，再分座位，最后应对人手减少。",
        "setting": (
            "虚构教学案例。河湾图书馆计划试开四周夜场，每周最多四晚。总预算 1.2 万元，最多排 40 人次晚班。"
            "只开阅览室每晚有 40 座，花 500 元，需 2 人。开全馆每晚有 80 座，花 1000 元，需 3 人。"
            "每轮三人各选一项并说明理由。两票即可形成暂定方案，三票各异时记录分歧，保留原方案。"
        ),
        "roles": [
            {
                "id": "director",
                "name": "馆长",
                "public": "负责试点预算和开放公告。",
                "goal": "在预算内提供足够的夜间座位，并向读者解释调整。",
                "private": "未花完的预算可以退回。下月没有追加经费。",
            },
            {
                "id": "staff",
                "name": "值班馆员",
                "public": "负责排班和入口登记。",
                "goal": "控制晚班负担，确保分座办法在入口处能执行。",
                "private": "两名同事需要接送家人，最怕临时改班。",
            },
            {
                "id": "reader",
                "name": "读者代表",
                "public": "收集晚下班读者和附近居民的需求。",
                "goal": "兼顾无法提前预约和到馆较晚的人，争取可预期的开放时间。",
                "private": "你常常要到傍晚才能确认自己当天是否加班。",
            },
        ],
        "rounds": [
            {
                "title": "先排四周夜场",
                "event": "门口有读者希望每晚都能来，另一些人希望能进全馆查资料。",
                "prompt": "你支持哪张排期表？算一算座次、晚班和费用。",
                "options": ["16 晚阅览室", "12 晚全馆", "8 晚阅览室和 8 晚全馆"],
            },
            {
                "title": "座位留给谁",
                "event": "有人担心下班后到馆已经没座，也有人不会用线上预约。此轮只讨论分座方式。",
                "prompt": "你和谁的需求最难兼顾？说明空座怎样释放。",
                "options": ["全部现场领取", "全部提前预约", "一半预约，一半现场领取"],
            },
            {
                "title": "晚班只剩 28 人次",
                "event": "开馆前，馆员被抽调。四周可排晚班降至 28 人次，原排期作废，分座安排可沿用。",
                "prompt": "重新选择排期，向受影响的读者说明变化。无多数意见时暂缓试点，排期归零。",
                "options": ["14 晚阅览室", "9 晚全馆", "4 晚阅览室和 8 晚全馆"],
            },
        ],
        "indicators": [
            {
                "id": "seats",
                "name": "计划提供座次",
                "unit": "座次",
                "initial": 0,
                "min": 0,
                "max": 1280,
                "description": "按当前排期，每晚阅览室 40 座次，全馆 80 座次，未定排期计零。实际到馆人数未知。",
                "concept_id": "library_planned_seat_nights",
                "definition_version": "1",
                "method": "model_estimate",
            },
            {
                "id": "shifts",
                "name": "计划晚班",
                "unit": "人次",
                "initial": 0,
                "min": 0,
                "max": 40,
                "description": "按当前排期，每晚阅览室 2 人次，全馆 3 人次，未定排期计零。",
                "concept_id": "library_planned_staff_shifts",
                "definition_version": "1",
                "method": "model_estimate",
            },
        ],
        "learning_objectives": ["核算座次与晚班，在人手变化后调整排期。", "找出分座办法会遗漏的读者。"],
        "scoring": [
            {"criterion": "资源核算", "description": "能核对预算和当轮人手上限，及时修正失效方案。"},
            {"criterion": "服务公平", "description": "指出具体受影响的人，说明分座与空座处理办法。"},
        ],
        "debrief_questions": ["哪类读者最难拿到座位？", "人手减少后，保留更多开放晚数会牺牲什么？"],
    }


def make_game(template_id: str) -> dict[str, Any]:
    """Build an independent, unsaved game record for the caller to own and persist."""
    if template_id == "lift":
        case = _lift()
    elif template_id == "library":
        case = _library()
    elif template_id in game_classics.CLASSIC_IDS:
        case = game_classics.make_spec(template_id)
    else:
        raise ValueError("未知的严肃游戏模板")
    return {
        "id": sg._new_id("sg"),
        "description": case["summary"],
        "provider": "",
        "created_at": time.time(),
        "spec": sg.normalize_spec(case),
        "template_id": template_id,
    }
