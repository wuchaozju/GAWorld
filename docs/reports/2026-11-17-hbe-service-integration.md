# HBE P1 服务入口与恢复集成


状态：已实现并完成本轮测试；**完整 P1 仍未验收**。本批次继续已批准的 v1.1 提案，使用当前 checkout，不部署、不重启已有服务、不调用模型，也不修改城市人口。

## 实现范围

1. `gaworld/human_behavior/service.py` 与内部 `worker.py` 提供当前世界内的合成实验。启动、停止、恢复经 `gaworld/apps/hbe_api.py` 委托路由；API 已登记 OpenAPI。
2. 使用 `gaworld/apps/runs.py` 同一世界名额、FIFO 队列、全局并发上限及每用户上限。队列保留请求上下文，观察子进程通过 `ownership.spawn()` 启动。无模型运行不消耗每日模型调用额度。
3. 用户只能提供配置、是否施加道路关闭干预或已有 attempt ID；不能提供目录、所有者或世界 ID。路径经 `world_paths.run_root()` 解析；记录经 `ownership.stamp()` 和 `visible()` 控制，写入同时要求世界所有者或管理员。
4. 下载只开放列明的报告与结果文件；拒绝路径穿越、结果目录/文件符号链接。公开世界不使私人运行产物公开，静态文件路径也不开放这些目录。
5. SIGTERM/SIGINT 请求在事件提交边界退出。进程保持真实 Popen 状态，在退出前报告运行中；正常服务关闭复用既有 stop-all。父进程消失时 worker 在下一事件边界停止；同世界的新启动会检查残留 HBE 进程身份。
6. 恢复保留逻辑 run_id、原始所有者和 world_id，新建 attempt 目录，验证冻结代码/配置/输入及事务回放；dashboard 运行不能由无身份的离线 resume 转成 local_cli。成功后原子更新逻辑运行的 `current_attempt_id`，旧尝试仍可查询、下载。
7. 每次名额预留绑定 managed_worker_id。普通仿真清除该身份，避免停止旧 HBE 尝试时误杀后来运行；排队到启动的过渡明确返回 starting，停止请求返回 409、可重试。
8. 存储和事件格式升级为 v2：完整事件（包括类型、时间、payload、幂等键）纳入哈希链；回放还检查数据库提交索引、幂等键和请求哈希与事件的一致性。哈希链提供完整性检测，不是对能重写全部文件者的认证签名。
9. `compare` 先检查引擎、事件 Schema、机制、代码、配置及冻结输入。exact 要求输入相同并比较状态与完整事件；metrics 允许干预输入不同，但仅比较指标相等性，不进行效应推断。replay 输出保留比较所需的冻结材料与完整事件。

## 接口

| 方法与路径 | 用途 |
|---|---|
| `GET /api/hbe/runs` | 当前世界内本人可见的尝试列表 |
| `GET /api/hbe/run?id=…` | 尝试状态、逻辑 run_id 和 current_attempt_id |
| `GET /api/hbe/download?id=…&artifact=…` | manifest、metrics、validation、performance、report、episodes、decisions |
| `POST /api/hbe/start` | `{ "config": { "simulation": { "agents": 10, "days": 2 } }, "disruption": true }` |
| `POST /api/hbe/stop` | `{ "id": "尝试 ID" }`；排队可取消，运行中请求停止 |
| `POST /api/hbe/resume` | `{ "id": "尝试 ID" }`；创建新尝试，返回 202 |

仅 provider none、合成人口。服务入口限 1000 人、365 天、30000 人日三项同时满足，避免一个合法 JSON 请求无限占用资源。异步恢复的版本或存储错误通过运行状态的 failure_code 报告。旧 `/api/run/start` 仍是原引擎；显式把 HBE 开关塞给旧入口仍会拒绝。

## 验证证据

- HBE、kernel、锁、行预算和 OpenAPI：`output/hbe-implementation/p1-service-tests.log`，93 passed、1 skipped、953 subtests passed，15.38 秒。跳过项为环境未安装可选 openapi-spec-validator；路由注册和实际路由探测仍执行。
- 共享队列、定时运行、世界及并行实验相关回归：`output/hbe-implementation/service-integration-tests.log`，84 passed、8 subtests passed，18.95 秒。
- 真实子进程：运行、已提交边界停止、恢复、身份保留、新旧尝试查询；真实 CLI：回放一致、崩溃恢复和比较门控。
- 真实 HTTP：未登录 401；非所有者写入 403；公开世界内他人产物 404；同一用户切换世界后原 ID 404；本人授权下载 200；直接静态路径 GET/HEAD 404。
- 独立代码审查发现的两项生命周期缺陷均已修复并补回归。审查者复跑 ownership/storage/CLI 29 passed、HTTP 1 passed。
- 新模块 mypy（follow-imports=skip）：15 个源文件通过；lint ratchet 无新增问题。当前 ruff 0.16.7 与基线 0.17.0 不同，工具未强制比较总量。
- core 回归：522 passed、1 skipped、1022 subtests passed，79.24 秒；日志 `output/hbe-implementation/core-p1-service.log`。旧绘图字体警告仍存在。

## 仍然待做

自动检查点计划与全部故障窗口、完整 Schema/事件阶段仲裁、冻结的分组质量 gate 和规模配对验收仍未齐。P2–P4 的需求动力学、模型、互动、学习、真实数据校准未实现；P5 的控制台视图也未加入。本轮没有浏览器界面验收。

之前的 100×30 / 8 分 7 秒结果来自旧代码指纹和 v1 存储；保留为历史证据。本轮未重新进行该规模实验，不能用其数字宣称当前 v2 版本性能已通过。旧 v1 数据库显式拒绝直接恢复，尚无自动迁移工具；不要用新版本覆盖或重写旧产物。

所有实验仍是合成机制证据，经验有效性保持 empirical_pending。


## 2026-11-18 后续进度

自动检查点、备份哈希与恢复前缀校验已在后续批次落地，见 `2026-11-18-hbe-checkpoints.md`。服务端同时增加备份间隔至少 1000 个事件的限制；服务导入路径已解除对离线 runtime/resource 的提前依赖。上方自动检查点“仍待做”对应本报告原批次，完整 P1 仍待验收。
