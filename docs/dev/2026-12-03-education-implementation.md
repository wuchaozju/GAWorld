# 城市教育系统实施计划
> **类型**：实施计划 ｜ **状态**：🗄 归档 ｜ **更新**：2026-12-03 ｜ [文档索引](../README.md)

**交付目标**是一届居民可以从学校分流到大学，完成课程、实践或研究训练，并在毕业时留下可核对的学籍、证书和去向记录。[已确认的设计](../design/EDUCATION_SYSTEM.md)

**实施顺序**从只读识别既有学生开始，再启用学籍、教学、资源竞争与结算。每一步单独提交，并用临时世界运行验收，避免写入开发者正在使用的人口和运行目录。下列文件中，`gaworld/education/` 及以 `test_education_` 开头的测试为拟新增内容。采用 Python 3.11+、标准库 SQLite、pytest 及现有原生 JavaScript 控制台。

## 2026-12-03 交付记录

操作步骤和可复现的三天实验见[学校与大学教程](../guides/SCHOOL_SYSTEM.md)。以下六节保留实施前的任务拆分；实际交付把共享同一事务的学籍变更和校历结算放在同一个入口，回归用例也集中在[教育系统测试](../../tests/test_education_system.py)。

| 验收内容 | 实际实现与验证 |
| --- | --- |
| 开关、数据与恢复 | 教育数据库位于世界的 records 目录，随运行隔离和重置。逐日、粗步、重复结算、数据库重开、检查点快照恢复与旧学生未知字段均有回归。 |
| 招生与教学 | 普高和中职分流、继续升学、竞争入学、主动放弃后按顺位递补、并发转入最后一个学位、休复学、选修和辅导容量均有用例。 |
| 高校培养 | 护理理论课与医院带教分开结算，逐项审核毕业要求；硕博评审需要导师和已确认的阶段成果。 |
| 资金 | 学费、助学金、欠费与覆盖的家庭估算分别列账。测试覆盖付款后回执丢失，以及恢复组织经济检查点后的重复投递。 |
| 控制台与研究 | 中英文学生页和学校页从当前世界读取；平行世界输出按届人数与可比时的毕业人数差。配对 CLI 实验中相同两人面对一处或两处实习岗位，分别有一人或两人毕业。 |

## 1. 插件、运行路径与旧人口

- [ ] 在 `tests/test_education_plugin.py` 固定三个输入：一个明确为本科生的居民、一个仅写「大学生」的居民和一个只有年龄的居民。断言第二人的院校、年级、学分均未知，第三人的在读阶段未知。对相同编号的居民启动两个临时世界，断言学籍隔离。
- [ ] 新增 `gaworld/education/__init__.py`、`gaworld/education/plugin.py`、`gaworld/education/store.py`、`gaworld/settings/education.py`。在 `gaworld/settings/defaults.py` 装配默认关闭的配置，在 `gaworld/plugins/__init__.py` 注册。旧人口从 `gaworld/population/education.py` 的 `education_attributes()` 读取，情景生成字段分别保留规则、种子和来源。
- [ ] 存储按本次运行的输出根目录定位，控制台通过 `gaworld/worlds/paths.py` 解析同一路径。数据库约束覆盖「同一居民最多一个有效或休学中的主修学籍」和「事件编号唯一」。核对新运行、恢复、默认单人世界和具名世界四条入口。关闭插件时连教育数据库也不创建。
- [ ] 运行 `python -m pytest -q tests/test_education_plugin.py tests/test_population_education.py tests/test_architecture.py`。预期全部通过，旧人口筛选结果保持一致。

## 2. 校历、学校与基础教育

- [ ] 在 `tests/test_education_calendar.py` 给出固定开学、期末、毕业、报到日期。将同一区间拆成逐日、按月和一个跨学年的长步，断言三个事件序列一致。边界日期恰好落在相邻两步之间时只产生一次。
- [ ] 新增 `gaworld/education/calendar.py` 和 `gaworld/education/schools.py`。校历从 `gaworld/core/sim_calendar.py` 取模拟日期，插件订阅 `gaworld/sim/period.py` 已有边界。同一天先核算课程和实践，再审核毕业，最后报到排课。把游标和本批次教育事件放进同一事务。
- [ ] 在 `tests/test_education_schools.py` 设置一个托位、两个申请家庭及有服务范围的小学。验证候补、家庭接送安排、请假、搬家转学和目的学校满额时保留原班级。通过 `gaworld/family/duties.py`、`gaworld/family/plugin.py` 接入接送和家庭儿童居民；儿童与原家庭使用同一个居民编号。
- [ ] 以两个具有相同毕业资格、不同志愿的初中生测试普高与中职分流。城市配置提供学校、班级、教师、学段和服务范围，地图地点只提供位置。城外就读需有显式录取来源。
- [ ] 运行 `python -m pytest -q tests/test_education_calendar.py tests/test_education_schools.py tests/test_period_contract.py`，核对出勤记录区分逐日观测和带日期区间的汇总值。

## 3. 招生、候补与学籍变更

