# 人工社会功能实施与验收
> **类型**：实施计划 ｜ **状态**：✅ 可用 ｜ **更新**：2026-12-13 ｜ [文档索引](../README.md)

按依赖排列，括号内保留原提议编号。以下 20 项均已完成首版程序验收。新增机制默认关闭，范围及操作见[组织教程](../guides/ORGANIZATIONS_TUTORIAL.md)。仿真管线使用离线模型替身，研究工具使用定向的模拟记录。结果仅用于检验程序，不推断人群规律。

## 组织与制度

- [x] 01（2）退出、发声与忠诚。成员可选择留下、表达不满、联署复议或离开。保留原成员分母，区分沉默、明确留下和退出。复议重新表决，禁止重复计数、覆盖后续版本或追回已付款。
- [x] 02（1）自发成立组织。无种子组织时居民也能发起倡议、选择章程、招募自愿成员。检验成团、撤回、失败、跨日恢复和资金守恒。
- [x] 03（5）组织竞争与合作。检验争取成员、签约、资源共享、分裂、合并、解散及继承的账目、选择与谱系。社区支持全部操作，企业参加资金共享。见 `tests/test_organization_agreements.py` 与浏览器邀请、签署测试。
- [x] 04（12）企业经营。将生产、定价、销售、成本、利润、投资、破产与真实订单、库存、家庭消费及工资账目逐项核对。`tests/test_organization_business.py` 通过 5 项，`tests/test_organization_simulation.py -k business` 通过逐步和按日两项，`tests/test_organization_society_browser.py` 从移动页面实际下单并核验利润。
- [x] 05（7）社会规范。居民可模仿、赞许、提醒或偏离，比较有无观察、制裁时的形成、持续和消失，允许无规范。`tests/test_organization_norms.py` 验证三组受控对照与重复反馈限制。
- [x] 06（3）内部派系。按议题结盟、邀请和退出，在投票记录中核对影响力和少数控制，区分共同偏好与联盟。`tests/test_organization_factions.py` 核对五人表决中的跟随、异议和退盟。
- [x] 07（4）负责人选举与罢免。核对任期、竞选承诺、履约、换届、不信任票和交接后的权限。`tests/test_organization_elections.py` 验证换届、承诺、过半罢免和中途交接。
- [x] 08（6）制度学习与扩散。限定可见的同业业绩，追溯模仿、修改、拒绝和正式执行，保留无信息对照。`tests/test_organization_diffusion.py` 按四组核验提案及执行。

## 社会与经济

- [x] 09（8）多数意见误判。隔离私人态度、他人预期与公开表达，比较有无匿名反馈的误判、沉默及后续参与。`tests/test_organization_opinions.py` 验证反馈两组和缺答。
- [x] 10（9）公共议程。关联居民诉求、曝光、回应、联署和提案。等曝光预算比较排序，保留未发言者。`tests/test_organization_agenda.py` 比较每日一个展示名额。
- [x] 11（10）集体行动。核对自愿缴费、劳动投入、公共品交付和受益，区分无能力、未参与和参与失败。`tests/test_organization_collective.py` 核验成功、账户不足及缺少劳动。
- [x] 12（11）代际流动。关联亲代财富、教育、就业网络与继承，校验跨代流动矩阵、缺失家庭和生命周期。`tests/test_organization_mobility.py` 与 `tests/test_resident_lifecycle*.py`，按亲子对统计。
- [x] 13（13）劳资协商。员工自愿加入工会、提出集体诉求、协商工资，核对破裂、协议执行、欠薪与就业。`tests/test_organization_labor.py` 验证接受、还价、拒绝和离职。
- [x] 14（14）政策执行。追溯政府、机构、工作人员与居民各层的资源、裁量和回执，核对同政策不同执行结果。`tests/test_organization_delivery.py` 比较付款、拒绝、延期及余额退回。
- [x] 15（15）跨城流动。居民迁居、企业迁移和地方政策竞争，检验身份延续、人口与资本守恒、失败恢复及账号隔离。`tests/test_organization_migration.py` 使用世界内的多个城市辖区与两个独立世界目录，不跨账号搬运数据。
- [x] 16（16）参与式预算。居民提项目、协商、分配、支付并核验交付，检验超预算、利益分布和未获选项目。`tests/test_organization_budget.py` 交叉验证两种获选项目的款项、状态变化和未选项目。

