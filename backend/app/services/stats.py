"""运行统计领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class StatsService(BaseModuleService):
    MODULE = "stats"
    ENTITY = "统计快照"
    OPERATION_TERM = "生成快照"
    ACTION_HOLD = None
    LIST_FIELDS = ["统计时段", "接收读数", "异常批数", "投递成功率", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["统计时段", "接收读数", "异常批数"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"生成快照": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