- [ ] 在 `tests/test_education_admissions.py` 建立志愿表：甲、乙都先报护理再报会计，丙只报会计；各专业一个名额，护理优先乙，会计优先丙。预期乙、丙分别获录，甲候补。乙放弃后甲递补，即使重放报到请求也只占一个学位。
- [ ] 新增 `gaworld/education/admissions.py` 和 `gaworld/education/enrollment.py`。依资格、项目优先级、批次种子和稳定编号匹配；同种子打乱输入行，结果仍一致。居民可按兴趣、费用、资助预期和通勤形成志愿，保存最终志愿和使用的情景参数。
- [ ] 区分申请、暂留名额、录取、报到与离校。用事务验证目标余位并转移学籍；测试并发抢最后一个名额只成功一次、失败转学保留原学籍、转专业保留已认可课程、休学复学保留成绩、报到只改变在读阶段。
- [ ] 运行 `python -m pytest -q tests/test_education_admissions.py tests/test_education_schools.py`。按专业把报到名单与已占名额逐一对齐。

## 4. 课程、实践、研究生培养与毕业

- [ ] 在 `gaworld/education/courses.py` 实现带版本的培养方案、先修条件、教师负担、教室容量和时段冲突。上课、兼职、家庭照料、社团使用同一居民的时段；同班或同项目向社交模块提供接触机会。保留每次修读结果，授予学分按学生、培养要求去重。
- [ ] 在 `gaworld/education/practice.py` 区分岗位申请、机构接收、实践完成和学校认定。带教人数受岗位限制。对接 `gaworld/work/market.py` 时分别记录实践与求职结果。研究生占用项目和导师两个名额，导师退出后保留已通过的评审，转导师成功才占用新名额。
- [ ] 新增 `gaworld/education/graduation.py`。按入学时锁定的培养方案列出已满足、未满足和待核实项。全部完成后原子登记证书、结清学籍并更新运行时学历。毕业去向读取后续升学或工作事件；研究生证书保留硕博层级，居民汇总采用既有学历词表。
- [ ] 在 `tests/test_education_progression.py` 固定两名理论课已通过的护理生、一处带教岗位、两人均接受岗位且完成后能通过评审。第一轮预期一人毕业、一人因实践延期；仅将容量改为二后预期两人毕业。另测重修、学分迁移、旧生缺成绩单、硕博缺评审、导师满额及学业支持名额用尽。
- [ ] 运行 `python -m pytest -q tests/test_education_progression.py tests/test_education_admissions.py`，并检查延期记录包含具体要求和下一次申请期。

## 5. 学费、资助与崩溃恢复

- [ ] 在 `gaworld/education/finance.py` 登记应收、资助资格和待投递事件。通过 `gaworld/family/finance.py` 替换同一学生同一期间已覆盖的估算费用；保留未覆盖的照料开支。实收和发放分别接入 `gaworld/economy/finance.py`、`gaworld/public_sector/ledger.py` 对应的账务路径。财政关闭时仅可使用有余额的显式情景资金。
- [ ] 先验证接收方能在同一次持久化中保存余额变化和教育事件编号，再启用资金投递。重启时重发未回执项，接收方对已入账事件返回原回执。给家庭估算、学费实收、奖助金额和退费分别标明学生、学期与费用类别，以便逐笔核对。
- [ ] 在 `tests/test_education_finance.py` 使用学费 100、助学金 40、家庭既有估算中同项 30 的例子。家庭净支出应为 60，校方净收入 100，资助方支出 40。分别在付款前、付款后回执前、回执后强制恢复，断言余额、流水笔数和回执一致。另测资金不足时保留未支付金额。
- [ ] 运行 `python -m pytest -q tests/test_education_finance.py tests/test_education_calendar.py`，核对跨学期恢复与未中断运行的账本。

## 6. 控制台、研究指标和端到端验收

- [ ] 在 `gaworld/education/reporting.py` 按居民、学校、专业和届别汇总。新增 `gaworld/apps/education_api.py`，在 `gaworld/apps/routes.py` 挂载并登记 `gaworld/apps/openapi.py` 和 `gaworld/accounts/policy.py`。读取当前世界并检查访问权限。学校视图只统计当前世界和所选届别。
- [ ] 在 `site/dashboard/studio.html`、`site/dashboard/studio.js` 增加居民学籍视图，在 `site/dashboard/city.html`、`site/dashboard/city.js` 增加学校和专业列表。分别展示下一申请日期、缺失要求、候补人数及原因。同步 `site/dashboard/locales/zh-CN.json`、`site/dashboard/locales/en.json`，检查深浅主题、空名单、旧生资料不全和无权限响应。
- [ ] 在 `tests/test_education_reporting.py` 构造 10 名报到者、8 名按期毕业者；其中 5 人达到毕业六个月观察日，3 人已就业，1 人已知未就业，1 人去向未知。按期毕业率应为 8/10，已观察到的六个月就业比例为 3/5，同时显示未知 1 人、未满观察期 3 人。
- [ ] 在 `tests/test_education_integration.py` 用一所中学、一所中职和一所有两个专业的大学启动真实仿真入口。固定居民选择与课程证据，在配对世界分别只改招生容量、实习容量和资助规模，核对两世界独立、投入参数可追踪。测试通过控制台 API 读回同一届别和截止日期的数据。
- [ ] 运行 `python -m pytest -q tests/test_education_*.py tests/test_openapi.py tests/test_architecture.py tests/test_period_contract.py` 和 `python -m pytest --suite core`。核对关闭插件时的默认行为、恢复运行和权限隔离。通过后更新 `docs/FEATURES.md`、`docs/features.toml`，运行 `python scripts/build_feature_map.py`、`python -m pytest -q tests/test_feature_registry.py`、`python scripts/check_doc_links.py`、`python scripts/lint_ratchet.py`。按已通过的场景更新设计状态并发布使用教程。
