"""周期采集领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class PeriodicService(BaseModuleService):
    MODULE = "periodic"
    ENTITY = "采集计划"
    OPERATION_TERM = "启动计划"
    ACTION_HOLD = None
    LIST_FIELDS = ["计划名称", "传感器列表", "采集间隔", "起止时段", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["计划名称", "传感器列表", "采集间隔"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"启动计划": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
