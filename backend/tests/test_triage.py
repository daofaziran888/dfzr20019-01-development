"""报警分诊与复测派单契约测试。

覆盖：待复测视图、换装读数按桥段归集、复测申请幂等、报警级别快照冻结、
替换设备检定依据、无替换设备退回改派、原报警编号始终可查。
直接调用路由函数，与投递测试保持同一风格（环境内无 httpx，不起 TestClient）。
"""

import copy
import os
from pathlib import Path
import tempfile
import unittest

# 必须在导入 app 之前指向隔离数据库，store 是模块级单例。
_TEMP = tempfile.mkdtemp(prefix="triage-tests-")
os.environ["WORKBENCH_DB"] = str(Path(_TEMP) / "workbench.sqlite3")
os.environ["DISPATCH_DB"] = str(Path(_TEMP) / "dispatch.sqlite3")

from fastapi import HTTPException  # noqa: E402
from pydantic import ValidationError  # noqa: E402

from app.seed import SEED_ROWS  # noqa: E402
from app.store import store  # noqa: E402
from app.triage_feature import (  # noqa: E402
    RetestRequest,
    StartPlanRequest,
    get_alarm,
    get_retest,
    list_retests,
    pending_alarms,
    readings_by_segment,
    start_plan,
    submit_retest,
)


class IsolatedRetestStore(unittest.TestCase):
    """每个用例从种子数据重建全部模块，避免传感器/检定写入跨用例污染。"""

    def setUp(self):
        for module, rows in SEED_ROWS.items():
            with store.edit(module):
                store.rows(module).clear()
                store.rows(module).extend(copy.deepcopy(rows))


class TriageViewTests(IsolatedRetestStore):
    def test_pending_view_groups_by_segment_and_period(self):
        view = pending_alarms()
        self.assertEqual(view["total"], 3)
        codes = [item["异常编号"] for item in view["items"]]
        self.assertEqual(codes, ["A31", "A32", "A33"])  # 按桥段排序：B1、B2、B3
        a31 = next(item for item in view["items"] if item["异常编号"] == "A31")
        self.assertEqual(a31["安装桥段"], "B1")
        self.assertEqual(a31["报警级别"], "一级")
        self.assertEqual(a31["关联传感器"], "S7")
        self.assertEqual(a31["原设备当前桥段"], "B2")  # S7 已换装到 B2
        self.assertEqual(a31["建议复测设备"], "S8")
        self.assertEqual(a31["派单依据"], "替换设备")

        only_b1 = pending_alarms(segment="B1")
        self.assertEqual([i["异常编号"] for i in only_b1["items"]], ["A31"])
        dec1 = pending_alarms(period="2026-12-01")
        self.assertEqual({i["异常编号"] for i in dec1["items"]}, {"A32", "A33"})

    def test_sensor_readings_listed_under_each_segment(self):
        # 同一传感器 S7 换装前后的读数按各自所在桥段列出，不混段。
        grouped = readings_by_segment(sensor_code="S7")
        by_segment = {seg["安装桥段"]: seg["读数"] for seg in grouped["桥段读数"]}
        self.assertEqual(set(by_segment), {"B1", "B2"})
        self.assertEqual([r["登记编号"] for r in by_segment["B1"]], ["RAW-2051"])
        self.assertEqual([r["登记编号"] for r in by_segment["B2"]], ["RAW-2052"])

        view = pending_alarms(segment="B1")
        track = {(t["传感器编号"], t["安装桥段"]) for t in view["items"][0]["读数轨迹"]}
        self.assertEqual(track, {("S7", "B1"), ("S7", "B2"), ("S8", "B1")})

    def test_request_rejects_unknown_fields(self):
        with self.assertRaises(ValidationError):
            RetestRequest(**{"异常编号": "A31", "报警级别": "一级", "伪造字段": "x"})
        with self.assertRaises(ValidationError):
            RetestRequest(**{"异常编号": "A31"})


