"""阈值配置领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class ThresholdCfgService(BaseModuleService):
    MODULE = "threshold_cfg"
    ENTITY = "阈值方案"
    OPERATION_TERM = "启用方案"
    ACTION_HOLD = None
    LIST_FIELDS = ["方案名称", "适用桥段", "位移上限", "频率上限", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["方案名称", "适用桥段", "位移上限"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"启用方案": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
