"""归集批次领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class AggBatchService(BaseModuleService):
    MODULE = "agg_batch"
    ENTITY = "归集批次"
    OPERATION_TERM = "生成批次"
    ACTION_HOLD = None
    LIST_FIELDS = ["覆盖桥段", "时间窗口", "采读数", "批次状态", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["覆盖桥段", "时间窗口", "采读数"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"生成批次": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
