"""The event bank: what a city can grow on its own, and what only a shock
can produce.

The bank is closed on purpose. An event that is not in here is not something
GAWorld's environment generator can grow, so the module answers "this can
only be shocked into the city" instead of pretending to predict it. Every
entry carries an ``honest_note`` saying how far the mechanism actually goes,
because the repo has no health variable and no employer entity — the bank
stops at "行业景气回落" and never says "某厂倒闭".
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any

ORIGIN_ENDOGENOUS = "endogenous"
ORIGIN_EXOGENOUS = "exogenous"

ORIGINS = (ORIGIN_ENDOGENOUS, ORIGIN_EXOGENOUS)


@dataclass(frozen=True)
class EventSpec:
    """One event the forecast module knows how to look for and to inject."""

    id: str
    name: str
    origin: str
    summary: str
    honest_note: str
    shock_text: str
    severity: float = 0.6
    forms: tuple[str, ...] = ()
    signature: dict[str, Any] = field(default_factory=dict)
    state_effects: dict[str, float] = field(default_factory=dict)
    impacts: tuple[str, ...] = ()

    @property
    def endogenous(self) -> bool:
        return self.origin == ORIGIN_ENDOGENOUS

    @property
    def detectable(self) -> bool:
        """Whether the city can be *watched* for this event."""
        return self.endogenous and bool(self.signature.get("keywords"))

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "origin": self.origin,
            "summary": self.summary,
            "honest_note": self.honest_note,
            "shock_text": self.shock_text,
            "severity": self.severity,
            "forms": list(self.forms),
            "signature": dict(self.signature),
            "state_effects": dict(self.state_effects),
            "impacts": list(self.impacts),
        }


def _sig(
    event_type: str,
    topic: str,
    keywords: list[str],
    min_severity: float = 0.3,
) -> dict[str, Any]:
    return {"type": event_type, "topic": topic, "keywords": list(keywords), "min_severity": min_severity}


#: The built-in bank. Endogenous entries are what the environment generator
#: can produce on its own (natural / macro / policy domains); exogenous
#: entries are only ever injected.
EVENT_BANK: tuple[EventSpec, ...] = (
    EventSpec(
        id="cold_wave",
        name="寒潮",
        origin=ORIGIN_ENDOGENOUS,
        summary="强冷空气南下，气温骤降并可能伴生雨雪冰冻。",
        honest_note="天气域的事件由环境生成器每天产出，可被签名匹配到。",
        shock_text="一股强冷空气今天抵达本市，气温骤降并伴有雨雪，路面结冰，生活出行受到明显影响。",
        severity=0.6,
        forms=("持续低温", "急剧降温", "雨雪冰冻", "供暖不足"),
        signature=_sig(
            "natural",
            "extreme",
            [
                "寒潮",
                "冷空气",
                "寒流",
                "大幅降温",
                "强降温",
                "气温骤降",
                "骤冷",
                "低温",
                "雨雪冰冻",
                "冰冻",
                "霜冻",
                "暴雪",
                "严寒",
            ],
            0.3,
        ),
        state_effects={"stress": 0.15, "mobility_intent": -0.1, "econ_security": -0.05},
        impacts=("户外作业暂停", "公共交通班次减少", "取暖支出上升", "呼吸道不适增加"),
    ),
    EventSpec(
        id="rainstorm_flood",
        name="暴雨与内涝",
        origin=ORIGIN_ENDOGENOUS,
        summary="持续强降雨导致低洼路段积水与短时内涝。",
        honest_note="极端天气条目在天气状态池中，可被签名匹配到。",
        shock_text="今天本市出现持续强降雨，多处低洼路段积水，短时内涝，出行与营业受到影响。",
        severity=0.7,
        forms=("短时积水", "地下车库倒灌", "通勤延误", "商铺停业"),
        signature=_sig(
            "natural",
            "extreme",
            [
                "暴雨",
                "强降雨",
                "大雨",
                "暴雨预警",
                "特大暴雨",
                "内涝",
                "积水",
                "洪涝",
                "洪水",
                "强对流",
                "雷暴大风",
                "台风暴雨",
            ],
            0.4,
        ),
        state_effects={"stress": 0.2, "mobility_intent": -0.15, "energy": -0.1},
        impacts=("通勤时间翻倍", "低洼住户转移", "商铺临时停业", "城市运行成本上升"),
    ),
    EventSpec(
        id="heat_wave",
        name="高温热浪",
        origin=ORIGIN_ENDOGENOUS,
        summary="连续数日极端高温，电力负荷与健康压力上升。",
        honest_note="高温是天气状态池里的常驻条目，仓库没有健康变量，只能通过压力与需求间接观察。",
        shock_text="本市已连续多日最高气温超过 37℃，今天仍无明显缓解，空调与户外作业压力显著。",
        severity=0.6,
        forms=("连续高温", "夜间不降温", "用电高峰", "户外作业限制"),
        signature=_sig(
            "natural",
            "weather",
            ["高温", "热浪", "酷暑", "酷热", "高温预警", "高温天气", "桑拿天", "持续高温"],
            0.4,
        ),
        state_effects={"stress": 0.15, "energy": -0.15, "fatigue_debt": 0.1},
        impacts=("空调电费上升", "户外作业时段调整", "老人与慢病人群压力上升"),
    ),
    EventSpec(
        id="air_quality",
        name="空气质量恶化",
        origin=ORIGIN_ENDOGENOUS,
        summary="污染扩散条件差，PM2.5 浓度上升并触发预警。",
        honest_note="环境生成器有空气质量预警条目，可被签名匹配到；没有健康变量，只能看行为与压力。",
        shock_text="今天本市空气质量恶化，PM2.5 浓度明显上升并发布预警，户外活动受限。",
        severity=0.5,
        forms=("污染预警", "口罩出门", "户外活动取消", "敏感人群减少外出"),
        signature=_sig(
            "natural",
            "extreme",
            ["空气质量", "雾霾", "污染", "PM2.5", "污染预警", "空气质量恶化", "雾霾预警", "扬沙", "沙尘"],
            0.3,
        ),
        state_effects={"stress": 0.1, "mobility_intent": -0.05, "city_identity": -0.05},
        impacts=("户外活动减少", "口罩与防护支出", "呼吸道敏感人群减少外出"),
    ),
    EventSpec(
        id="consumption_weak",
        name="消费走弱",
        origin=ORIGIN_ENDOGENOUS,
        summary="社会消费数据走弱，零售与服务需求回落。",
        honest_note="宏观条目由环境生成器产出，可被签名匹配到；后果通过经济账（营业额、恩格尔系数）观察。",
        shock_text="本月社会消费数据走弱，零售与服务需求回落，部分商户反映客流明显减少。",
        severity=0.5,
        forms=("客流下降", "打折清货", "储蓄意愿上升", "临时缩减开支"),
        signature=_sig(
            "economic",
            "macro",
            [
                "消费走弱",
                "消费数据走弱",
                "数据走弱",
                "需求走弱",
                "消费降级",
                "降级消费",
                "消费疲软",
                "消费低迷",
                "消费萎缩",
                "零售下滑",
                "消费转弱",
                "需求疲软",
            ],
            0.3,
        ),
        state_effects={"econ_security": -0.1, "stress": 0.05},
        impacts=("小微商户营收下降", "家庭开支结构变化", "兼职与临时岗位减少"),
    ),
    EventSpec(
        id="industry_slowdown",
        name="制造业景气回落",
        origin=ORIGIN_ENDOGENOUS,
        summary="制造业景气回落，订单与产量下行。",
        honest_note="宏观条目可被签名匹配到；仓库没有公司/雇主实体，所以只能说到行业景气为止。",
        shock_text="本月制造业景气回落，订单与产量下行，产业链上下游同步承压。",
        severity=0.6,
        forms=("订单减少", "减产", "延迟发薪", "转向灵活就业"),
        signature=_sig(
            "economic",
            "macro",
            [
                "景气回落",
                "景气下行",
                "制造业回落",
                "制造业下行",
                "订单下滑",
                "产量回落",
                "产能过剩",
                "工业增加值回落",
                "外需走弱",
                "外贸下行",
                "产能利用率下降",
            ],
            0.3,
        ),
        state_effects={"econ_security": -0.15, "stress": 0.1},
        impacts=("灵活就业岗位减少", "家庭收入预期下调", "转行与再培训需求上升"),
    ),
    EventSpec(
        id="employment_policy",
        name="就业促进政策出台",
        origin=ORIGIN_ENDOGENOUS,
        summary="地方政府发布就业促进政策细则。",
        honest_note="政策条目由环境配置的政策事件池产出；注意它在快进模式下不触发，只作环境事件出现。",
        shock_text="地方政府今天发布就业促进政策细则，涉及岗位补贴与灵活就业社保。",
        severity=0.4,
        forms=("岗位补贴", "社保减免", "见习岗位", "创业担保贷款"),
        signature=_sig(
            "political",
            "policy",
            ["就业促进", "就业政策", "岗位补贴", "用工政策", "就业扶持", "招聘补贴", "就业帮扶", "就业补贴"],
            0.2,
        ),
        state_effects={"econ_security": 0.05, "policy_sensitivity": 0.05},
        impacts=("灵活就业者参保成本下降", "求职预期改善", "政策知晓率低导致效果有限"),
    ),
    EventSpec(
        id="platform_compliance",
        name="平台用工合规检查启动",
        origin=ORIGIN_ENDOGENOUS,
        summary="平台用工合规检查启动，零工经济规则收紧。",
        honest_note="政策条目可被签名匹配到；后果落在平台依赖度与平台从业者的收入与压力上。",
        shock_text="今天平台用工合规检查启动，零工平台的派单规则与结算方式收紧。",
        severity=0.5,
        forms=("派单减少", "结算周期拉长", "要求实名与备案", "转向线下中介"),
        signature=_sig(
            "political",
            "policy",
            ["合规检查", "平台用工", "用工规范", "平台监管", "平台治理", "监管检查", "平台规范", "整改"],
            0.2,
        ),
        state_effects={"platform_dependence": -0.1, "econ_security": -0.05, "policy_sensitivity": 0.05},
        impacts=("平台从业者收入波动", "转向熟人中介与线下零工", "企业用工合规成本上升"),
    ),
    EventSpec(
        id="inflation_expectation",
        name="居民通胀预期上升",
        origin=ORIGIN_ENDOGENOUS,
        summary="物价上行预期增强，居民提前消费或增加储蓄。",
        honest_note="宏观条目可被签名匹配到；经济账里的恩格尔系数是主要观察口。",
        shock_text="物价上行预期增强，居民普遍预期未来物价继续上涨，部分家庭提前采购或转向储蓄。",
        severity=0.5,
        forms=("提前采购", "增加储蓄", "缩减可选消费", "比价行为增加"),
        signature=_sig(
            "economic",
            "macro",
            [
                "通胀",
                "通胀预期",
                "物价上涨",
                "涨价预期",
                "价格上涨",
                "生活成本",
                "生活成本上升",
                "成本上涨",
            ],
            0.3,
        ),
        state_effects={"stress": 0.1, "econ_security": -0.05},
        impacts=("食品与日用品支出上升", "可选消费被压缩", "家庭对收入波动的敏感度上升"),
    ),
    EventSpec(
        id="earthquake",
        name="地震",
        origin=ORIGIN_EXOGENOUS,
        summary="突发地震，城市设施与居民生活受到冲击。",
        honest_note="外生事件：环境生成器不会自发产出地震，仓库也没有建筑损毁模型，只能做冲击推演。",
        shock_text="今天上午本市发生地震，震感明显，部分区域供电与供水中断，余震持续。",
        severity=0.9,
        forms=("设施中断", "居民紧急避险", "临时安置", "互助救援"),
        impacts=("公共服务中断", "家庭财产损失", "社区互助增强", "通勤与工作长时间中断"),
    ),
    EventSpec(
        id="outbreak",
        name="疫情",
        origin=ORIGIN_EXOGENOUS,
        summary="突发传染病流行，人群接触大幅减少。",
        honest_note="外生事件；仓库没有健康变量，感染与治愈无法被建模，只能推演行为与社会经济后果。",
        shock_text="本市报告一起聚集性疫情，多个区域实施出行管控，公众聚集活动暂停。",
        severity=0.85,
        forms=("出行管控", "居家办公", "聚集取消", "抢购物资"),
        impacts=("服务业客流骤降", "家庭支出结构改变", "公共服务需求激增"),
    ),
    EventSpec(
        id="war",
        name="战争",
        origin=ORIGIN_EXOGENOUS,
        summary="战事波及本地，物价、供应与出行全面承压。",
        honest_note="外生事件；模型的资源与供应链只有粗粒度账本，不做战争推演。",
        shock_text="战事波及本地，物资供应紧张，物价快速上涨，出行与物流大面积受限。",
        severity=0.9,
        forms=("物资短缺", "物价飞涨", "人口外流", "抢购与囤积"),
        impacts=("基础物资价格失控", "家庭安全感下降", "外出意愿下降"),
    ),
    EventSpec(
        id="factory_accident",
        name="工厂事故",
        origin=ORIGIN_EXOGENOUS,
        summary="生产设施发生事故，局部生产与就业受影响。",
        honest_note="外生事件；仓库没有公司实体，无法指定是哪一家企业，只能作为区域性冲击。",
        shock_text="本市一处生产设施发生事故，局部生产中断，周边路段临时管制。",
        severity=0.8,
        forms=("局部停产", "路段管制", "噪音与污染", "周边收入受损"),
        impacts=("周边从业者收入中断", "通勤绕行", "社区安全感下降"),
    ),
    EventSpec(
        id="mass_layoff",
        name="大规模裁员",
        origin=ORIGIN_EXOGENOUS,
        summary="用工需求骤减，失业与收入下降。",
        honest_note="外生触发，但经济账对含“裁员/失业”的事件有确定性的收入扣减，所以后果是可算的。",
        shock_text="今天多家用工方宣布大规模裁员，相关岗位停止招聘，在岗人员收入预计明显下降。",
        severity=0.75,
        forms=("收入骤降", "求职潮", "消费收缩", "家庭支出压缩"),
        impacts=("失业率上升", "家庭收入预期下调", "消费与借贷意愿下降"),
    ),
)


def list_events() -> list[dict[str, Any]]:
    """The bank as JSON-friendly dicts, for the API and the page."""
    return [item.to_dict() for item in EVENT_BANK]


def event_by_id(event_id: str) -> EventSpec | None:
    wanted = str(event_id or "").strip()
    for item in EVENT_BANK:
        if item.id == wanted:
            return item
    return None


def custom_event(payload: dict[str, Any]) -> EventSpec:
    """Build a custom event from the request.

    A custom event with no signature words cannot be watched for in the
    city's own event stream, so it is treated as exogenous by default — the
    module then answers "how would this hit the city", never "will it
    happen".
    """
    if not isinstance(payload, dict):
        raise ValueError("自定义事件必须是对象")
    name = str(payload.get("name") or "").strip()
    if not name:
        raise ValueError("自定义事件需要一个名字")
    description = str(payload.get("description") or "").strip()
    origin = str(payload.get("origin") or ORIGIN_EXOGENOUS).strip().lower()
    if origin not in ORIGINS:
        raise ValueError("事件来源只能是 endogenous 或 exogenous")
    keywords = [str(item).strip() for item in (payload.get("keywords") or []) if str(item).strip()]
    signature: dict[str, Any] = {}
    if origin == ORIGIN_ENDOGENOUS and keywords:
        try:
            min_severity = float(payload.get("min_severity") or 0.3)
        except (TypeError, ValueError):
            min_severity = 0.3
        signature = _sig(
            str(payload.get("type") or "").strip(),
            str(payload.get("topic") or "").strip(),
            keywords,
            max(0.0, min(1.0, min_severity)),
        )
    elif origin == ORIGIN_ENDOGENOUS:
        # Endogenous without signature words: the city cannot be watched.
        origin = ORIGIN_EXOGENOUS
    digest = hashlib.sha1(name.encode("utf-8")).hexdigest()[:8]
    try:
        severity = max(0.0, min(1.0, float(payload.get("severity") or 0.6)))
    except (TypeError, ValueError):
        severity = 0.6
    return EventSpec(
        id=f"custom_{digest}",
        name=name,
        origin=origin,
        summary=description or name,
        honest_note=(
            "自定义内生事件：按签名词在城市自己的事件流里找。"
            if origin == ORIGIN_ENDOGENOUS
            else "自定义外生事件：城市机制里长不出来，只能做冲击推演。"
        ),
        shock_text=description or f"今天，{name} 发生在本市。",
        severity=severity,
        forms=tuple(str(item).strip() for item in (payload.get("forms") or []) if str(item).strip()),
        signature=signature,
        state_effects=dict(payload.get("state_effects") or {}),
        impacts=tuple(str(item).strip() for item in (payload.get("impacts") or []) if str(item).strip()),
    )


def resolve_event(event_id: str, custom: dict[str, Any] | None = None) -> EventSpec:
    """The event to forecast: a bank entry, or a custom one from the request."""
    spec = event_by_id(event_id)
    if spec is not None:
        return spec
    if custom:
        return custom_event(custom)
    raise ValueError(f"事件库里没有「{event_id}」，请改用库内事件或自定义一个")


__all__ = [
    "EVENT_BANK",
    "ORIGINS",
    "ORIGIN_ENDOGENOUS",
    "ORIGIN_EXOGENOUS",
    "EventSpec",
    "custom_event",
    "event_by_id",
    "list_events",
    "resolve_event",
]
