"""推送目标领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class PushTargetService(BaseModuleService):
    MODULE = "push_target"
    ENTITY = "目标平台"
    OPERATION_TERM = "登记目标"
    ACTION_HOLD = None
    LIST_FIELDS = ["平台名称", "接口地址", "数据格式", "鉴权方式", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["平台名称", "接口地址", "数据格式"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"登记目标": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
