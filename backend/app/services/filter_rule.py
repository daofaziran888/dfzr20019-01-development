"""过滤规则领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class FilterRuleService(BaseModuleService):
    MODULE = "filter_rule"
    ENTITY = "过滤规则"
    OPERATION_TERM = "启用规则"
    ACTION_HOLD = None
    LIST_FIELDS = ["规则名称", "适用桥段", "筛选条件", "处理动作", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["规则名称", "适用桥段", "筛选条件"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"启用规则": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
