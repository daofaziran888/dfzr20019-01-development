# 桥梁结构监测数据总线服务

接收各桥址传感器上报的位移、应变与振动数据，按桥梁分段和采集周期归集，将分析批次结果推送至第三方评估平台。

运行 `make setup` 安装依赖，`make run` 启动服务。OpenAPI 规范位于 `/openapi.json`，交互式接口文档位于 `/docs`。运行 `make test` 检查服务契约。

```sh
curl http://127.0.0.1:8000/api/health
curl -X POST http://127.0.0.1:8000/api/dispatch/jobs -H 'Content-Type: application/json' -d '{"reference":"RADIO-017","message":"发送排期"}'
curl -X POST http://127.0.0.1:8000/api/dispatch/claim -H 'Content-Type: application/json' -d '{"worker":"node-01"}'
curl http://127.0.0.1:8000/api/dispatch/jobs
```

用领取响应中的 `id` 与 `token` 向 `POST /api/dispatch/jobs/{id}/ack` 发送完成回执。租约有效期为 60 秒。重复投递相同编号及内容会返回原记录，编号冲突或租约失效返回 HTTP 409。数据保存在 `backend/runtime/`。`POST /api/intake/{模块}` 按各模块的字段契约登记资料。

## 报警分诊与复测派单

`GET /api/triage/pending` 按桥段（`安装桥段`）和异常发生时段（`发生时段`）列出待复测报警，含报警级别、关联设备、建议复测设备与派单依据；`GET /api/triage/readings?传感器编号=S7` 把同一传感器换装前后的读数按各自所在桥段列出。

值守人员从视图选定一条报警后，向 `POST /api/triage/retests` 提交其看到的「异常编号 + 报警级别」生成复测单。同一异常编号断线重发幂等返回原复测单号（`replayed=true`）；级别快照在建账时冻结，后补的正常读数不能把申请改成另一条，级别不一致返回 HTTP 409。

`POST /api/triage/retests/{复测单号}/plan` 启动采集计划：原设备仍在该桥段在用时按原申请派单；换装导致原设备不可用时，若同桥段同量测点存在检定合格的替换设备，回执给出新执行设备与检定记录依据；无合格设备时返回 HTTP 409 退回值守员确认改派，可带 `指定设备` 重新提交。原报警记录全程不改写，始终可由 `GET /api/triage/alarms/{异常编号}` 按原编号查得。
