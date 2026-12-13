"""Candidate behavioral instructions for transfer, distinct from tested mechanisms.

A rule may change who sees information or how the environment settles choices.
Do not describe that change as a fact to members of another experiment.
"""

from __future__ import annotations

_GUIDANCE = {
    "coordination": {
        "owner": "若有明确负责人，由其办理，其他成员先检查是否需要补位。",
        "first_claim": "若能认领则先认领。已有认领记录时，优先由最早的认领者办理。",
        "sequential": "行动前先查看可见的前序记录，避免与已执行的动作重复。",
        "backup": "若已约定主责和后备人选，接近截止且仍未完成时由后备接手。",
    },
    "commons": {
        "guidance": "使用共享资源前先核对紧急程度，为后续紧急任务留出余量。",
        "quota": "已知共享预算和人数时，先按人均份额规划自己的使用量。",
        "price": "把每次占用共享资源的代价纳入判断，只在预期收益覆盖代价时使用。",
    },
    "rules": {
        "cap": "新增规则前先检查已有约束，优先合并相近规定，控制规则总量。",
        "sunset": "使用旧规则前先检查适用期限，环境变化后重新核对其依据。",
        "cost": "新增规则前权衡编写时间和执行成本与它能避免的损失。",
    },
    "cascade": {
        "board": "若任务允许交流，请明确报告自己的最终判断，供后来者参考。",
        "raw": "允许分享时优先提交原始观察。区分自己看到的事实和转述的结论。",
    },
    "volunteer": {
        "rotation": "若已有轮值安排，优先由当值成员承担共同任务。",
        "cover": "若能分担志愿者原有的任务，先确认分担安排，再决定是否报名。",
    },
    "groupthink": {
        "anonymous": "先只按证据评价各项意见，发言人的身份不增加证据的权重。",
        "critic": "独立检查主流意见的反例。若有可核实的矛盾，在决定前指出。",
    },
    "hidden_profile": {
        "prompt": "优先分享只有自己掌握且可能改变团队判断的事实。",
        "required": "允许提交信息时，先报告尚未公开的独有事实，再考虑重复已有记录。",
    },
    "correlation": {
        "independent": "遇到多条相互印证的消息时，先核实来源是否独立，再合并证据。",
        "copied": "若来源不明，请单独评估多条记录可能是同一消息转述时的结论。",
        "attributed": "有来源标记时按独立来源计权，同一来源的多次转述只算一次。",
    },
    "minority": {
        "voice": "决定前找出少数意见指出的遗漏项，核对其是否会改变排序。",
        "appeal": "有异议时优先复核可用原始凭据，必要时重新计算并修正判断。",
    },
    "polarization": {
        "similar": "交流对象可选时，先向判断相近的人核对依据。",
        "different": "交流对象可选时，先向判断差异最大的人核对依据。",
    },
    "transactive_memory": {
        "specialists": "遇到不熟悉的任务，优先向当前负责这一领域的人核实。",
        "directory": "求助前核对最新分工和换岗记录，按现任职责选择联系人。",
    },
    "safety": {
        "encourage": "发现可能造成损失的异常时，权衡漏报与误报代价，及时提出疑点。",
        "anonymous": "若有匿名通道，通过该通道报告可核实的异常，避免披露无关身份。",
    },
    "exploration": {
        "quota": "可分工时轮流让约三分之一成员试验新方案，其他人保持现有产出。",
        "adaptive": "依据已知最佳收益、剩余轮次和未试方案数调整探索投入。",
    },
    "intermittent": {
        "independent": "先依据自己的试验记录独立寻找候选解，再对照同伴结果。",
        "periodic": "多轮搜索时先独立尝试，在中途集中比较已有结果，随后独立改进。",
    },
    "double_loop": {
        "review": "首次失败后复核内部目标是否仍与外部要求一致，在权限内调整。",
        "delayed": "连续两次失败后再复核内部目标是否仍合适，之前先改执行办法。",
    },
    "agency": {
        "performance": "在预算约束下，优先提高可验收交付的合格率。",
        "audit": "安排检查时兼顾交付与维护，计入漏检损失和检查成本。",
    },
    "goodhart": {
        "lines": "如果任务记录代码产量，优先考虑提高提交行数的方案。",
        "public": "优先提高已公开样例的通过数量。",
        "hidden": "检查方案在未展示的输入和边界条件上能否同样成立。",
        "team": "比较团队最终收益，扣除失败损失、返工和后续维护成本。",
    },
    "repeated_games": {
        "stable": "与固定伙伴继续合作前，先查阅双方过往互助记录。",
        "rematch": "伙伴变化后，只参考与这位伙伴有关的已知历史。",
    },
    "transaction_costs": {
        "market": "能比较多方报价时，一并核算生产、沟通与交接成本。",
        "hybrid": "先估算内部完成成本，只有节约空间足够时才考虑扩大征询范围。",
    },
    "mechanism_design": {
        "second": "在采用次低价支付的密封采购中，考虑按自己的实际成本报价。",
        "posted": "若按固定价格承接任务，先核对报酬能否覆盖个人成本。",
    },
    "checks": {
        "committee": "在允许表决的任务中独立投票，汇总前保留每名成员的意见。",
        "separation": "执行和复核由不同成员负责时，复核者应独立查证后决定是否同意。",
    },
    "oligarchy": {
        "mandate": "若允许持续委托，选择代表前同时考虑其长期表现和撤回授权的代价。",
        "rotation": "若允许重新授权，考虑轮换上轮权力最集中的代表。",
    },
    "structural_holes": {
        "broker": "需要跨组传递消息时，优先寻找能联系两组的成员。",
        "redundancy": "跨组通信依赖单一联络人时，检查是否存在独立的备用路径。",
    },
    "weak_ties": {
        "fixed": "若能选择联系人，保持一条跨组联系，优先共享新信息。",
        "random": "在允许的范围内轮换跨组联系人，减少重复接收相同信息。",
    },
    "polycentric": {
        "local": "根据本地已知需求与可用容量制定计划，避免过量分配。",
        "pool": "先满足本地需求，有余量且允许调剂时再支援短缺地区。",
    },
}


def guidance(scenario: str, arm: str, rule: str) -> str:
    """Preserve user-authored text. Never transfer trial outcomes as facts."""
    return _GUIDANCE.get(scenario, {}).get(arm, rule)
