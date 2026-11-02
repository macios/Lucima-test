"""竞技场周奖励：奖励二选一、北京时间排期及领取前的服务器检查。"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import time

from .game_client import GameError, GameMessage

TASK_ID = "arena_weekly_reward"
BEIJING = timezone(timedelta(hours=8))
QUERY_ROUTE = "PVPHandler.QueryPVPData"
CLAIM_ROUTE = "PVPHandler.ChoosePVPWeekReward"
REWARDS = {"6": "黄票（神秘契约）", "2": "钻石"}
DEFAULTS = {"enabled": False, "rewardItem": "6", "weekday": 1, "hour": 7, "minute": 30}
CLAIMED_FIELDS = ("IsChoosedReward", "IsChooseReward", "IsRewarded", "IsReceived")


def options(value: dict | None = None) -> dict:
    value = value if isinstance(value, dict) else {}
    return {key: value.get(key, default) for key, default in DEFAULTS.items()}


def validate(value: dict) -> dict:
    """Reject malformed choices instead of silently selecting another currency/time."""
    cfg = options(value)
    if type(cfg["enabled"]) is not bool:
        raise ValueError("自动领取开关格式无效")
    if not isinstance(cfg["rewardItem"], str) or cfg["rewardItem"] not in REWARDS:
        raise ValueError("请选择黄票或钻石，奖励只能二选一")
    for key, low, high, label in (("weekday", 1, 7, "星期"), ("hour", 0, 23, "小时"),
                                  ("minute", 0, 59, "分钟")):
        if type(cfg[key]) is not int or not low <= cfg[key] <= high:
            raise ValueError(f"领取{label}设置无效")
    return cfg


def next_slot(cfg: dict, now_ms: int, *, strictly_after: bool = False) -> int:
    current = datetime.fromtimestamp(now_ms / 1000, BEIJING)
    target = current.replace(hour=cfg["hour"], minute=cfg["minute"], second=0, microsecond=0)
    target += timedelta(days=(cfg["weekday"] - 1 - current.weekday()) % 7)
    stamp = int(target.timestamp() * 1000)
    if stamp < now_ms or (strictly_after and stamp == now_ms):
        stamp += 7 * 24 * 3600_000
    return stamp


def configure(previous: dict | None, value: dict, now_ms: int) -> dict:
    previous = previous if isinstance(previous, dict) else {}
    cfg = validate(value)
    changed = any(cfg[key] != options(previous)[key] for key in ("weekday", "hour", "minute"))
    out = {**previous, **cfg}
    if not cfg["enabled"]:
        out.pop("nextRunAtMs", None)
    elif changed or not previous.get("enabled") or not previous.get("nextRunAtMs"):
        out["nextRunAtMs"] = next_slot(cfg, now_ms)
    return out


def status(value: dict | None = None, now_ms: int | None = None) -> dict:
    now_ms = int(time.time() * 1000) if now_ms is None else int(now_ms)
    value = value if isinstance(value, dict) else {}
    try:
        cfg = validate(value)
    except ValueError as error:
        return {**DEFAULTS, "nextMs": None, "ready": False, "blocked": str(error)}
    deadline = value.get("nextRunAtMs") if cfg["enabled"] else None
    if cfg["enabled"] and (type(deadline) is not int or deadline <= 0):
        deadline = next_slot(cfg, now_ms)
    return {**cfg, "nextMs": deadline, "ready": deadline is not None and now_ms >= deadline,
            "lastCompletedAtMs": value.get("lastCompletedAtMs"), "lastResult": value.get("lastResult")}


def _find(value, key: str, depth: int = 0):
    if depth > 8:
        return None
    if isinstance(value, dict):
        if isinstance(value.get(key), dict):
            return value[key]
        children = value.values()
    elif isinstance(value, list):
        children = value
    else:
        return None
    for child in children:
        found = _find(child, key, depth + 1)
        if found is not None:
            return found
    return None


def _merge(client, response: dict):
    for key in ("PVPData", "PVPWeekInfo"):
        found = _find(response, key)
        if found is not None:
            client.account_state[key] = deepcopy(found)


def _claimed(week: dict) -> bool:
    return any(week.get(key) is True for key in CLAIMED_FIELDS)


def _query(client) -> dict:
    response = client.call(QUERY_ROUTE, client._auth_data())
    if not isinstance(response, dict):
        raise GameError("竞技场周奖励查询响应格式异常")
    # Only fresh query data may authorize a claim; a login snapshot can belong
    # to the preceding reward period.
    week = _find(response, "PVPWeekInfo")
    if week is None or not any(type(week.get(key)) is bool for key in CLAIMED_FIELDS):
        raise GameError("竞技场周奖励数据缺少领取状态，请提供查询响应以核对接口")
    _merge(client, response)
    return week


def claim(client, reward_item: str) -> dict:
    if reward_item not in REWARDS:
        raise GameError("请选择黄票或钻石")
    if _claimed(_query(client)):
        return {"ok": True, "alreadyClaimed": True, "detail": "竞技场本期周奖励已领取"}
    try:
        response = client.call(CLAIM_ROUTE, {**client._auth_data(), "ItemStaticID": reward_item})
    except GameMessage as error:
        message = error.msg.casefold()
        # Exact arena-specific hints only: broad '已/Already/Reward' matching
        # could turn a failed request into a completed weekly schedule.
        if any(hint in message for hint in ("isrewarded", "already rewarded", "alreadyreward", "choosedreward")):
            return {"ok": True, "alreadyClaimed": True, "detail": "竞技场本期周奖励已领取"}
        raise
    if not isinstance(response, dict):
        raise GameError("竞技场奖励领取响应格式异常")
    _merge(client, response)
    receipt = _find(response, "PVPWeekInfo")
    if not (receipt is not None and _claimed(receipt)) and not _claimed(_query(client)):
        raise GameError("竞技场奖励领取结果未确认，将重新查询后重试")
    return {"ok": True, "detail": f"竞技场周奖励领取成功：{REWARDS[reward_item]}"}


def run(client, params: dict | None = None) -> dict:
    params = params if isinstance(params, dict) else {}
    now_ms = int(time.time() * 1000)
    current = status(params, now_ms)
    if current.get("blocked"):
        return {"ok": False, "detail": current["blocked"]}
    if not current["enabled"] or not current["ready"]:
        return {"ok": True, "skipped": True, "detail": "竞技场奖励未开启或未到领取时间"}
    result = claim(client, current["rewardItem"])
    finished_ms = int(time.time() * 1000)
    params.update(nextRunAtMs=next_slot(current, finished_ms, strictly_after=True),
                  lastCompletedAtMs=finished_ms, lastResult=result["detail"])
    return result
