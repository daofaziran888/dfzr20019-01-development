"""报警分诊与复测派单。

值守人员从待复测视图按桥段/时段选定一条报警，再提交关联该报警的采集计划。
关键不变量：
- 复测请求按值守人员看到的「异常编号 + 报警级别」建账，级别快照随后续读数冻结；
- 同一异常编号断线重发幂等返回原复测单号，同一传感器不会多跑一轮；
- 换装导致原设备不可用时，计划回执给出可执行替换设备及检定依据，否则退回改派；
- 全程不改写异常检测记录，原报警始终按原异常编号查得。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from app.store import store

router = APIRouter(prefix="/api/triage", tags=["报警分诊"])

ORDER_MODULE = "retest_order"
OPEN_ALARM_STATUS = ("草稿", "待确认")
RETEST_STATUS_ORDER = ("已登记", "已派单", "已撤回")


# --------------------------------------------------------------------------- #
# 接口契约
# --------------------------------------------------------------------------- #
class TriageModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class RetestRequest(TriageModel):
    """值守人员从分诊视图选定报警后提交的复测申请。"""

    field_1: str = Field(alias="异常编号", min_length=1)
    field_2: str = Field(alias="报警级别", min_length=1)
    field_3: str | None = Field(alias="请求编号", default=None)


class StartPlanRequest(TriageModel):
    """采集计划启动复测；不指定设备时按复测派单依据自动解析。"""

    field_1: str | None = Field(alias="指定设备", default=None)


# --------------------------------------------------------------------------- #
# 领域查询
# --------------------------------------------------------------------------- #
def _alarm(code: str) -> dict[str, Any] | None:
    return next(
        (row for row in store.rows("anomaly_detect") if row.get("异常编号") == code),
        None,
    )


def _sensor(code: str) -> dict[str, Any] | None:
    return next(
        (row for row in store.rows("sensor") if row.get("传感器编号") == code),
        None,
    )


def _sensor_available(sensor: dict[str, Any]) -> bool:
    # 未登记设备状态的历史数据按在用处理；显式「停用」才判定不可用。
    return sensor.get("设备状态", "在用") != "停用"


def _calibration_evidence(sensor_code: str, segment: str, point: str | None) -> dict[str, Any] | None:
    """替换设备须在同一桥段同一量测点检定合格。"""
    for row in store.rows("calibration"):
        if row.get("传感器编号") != sensor_code:
            continue
        if row.get("检定结论") != "合格":
            continue
        if row.get("检定桥段") not in (None, "", segment):
            continue
        if point and row.get("量测点") not in (None, "", point):
            continue
        return row
    return None


def _resolve_executor(alarm: dict[str, Any]) -> dict[str, Any]:
    """依据报警所在桥段与量测点解析可执行设备，原设备优先，其次检定合格的替换设备。"""
    segment = alarm.get("安装桥段") or ""
    point = alarm.get("量测点")
    original = alarm.get("关联传感器")
    original_sensor = _sensor(original) if original else None

    if (
        original_sensor is not None
        and original_sensor.get("安装桥段") == segment
        and _sensor_available(original_sensor)
    ):
        return {
            "执行设备": original,
            "派单依据": "原设备",
            "替换依据": None,
            "待改派": False,
        }

    reason_parts = [f"原设备 {original} 已不在桥段 {segment or '未登记'} 或处于停用状态"]
    for candidate in store.rows("sensor"):
        code = candidate.get("传感器编号")
        if code == original or candidate.get("安装桥段") != segment or not segment:
            continue
        if not _sensor_available(candidate):
            continue
        evidence = _calibration_evidence(code, segment, point)
        if evidence is None:
            continue
        basis = (
            f"替换设备 {code} 已在桥段 {segment} 量测点 {point or '未指定'} "
            f"检定合格（检定记录 {evidence.get('登记编号')}，"
            f"检定日期 {evidence.get('校准日期')}）"
        )
        return {
            "执行设备": code,
            "派单依据": "替换设备",
            "替换依据": basis,
            "待改派": False,
        }

    reason_parts.append(
        f"桥段 {segment or '未登记'} 无在同量测点 {point or '未指定'} 检定合格的在用替换设备"
    )
    return {
        "执行设备": None,
        "派单依据": "待改派",
        "替换依据": "；".join(reason_parts),
        "待改派": True,
    }


def _reading_track(codes: list[str]) -> list[dict[str, Any]]:
    """同一传感器换装前后的读数各自携带所在桥段，按桥段归集，不混段。"""
    track: list[dict[str, Any]] = []
    for code in codes:
        for reading in store.rows("raw_reading"):
            if reading.get("传感器编号") != code:
                continue
            track.append(
                {
                    "传感器编号": code,
                    "安装桥段": reading.get("安装桥段"),
                    "采集时刻": reading.get("采集时刻"),
                    "数值": reading.get("数值"),
                    "单位": reading.get("单位"),
                    "读数状态": reading.get("读数状态"),
                    "登记编号": reading.get("登记编号"),
                }
            )
    track.sort(key=lambda item: (item["传感器编号"], str(item["采集时刻"])))
    return track


def _order_for_alarm(alarm_code: str) -> dict[str, Any] | None:
    return next(
        (
            row
            for row in store.rows(ORDER_MODULE)
            if row.get("异常编号") == alarm_code
        ),
        None,
    )


def _pending_item(alarm: dict[str, Any]) -> dict[str, Any]:
    original = alarm.get("关联传感器")
    original_sensor = _sensor(original) if original else None
    resolution = _resolve_executor(alarm)
    order = _order_for_alarm(alarm["异常编号"])
    track_codes = [original] if original else []
    if resolution["执行设备"] and resolution["执行设备"] not in track_codes:
        track_codes.append(resolution["执行设备"])
    return {
        "异常编号": alarm.get("异常编号"),
        "报警级别": alarm.get("报警级别"),
        "异常类型": alarm.get("异常类型"),
        "安装桥段": alarm.get("安装桥段"),
        "量测点": alarm.get("量测点"),
        "发生时段": alarm.get("发生时段"),
        "关联传感器": original,
        "原设备当前桥段": original_sensor.get("安装桥段") if original_sensor else None,
        "原设备状态": original_sensor.get("设备状态", "在用") if original_sensor else "未登记",
        "建议复测设备": resolution["执行设备"],
        "派单依据": resolution["派单依据"],
        "替换依据": resolution["替换依据"],
        "待改派": resolution["待改派"],
        "复测单号": order.get("复测单号") if order else None,
        "复测单状态": order.get("状态") if order else None,
        "读数轨迹": _reading_track(track_codes),
    }


def _next_order_identity(rows: list[dict[str, Any]]) -> tuple[int, str]:
    next_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
    return next_id, f"RT-{next_id:04d}"


# --------------------------------------------------------------------------- #
# 路由：分诊视图
# --------------------------------------------------------------------------- #
@router.get("/pending")
def pending_alarms(
    segment: str | None = Query(default=None, alias="安装桥段"),
    period: str | None = Query(default=None, alias="发生时段"),
    open_only: bool = Query(default=True, alias="仅待复测"),
) -> dict[str, Any]:
    """按桥段和异常发生时段展示可复测报警，列出设备、报警级别与既有复测单。"""
    # 直接调用（不经 FastAPI 注入）时 Query 默认值原样传入，按 None 处理。
    if not isinstance(segment, str):
        segment = None
    if not isinstance(period, str):
        period = None
    if not isinstance(open_only, bool):
        open_only = True
    items = []
    for alarm in store.rows("anomaly_detect"):
        # 分诊视图只面向带异常编号的真实报警；通用示例行不进入待复测队列。
        if not alarm.get("异常编号"):
            continue
        if open_only and alarm.get("status") not in OPEN_ALARM_STATUS:
            continue
        if segment and segment.casefold() not in str(alarm.get("安装桥段", "")).casefold():
            continue
        if period and period.casefold() not in str(alarm.get("发生时段", "")).casefold():
            continue
        items.append(_pending_item(alarm))
    items.sort(key=lambda item: (str(item.get("安装桥段")), str(item.get("发生时段"))))
    return {"items": items, "total": len(items)}


@router.get("/alarms/{alarm_code}")
def get_alarm(alarm_code: str) -> dict[str, Any]:
    """原报警始终按原异常编号查得，复测派单不改变其编号与级别。"""
    alarm = _alarm(alarm_code)
    if alarm is None:
        raise HTTPException(status_code=404, detail=f"异常编号 {alarm_code} 不存在或已归档")
    order = _order_for_alarm(alarm_code)
    return {
        "报警": alarm,
        "复测单号": order.get("复测单号") if order else None,
        "复测单状态": order.get("状态") if order else None,
    }


@router.get("/readings")
def readings_by_segment(
    sensor_code: str | None = Query(default=None, alias="传感器编号"),
) -> dict[str, Any]:
    """同一传感器换装前后的读数按各自所在桥段列出。"""
    if not isinstance(sensor_code, str):
        sensor_code = None
    grouped: dict[str, list[dict[str, Any]]] = {}
    for reading in store.rows("raw_reading"):
        code = reading.get("传感器编号")
        if sensor_code and code != sensor_code:
            continue
        segment = reading.get("安装桥段") or "未登记桥段"
        grouped.setdefault(segment, []).append(
            {
                "传感器编号": code,
                "采集时刻": reading.get("采集时刻"),
                "数值": reading.get("数值"),
                "单位": reading.get("单位"),
                "读数状态": reading.get("读数状态"),
                "登记编号": reading.get("登记编号"),
            }
        )
    segments = [
        {"安装桥段": segment, "读数": sorted(rows, key=lambda r: str(r["采集时刻"]))}
        for segment, rows in sorted(grouped.items())
    ]
    return {"传感器编号": sensor_code, "桥段读数": segments}


# --------------------------------------------------------------------------- #
# 路由：复测申请（幂等建账）
# --------------------------------------------------------------------------- #
@router.post("/retests")
def submit_retest(payload: RetestRequest) -> dict[str, Any]:
    values = payload.model_dump(by_alias=True, exclude_none=True)
    alarm_code = values["异常编号"]
    alarm_level = values["报警级别"]
    request_no = values.get("请求编号")

    with store.edit(ORDER_MODULE):
        rows = store.rows(ORDER_MODULE)

        existing = _order_for_alarm(alarm_code)
        if existing is not None:
            # 级别以值守人员选中报警那一刻的快照为准，后补读数不能改写这笔申请。
            if existing.get("报警级别") != alarm_level:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "message": "报警级别与原复测申请不一致，原申请仍按首次登记的级别保留",
                        "异常编号": alarm_code,
                        "原报警级别": existing.get("报警级别"),
                        "提交级别": alarm_level,
                        "复测单号": existing.get("复测单号"),
                    },
                )
            return {"replayed": True, "order": existing}

        if request_no and any(row.get("请求编号") == request_no for row in rows):
            raise HTTPException(
                status_code=409,
                detail={"message": "请求编号已用于另一笔复测申请", "请求编号": request_no},
            )

        alarm = _alarm(alarm_code)
        if alarm is None:
            raise HTTPException(status_code=404, detail=f"异常编号 {alarm_code} 不存在或已归档")
        if alarm.get("status") not in OPEN_ALARM_STATUS:
            raise HTTPException(
                status_code=409,
                detail={"message": "该报警已结束分诊，不能再提交复测", "异常编号": alarm_code},
            )
        if alarm.get("报警级别") != alarm_level:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "报警级别与值守视图不一致，请刷新分诊视图后重新选择",
                    "异常编号": alarm_code,
                    "视图级别": alarm.get("报警级别"),
                    "提交级别": alarm_level,
                },
            )

        resolution = _resolve_executor(alarm)
        order_id, order_no = _next_order_identity(rows)
        order = {
            "id": order_id,
            "复测单号": order_no,
            "异常编号": alarm_code,
            "报警级别": alarm_level,
            "安装桥段": alarm.get("安装桥段"),
            "量测点": alarm.get("量测点"),
            "关联传感器": alarm.get("关联传感器"),
            "请求编号": request_no,
            "状态": RETEST_STATUS_ORDER[0],
            "建议设备": resolution["执行设备"],
            "派单依据": resolution["派单依据"],
            "替换依据": resolution["替换依据"],
            "采集计划编号": None,
            "执行设备": None,
            "派单依据说明": None,
            "派单时刻": None,
            "登记时刻": datetime.now().isoformat(timespec="seconds"),
        }
        rows.append(order)
        return {"replayed": False, "order": order}


@router.get("/retests")
def list_retests() -> dict[str, Any]:
    rows = sorted(store.rows(ORDER_MODULE), key=lambda row: int(row.get("id", 0)))
    return {"items": rows, "total": len(rows)}


@router.get("/retests/{order_no}")
def get_retest(order_no: str) -> dict[str, Any]:
    order = next(
        (row for row in store.rows(ORDER_MODULE) if row.get("复测单号") == order_no),
        None,
    )
    if order is None:
        raise HTTPException(status_code=404, detail=f"复测单号 {order_no} 不存在")
    return order


# --------------------------------------------------------------------------- #
# 路由：采集计划启动复测（复测派单依据）
# --------------------------------------------------------------------------- #
@router.post("/retests/{order_no}/plan")
def start_plan(order_no: str, payload: StartPlanRequest | None = None) -> dict[str, Any]:
    specified = None
    if payload is not None:
        specified = payload.model_dump(by_alias=True, exclude_none=True).get("指定设备")

    with store.edit(ORDER_MODULE):
        order = next(
            (row for row in store.rows(ORDER_MODULE) if row.get("复测单号") == order_no),
            None,
        )
        if order is None:
            raise HTTPException(status_code=404, detail=f"复测单号 {order_no} 不存在")

        # 重复启动直接返回原回执，同一传感器不会多跑一轮。
        if order.get("状态") == "已派单":
            return {"replayed": True, "order": order}

        alarm = _alarm(order["异常编号"])
        if alarm is None:
            raise HTTPException(
                status_code=409,
                detail={"message": "原报警记录缺失，无法派单", "异常编号": order["异常编号"]},
            )

        if specified:
            sensor = _sensor(specified)
            if sensor is None:
                raise HTTPException(
                    status_code=404, detail=f"设备 {specified} 未注册，无法改派"
                )
            if sensor.get("安装桥段") != order.get("安装桥段") or not _sensor_available(sensor):
                raise HTTPException(
                    status_code=409,
                    detail={
                        "message": "指定设备不在该桥段或已停用，请确认改派",
                        "复测单号": order_no,
                        "异常编号": order["异常编号"],
                        "安装桥段": order.get("安装桥段"),
                        "指定设备": specified,
                    },
                )
            evidence = _calibration_evidence(
                specified, order["安装桥段"], order.get("量测点")
            )
            executor = specified
            basis = "值守员改派"
            basis_text = (
                f"值守员指定改派设备 {specified}"
                + (
                    f"，检定记录 {evidence.get('登记编号')} 合格"
                    if evidence is not None
                    else "（未查到同量测点检定记录，请值守员确认）"
                )
            )
        else:
            resolution = _resolve_executor(alarm)
            if resolution["待改派"]:
                # 不改写复测单，退回值守员确认改派；原报警仍按原编号查得。
                raise HTTPException(
                    status_code=409,
                    detail={
                        "message": "原设备不可用且无合格替换设备，退给值守员确认改派",
                        "复测单号": order_no,
                        "异常编号": order["异常编号"],
                        "报警级别": order.get("报警级别"),
                        "安装桥段": order.get("安装桥段"),
                        "量测点": order.get("量测点"),
                        "原设备": order.get("关联传感器"),
                        "原因": resolution["替换依据"],
                        "可执行设备": None,
                    },
                )
            executor = resolution["执行设备"]
            basis = resolution["派单依据"]
            basis_text = resolution["替换依据"] or (
                f"原设备 {executor} 仍在桥段 {order.get('安装桥段')} 在用，按原申请派单"
            )

        plan_no = f"PLAN-{order_no}"
        order.update(
            {
                "状态": "已派单",
                "执行设备": executor,
                "派单依据": basis,
                "派单依据说明": basis_text,
                "采集计划编号": plan_no,
                "派单时刻": datetime.now().isoformat(timespec="seconds"),
            }
        )
        return {
            "replayed": False,
            "采集计划编号": plan_no,
            "执行设备": executor,
            "派单依据": basis,
            "派单依据说明": basis_text,
            "order": order,
        }
