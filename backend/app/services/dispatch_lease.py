"""处理租约领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class DispatchLeaseService(BaseModuleService):
    MODULE = "dispatch_lease"
    ENTITY = "租约"
    OPERATION_TERM = "确认完成"
    ACTION_HOLD = None
    LIST_FIELDS = ["批次编号", "领取方", "租约到期", "完成标识", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["批次编号", "领取方", "租约到期"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"确认完成": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