## 研究工具

- [x] 17 社会机制追踪器。由宏观变化追到居民事件、组织决策、信息与交易，保留来源、缺口和时间顺序，避免将关联标成因果。
- [x] 18 网络溢出实验。干预前冻结关系，分层随机分配覆盖率和接收人，区分直接、朋友、家庭、邻里效应及组间不确定性。
- [x] 19 制度演化观察器。按日回放成立、换人、规则变动、分裂合并与消亡，用原始记录核对谱系。
- [x] 20 社会涌现检测器。将分层、极化、权力集中、合作网络和规范与预设基线比较，检验无信号、缺测和误报。

四项共用 `tests/test_society_research.py`。追踪器删除回执后须报告缺口。网络试验冻结 32 名居民、8 个街区的基线，核对分配与实收。制度回放检查分裂、合并及对应金额。信号检测检验短暂变化、缺日和连续两日三个情形。

## 重现验收

```bash
python -m pytest -q tests/test_organization*.py tests/test_society_research.py tests/test_resident_lifecycle*.py
python -m pytest -q tests/test_openapi.py tests/test_dashboard_settings.py tests/test_settings_browser.py tests/test_architecture.py tests/test_period_contract.py tests/test_line_budget.py tests/test_feature_registry.py
node --test site/dashboard/organization*.test.js site/dashboard/settings-core.test.js
python -m pytest --suite core -q
python scripts/check_doc_links.py
python scripts/lint_ratchet.py
```

- `tests/test_organization_simulation.py` 运行真实逐步和按日管线，覆盖资助、治理、结社、经营和组合场景。组合用例同时打开各机制，核对实际销售、项目状态、意见轮次、任期、政策委托、规范和干预分配。
- `tests/test_organization_society_browser.py` 以 390 像素宽的 Chromium 页面提交真实队列，包含公共议题、联署、表决、下一日执行与跨城补助。配置用例在临时目录保存子开关、关闭中继并读取有效配置。`tests/test_organization_budget_browser.py` 另核对参与式预算。
- 在 32 人、6 天的定向联调中，8 人分别收到 100 分干预补助。第 3 天按新规则发给居民 2 的社区资助为 200 分。第 6 天分会与原组织各余 400 分，世界总资金前后一致。第 4 天确认公共空间规范信号，两天后信号所依据的行为已离开窗口。这些结果取决于指定的动作和分配，不能用来估计真实居民的选择概率。

## 首批实施路径

1. 在 `tests/test_organization_participation.py` 用真实 SQLite、经济账户与日边界构造规则变动。先跑 `python -m pytest -q tests/test_organization_participation.py` 确认缺少行为，再接入 `gaworld/organizations/` 的成员、规则、持久命令与导出。复议恢复变更前完整参数，不能用新旧字典合并。
2. 在无种子的世界测试倡议和自愿签署，成团前不建立账户。复用现有组织创建和治理，居民行动由逐步和按日两种管线选择。验证实际名册与余额。
3. 用 `node --test site/dashboard/organizations.test.js` 检验可见状态、代办和权限。同步组织教程、命令协议与配置。运行组织测试、架构测试、核心套件、文档链接和增量检查。

2026-12-13，前两项在 `tests/test_organization_participation.py`、`tests/test_organization_founding.py`、`tests/test_organization_simulation.py` 和 `tests/test_organization_society_browser.py` 验证。逐步和按日各验证三种场景。浏览器以 390 像素宽的深色页面提交倡议，签署后从实际数据库检查退出日。仿真中选择由测试指定，未估计自发行为概率。
