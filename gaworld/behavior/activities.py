"""Activity meanings shared by interrupt selection and the resident's needs.

A schedule names a time slot. A more specific action can fulfil a need in
another slot or show that the intended activity hasn't happened yet.
"""

from __future__ import annotations

import re

SLEEP_KEYWORDS = ["睡前", "睡觉", "睡眠", "入睡", "就寝", "午睡", "睡下"]


def is_sleep_activity(activity: str) -> bool:
    text = str(activity or "").strip()
    # The built-in archetypes use bare 睡前 as the overnight anchor.
    if text == "睡前":
        return True
    if re.search(r"哄.{0,5}睡|陪.{1,5}入睡|失眠|睡不着|睡醒|睡眠(?:质量|监测|报告)", text):
        return False
    return any(word in text for word in SLEEP_KEYWORDS if word != "睡前")


def is_rest_activity(text: str) -> bool:
    return is_sleep_activity(text) or any(
        word in text for word in ("休息", "午休", "放松", "小憩", "打盹", "闭眼", "躺一会", "眯一会")
    )


_MEAL = re.compile(
    r"[早午晚]餐|[早午晚]饭|用餐|就餐|聚餐|工作餐|夜宵|加餐|进食|对付[几两]口|吃(?!药|力|惊|亏|苦|瓜|紧|不|的)"
)
_MEAL_PENDING = re.compile(
    r"(?:没|未|不|暂缓|推迟|错过|跳过|放弃|顾不上|来不及|"
    r"以后|等下|回头|改天|晚点|稍后|等会|一会儿再|待会|打算|准备|想|约)"
    r".{0,5}(?:吃|餐|饭|夜宵)|(?:买|做|订|点|等|取|送|备|打包|预订)(?:一份|个|好)?[早午晚]?[餐饭]"
    r"|再吃|买菜|做饭|等外卖|点外卖|找点吃的|找吃的|排队|挑选|没胃口"
)


def meal_taken(activity: str, action: str = "") -> bool:
    """Use actual eating when stated. Merely shopping, cooking or ordering doesn't count."""
    # Keep clauses separate so “做好晚饭，坐下来吃了两口” still counts.
    for text in (action, activity):
        if not text:
            continue
        if text == "找点吃的" and not action:
            # Activity-only callers model the entire snack break.
            return True
        clauses = re.split(r"[，。；,;]|然后|之后|再去", text)
        if any(_MEAL.search(part) and not _MEAL_PENDING.search(part) for part in clauses):
            return True
        if _MEAL_PENDING.search(text) or re.search(r"食堂|餐厅|餐馆|刷手机|没来得及|先忙", text):
            return False
    return False


def is_social_activity(text: str) -> bool:
    """Contact requires interaction. A place or a person's name alone is insufficient."""
    if re.search(r"(?:不|没|拒绝|稍后|晚点|未能).{0,3}(?:回|聊|沟通|联系|聚会|接通)", text):
        return False
    return any(
        word in text
        for word in (
            "聊天",
            "聊几句",
            "打招呼",
            "聚会",
            "拜访",
            "组会",
            "讨论",
            "交流",
            "沟通",
            "协作",
            "通话",
            "会面",
            "打电话",
            "回复消息",
            "回消息",
            "发消息",
            "寒暄",
            "一起吃",
            "聚餐",
            "交谈",
        )
    )


def is_task_activity(text: str) -> bool:
    return (
        "待办" in text
        and not re.search(r"未能|未完成|没有完成|没做完|失败|暂缓|推迟|稍后|晚点", text)
        and any(word in text for word in ("处理", "完成", "解决", "办完", "清理"))
    )


def redundant_interrupt(activity: str, suggestion: str, kind: str) -> bool:
    """A resident already meeting a need doesn't switch to meet it again."""
    if suggestion == activity:
        return True
    if kind == "hunger":
        return meal_taken(activity) or any(
            word in activity for word in ("做饭", "准备午餐", "准备晚餐", "等外卖", "找吃的")
        )
    if kind == "recovery" or is_rest_activity(suggestion):
        return is_rest_activity(activity)
    if kind == "time_pressure":
        return is_task_activity(activity)
    return False