class RetestOrderTests(IsolatedRetestStore):
    def test_submit_is_idempotent_per_alarm_and_returns_same_order_no(self):
        first = submit_retest(RetestRequest(**{"异常编号": "A31", "报警级别": "一级"}))
        self.assertFalse(first["replayed"])
        order_no = first["order"]["复测单号"]
        self.assertEqual(first["order"]["状态"], "已登记")
        # 申请接收的是值守人员看到的异常编号与报警级别快照。
        self.assertEqual(first["order"]["异常编号"], "A31")
        self.assertEqual(first["order"]["报警级别"], "一级")

        # 模拟断线后再发：必须返回原复测单号，同一传感器不会多跑一轮。
        replay = submit_retest(RetestRequest(**{"异常编号": "A31", "报警级别": "一级"}))
        self.assertTrue(replay["replayed"])
        self.assertEqual(replay["order"]["复测单号"], order_no)
        self.assertEqual(len(list_retests()["items"]), 1)

        # 带请求编号的重发同样幂等。
        replay_with_no = submit_retest(
            RetestRequest(**{"异常编号": "A31", "报警级别": "一级", "请求编号": "REQ-A31"})
        )
        self.assertTrue(replay_with_no["replayed"])
        self.assertEqual(replay_with_no["order"]["复测单号"], order_no)

    def test_later_normal_reading_cannot_rewrite_order_to_another_alarm(self):
        order = submit_retest(RetestRequest(**{"异常编号": "A31", "报警级别": "一级"}))
        order_no = order["order"]["复测单号"]
        # 后补到的正常读数若伴随不同级别，不能把这笔申请改成另一条。
        with self.assertRaises(HTTPException) as error:
            submit_retest(RetestRequest(**{"异常编号": "A31", "报警级别": "二级"}))
        self.assertEqual(error.exception.status_code, 409)
        self.assertEqual(error.exception.detail["复测单号"], order_no)
        self.assertEqual(error.exception.detail["原报警级别"], "一级")
        # 原单仍是一条，级别快照未被覆盖。
        self.assertEqual(get_retest(order_no)["报警级别"], "一级")
        self.assertEqual(len(list_retests()["items"]), 1)

    def test_request_number_collision_is_rejected(self):
        submit_retest(
            RetestRequest(**{"异常编号": "A32", "报警级别": "二级", "请求编号": "DUP-NO"})
        )
        with self.assertRaises(HTTPException) as error:
            submit_retest(
                RetestRequest(**{"异常编号": "A33", "报警级别": "三级", "请求编号": "DUP-NO"})
            )
        self.assertEqual(error.exception.status_code, 409)

    def test_unknown_alarm_returns_404(self):
        with self.assertRaises(HTTPException) as error:
            submit_retest(RetestRequest(**{"异常编号": "GHOST", "报警级别": "一级"}))
        self.assertEqual(error.exception.status_code, 404)


