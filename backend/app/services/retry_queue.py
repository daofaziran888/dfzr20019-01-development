"""重试队列领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class RetryQueueService(BaseModuleService):
    MODULE = "retry_queue"
    ENTITY = "重试条目"
    OPERATION_TERM = "加入重试"
    ACTION_HOLD = None
    LIST_FIELDS = ["原投递编号", "失败原因", "已重试次数", "下次重试", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["原投递编号", "失败原因", "已重试次数"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"加入重试": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
