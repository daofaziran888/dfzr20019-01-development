"""投递任务领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class DeliveryService(BaseModuleService):
    MODULE = "delivery"
    ENTITY = "投递记录"
    OPERATION_TERM = "发起投递"
    ACTION_HOLD = None
    LIST_FIELDS = ["目标平台", "批次编号", "推送状态", "投递时刻", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["目标平台", "批次编号", "推送状态"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"发起投递": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