class RetestPlanTests(IsolatedRetestStore):
    def test_plan_uses_calibrated_replacement_when_original_moved(self):
        # A31 在 B1 待复测，原设备 S7 已换到 B2；S8 在 B1 同一量测点检定合格。
        order = submit_retest(RetestRequest(**{"异常编号": "A31", "报警级别": "一级"}))
        order_no = order["order"]["复测单号"]
        plan = start_plan(order_no, None)
        self.assertFalse(plan["replayed"])
        self.assertEqual(plan["执行设备"], "S8")
        self.assertEqual(plan["派单依据"], "替换设备")
        self.assertIn("CALI-1008", plan["派单依据说明"])
        self.assertIn("MP-09", plan["派单依据说明"])
        self.assertEqual(plan["采集计划编号"], f"PLAN-{order_no}")

        # 计划重复启动返回同一回执，同一传感器不多跑一轮。
        again = start_plan(order_no, None)
        self.assertTrue(again["replayed"])
        self.assertEqual(again["order"]["采集计划编号"], plan["采集计划编号"])
        self.assertEqual(again["order"]["执行设备"], "S8")

    def test_plan_keeps_original_device_when_still_in_place(self):
        # A32 在 B2，S7 换装后正在 B2 在用，按原申请派单。
        order = submit_retest(RetestRequest(**{"异常编号": "A32", "报警级别": "二级"}))
        plan = start_plan(order["order"]["复测单号"], None)
        self.assertEqual(plan["执行设备"], "S7")
        self.assertEqual(plan["派单依据"], "原设备")

    def test_plan_returns_to_operator_when_no_executor_available(self):
        # A33 原设备 S9 停用，B3 无合格替换设备：退回值守员确认改派。
        order = submit_retest(RetestRequest(**{"异常编号": "A33", "报警级别": "三级"}))
        order_no = order["order"]["复测单号"]
        with self.assertRaises(HTTPException) as error:
            start_plan(order_no, None)
        self.assertEqual(error.exception.status_code, 409)
        self.assertIsNone(error.exception.detail["可执行设备"])
        self.assertEqual(error.exception.detail["异常编号"], "A33")
        # 退回不改写复测单。
        self.assertEqual(get_retest(order_no)["状态"], "已登记")

        # 跨桥段设备、停用设备、未注册设备的改派一律拒绝。
        for body, status in (
            ({"指定设备": "S8"}, 409),
            ({"指定设备": "S9"}, 409),
            ({"指定设备": "GHOST"}, 404),
        ):
            with self.subTest(body=body):
                with self.assertRaises(HTTPException) as error:
                    start_plan(order_no, StartPlanRequest(**body))
                self.assertEqual(error.exception.status_code, status)

    def test_operator_can_reassign_to_qualified_device(self):
        order = submit_retest(RetestRequest(**{"异常编号": "A33", "报警级别": "三级"}))
        order_no = order["order"]["复测单号"]
        with store.edit("sensor"):
            store.rows("sensor").append(
                {
                    "id": 24, "status": "已确认", "pending": False, "abnormal": False,
                    "传感器编号": "S10", "安装桥段": "B3", "测量类型": "位移",
                    "采样频率": "10Hz", "设备状态": "在用", "登记编号": "SENS-S10",
                    "负责人": "设备管理员", "生效版本": "v1", "备注说明": "B3 替换设备",
                }
            )
        with store.edit("calibration"):
            store.rows("calibration").append(
                {
                    "id": 34, "status": "已确认", "pending": False, "abnormal": False,
                    "传感器编号": "S10", "校准方法": "同量测点检定", "校准系数": "1.00",
                    "校准日期": "2026-12-04", "量测点": "MP-21", "检定桥段": "B3",
                    "检定结论": "合格", "登记编号": "CALI-1010", "负责人": "计量员",
                    "生效版本": "v1", "备注说明": "检定合格",
                }
            )
        plan = start_plan(order_no, StartPlanRequest(**{"指定设备": "S10"}))
        self.assertEqual(plan["执行设备"], "S10")
        self.assertEqual(plan["派单依据"], "值守员改派")
        self.assertIn("CALI-1010", plan["派单依据说明"])


class AlarmIntegrityTests(IsolatedRetestStore):
    def test_original_alarm_remains_lookup_by_original_code(self):
        order = submit_retest(RetestRequest(**{"异常编号": "A31", "报警级别": "一级"}))
        start_plan(order["order"]["复测单号"], None)
        # 两种情况下原报警都仍按原编号查得，级别与编号未被派单流程改写。
        alarm = get_alarm("A31")
        self.assertEqual(alarm["报警"]["异常编号"], "A31")
        self.assertEqual(alarm["报警"]["报警级别"], "一级")
        self.assertEqual(alarm["复测单号"], order["order"]["复测单号"])

        rerouted = submit_retest(RetestRequest(**{"异常编号": "A33", "报警级别": "三级"}))
        with self.assertRaises(HTTPException):
            start_plan(rerouted["order"]["复测单号"], None)
        alarm33 = get_alarm("A33")
        self.assertEqual(alarm33["报警"]["异常编号"], "A33")
        self.assertEqual(alarm33["复测单号"], rerouted["order"]["复测单号"])

    def test_unknown_order_and_alarm_404(self):
        with self.assertRaises(HTTPException) as error:
            get_retest("RT-9999")
        self.assertEqual(error.exception.status_code, 404)
        with self.assertRaises(HTTPException) as error:
            get_alarm("NO-SUCH-ALARM")
        self.assertEqual(error.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
