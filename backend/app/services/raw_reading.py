"""原始读数领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class RawReadingService(BaseModuleService):
    MODULE = "raw_reading"
    ENTITY = "采集读数"
    OPERATION_TERM = "持久化读数"
    ACTION_HOLD = None
    LIST_FIELDS = ["传感器编号", "采集时刻", "数值", "单位", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["传感器编号", "采集时刻", "数值"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"持久化读数": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
