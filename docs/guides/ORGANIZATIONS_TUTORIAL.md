# 组织管理、大学教务与电视台

> **类型**：教程 ｜ **状态**：✅ 可用 ｜ **更新**：2026-12-13 ｜ [文档索引](../README.md)

控制台的「组织」页有三个入口。切换页签时会保留当前页面里的未提交内容。用控制台搜索「大学」或「电视台」也可以直接进入对应页签。

| 入口 | 可以做什么 | 启用范围 |
| --- | --- | --- |
| 社区与企业 | 建立组织，拨款和招聘，处理成员提案 | 持久组织和经济系统 |
| 大学 | 按专业查名册、办理学籍、核对实习与毕业情况 | [学校与大学](SCHOOL_SYSTEM.md)的全部学段 |
| 电视台 | 编写播报、查看每条新闻的收视记录 | [公共媒体](../design/PUBLIC_MEDIA_DESIGN.md)的全部媒体 |

大学和电视台独立运行，关闭持久组织也能使用。启用按钮只修改当前世界的下次运行配置，已有专业和媒体设置会保留。仿真运行中，世界拥有者或管理员可以提交学籍申请或播报。先看请求编号和处理状态，处理成功后再查名册和播报记录。停机时还在等待的请求不会带到下一次运行。

## 社区与企业

每个组织都有固定编号。改名、修改目标或更换负责人后，仍然可以查到原来的成员和决策记录。系统会保留每版规则，组织只能使用自己账户里的资金。

关闭组织后，系统停止受理新申请和招聘。现有雇佣关系仍然有效，工资、账目和欠款继续保留。居民可以自行参与，研究者也可以代办。系统按既定规则处理，无需额外调用模型。

### 启用与入口

以开一家超市为例：

1. 在 **组织 → 社区与企业 → 创建组织** 选「企业」，填写超市名称、代号、初始资金和招聘规则。按姓名、编号或职业搜索负责人和其他成员，也可以直接填写居民编号。提交后，超市会出现在「本世界的组织」里，标为「待创建」。
2. 如果页面提示配置冲突，点「打开配置」进入 **配置 → 持久组织**。在单机世界关闭「分布式中继」（`distributed.enabled=false`），开启 `organizations.enabled`，确认经济系统已开启后保存。中继开关与「环境与感知」里的同一项设置联动。
3. 回到组织页，点待创建的超市，核对拟拨资金、负责人和成员。所有创始成员都要参加处理申请的那次仿真。点「带入运行面板」可将他们加入当前运行草稿，保留原有选择。页面不会自动保存配置或启动仿真。核对名单后再运行。
4. 每个模拟日开始时，系统处理排队的申请。在「申请与处理结果」里按组织或处理状态筛选记录。创建被拒绝时，查看原因后点「修改后重提」，原申请记录会保留。
5. 创建成功后，可按名称、代号或负责人搜索超市，在「管理这个组织」选择「发布岗位」，填写名额和月薪。岗位发布后，居民可以应聘。详情显示剩余名额，获聘员工的工资从超市账户支出。

如果有多家组织待创建，它们会在同一个模拟日开始时一起处理。点「带入全部」可以合并所有待创建组织的成员，重复的居民只加入一次。组织页核对的是已保存的运行名单，尚未保存的改动请在运行面板查看。

社区组织使用相同的创建流程，成立后按选定的规则向申请资助的居民分配预算。命令行入口是 `python -m gaworld.organizations`。

支持单机逐 tick 与按日快进。月/年快进、分布式世界、关闭经济的组合在启动之前拒绝。配置默认关闭，原有财务付款、审计列和随机数路径保留。只管理名册或排队而未运行时，不会产生付款。

启用后，日初先同步返回员工的待执行离职，再运行经济初始化；组织随后执行排队命令、资助与招聘决策，刷新就业统计，旅行模块最后按当天的雇佣关系支付年假工资。当天人工设置的宏观失业率仍优先生效，实际劳动力人数另行更新。

### 按需打开机制

打开 **配置 → 持久组织**，先看要使用的功能是否需要治理权限。

- **需要治理权限**。自发结社、复议与签约，派系和选举，制度学习，以及公共议程与参与式预算都需要开启全局治理。还要确认该组织的治理方式没有设为关闭。
- **可以独立开启**。企业经营与劳资协商，规范、私人态度与集体行动，政策经办，以及迁移、代际流动和网络溢出都可单独设置。

运行中实际使用的设置以本轮启动时加载的值为准。

选择组织后，在 **管理这个组织** 中找相应操作。表单根据开关、组织类型、选举和调查阶段显示。预算操作在「参与式预算」面板办理。代办需要世界管理权限和本世界的居民编号。届次、轮次和可引用的项目来自当前组织记录。研究者提交之后，请查看下一模拟日的处理结果。过期、无资格或资金不足的申请可能被拒绝。

## 社区资助

创建时登记成员和负责人、预算及拨款来源，选择 `equal_split`（等额分配）或 `need_first`（困难优先）。单人资助上限留空即不设上限。在「更多设置」里可以调整资助范围和最低年龄。页面按元填写金额，命令行和 API 的 `*_cents` 字段使用整数分。查看资助记录时，分别核对申请金额和实际支付金额。

等额分配在申请额、单人上限与总预算内分配，剩余分币用组织种子确定顺序。困难优先先比较本批次资助前的活期加储蓄余额，现金相同再比较已登记的同住受抚养人数，最后以种子打破平局。受抚养人数定义为同住的未成年子女、65 岁及以上父母；缺少家庭登记则注明缺失，仅按现金排序。缺少现金不视为零，无法通过困难资格评估。

默认情况下，年满 18 岁且成员资格有效的居民可以申请。每人每批最多有一项申请通过资格审核。

居民在模拟中选择申请动作后，申请也会进入同一个队列。即使居民说“已经拿到钱”，也要等系统实际付款，账户余额才会增加。

打开申请记录可以核对申请金额、提交时固定下来的资料和适用的规则版本。处理后还能查到等了几天、实际收到多少资助，或申请被拒绝的原因。

收款人须有已初始化的独立经济账户。由家庭系统提升为居民、仍由家庭统一承担支出的受抚养成员没有该账户，会以 `economic_account_missing` 拒绝申请；不会让整个组织进入支付故障。

CLI 排队示例（替换为当前世界实际居民 ID）：

```sh
python -m gaworld.organizations command --json '{"type":"create","organization_id":"care","name":"互助会","kind":"community","leader_id":1,"member_ids":[1,2,3],"initial_balance_cents":30000,"funding_source":"government","rule":"need_first","rule_params":{"max_award_cents":15000}}'
python -m gaworld.organizations command --json '{"type":"apply_aid","organization_id":"care","agent_id":2,"amount_cents":15000,"reason":"本月生活困难"}'
python -m gaworld.organizations commands
```

## 企业与工资

创建企业后即可发布岗位。填写职业和工作地点，再设置名额、月薪和最低能力值 `income_skill`。缺少资格值的申请会被拒绝。

选择录用方式时，先看希望怎样处理符合条件的应聘者。

- `lottery` 在合格者中按固定规则抽签。
- `skill_first` 按 `income_skill` 从高到低录用，同分时用组织的随机种子决定顺序。这个数值是模拟设定，尚未验证它能否衡量现实中的工作能力。

录用同步居民职业、雇佣状态与工资。岗位不超额，居民最多有一家企业雇主；主动转职释放旧岗位，退休、失业和外部工作变更也会解除旧付款关系，欠薪保留。负责人可以停止在本企业工作而继续担任负责人。

`remove_member` 解除员工合同并释放岗位。员工暂时不在本次居民名单时，离职记录等待其返回，在日初经济统计和旅行年假付款前同步就业状态；后来获得的新工作会保留。正常续跑从经济记录恢复职业与就业状态，不会重复生成离职事件。

```sh
python -m gaworld.organizations command --json '{"type":"create","organization_id":"workshop","name":"工作坊","kind":"company","leader_id":1,"initial_balance_cents":1000000,"funding_source":"firms","rule":"skill_first"}'
python -m gaworld.organizations command --json '{"type":"publish_job","organization_id":"workshop","job_id":"design","occupation":"设计师","vacancies":1,"monthly_salary_cents":400000,"min_income_skill":0.5}'
python -m gaworld.organizations command --json '{"type":"apply_job","organization_id":"workshop","job_id":"design","agent_id":2}'
```

逐步模拟和按日快进时，工资都从企业账户支付。带薪休假、工资型奖金和雇主承担的住房公积金也由企业支付。投资回报和商户分成沿用原来的资金来源。

余额不够时，企业只支付现有资金能覆盖的部分，剩余金额记为欠款。系统不会自动贷款或增加营业收入。企业补充资金后，先还欠款。

暂时不参与模拟的员工不领新工资。企业为他们保留旧欠款和相应的资金，等他们重新参与后，在切换模拟日时偿还。

补发旧工资或奖金会计入实际收款日的收入，但按日快进仍单独计算当天劳动义务。当天已经登记的年假工资，即使企业只能部分支付或无法支付，也不会再生成一笔快进工资；未付部分留在欠付记录中。

## 企业经营与破产

打开 `organizations.enabled` 和 `organizations.business.enabled`。治理可独立开关。创建一家企业后，控制台的组织详情显示日用品库存、报价和按日经营表。可由居民行动或世界所有者代办，队列按顺序在下一次日初结算。以下命令假设企业代号为 shop，负责人为 4，顾客为 5，账户有足够资金。

```jsonl
{"type":"invest","organization_id":"shop","agent_id":4,"quantity":1}
{"type":"produce","organization_id":"shop","agent_id":4,"quantity":3}
{"type":"set_price","organization_id":"shop","agent_id":4,"price_cents":225}
{"type":"buy","organization_id":"shop","agent_id":5,"price_cents":225,"quantity":1}
```

每行可分别交给 `python -m gaworld.organizations command --json`。数量为正整数，价格为整数分。企业初次启用时固定初始日产能 `capacity`（默认 2 件）、单件投入 `unit_cost_cents`（100 分）、报价 `price_cents`（150 分）和每增加一件日产能的设备支出 `equipment_cents`（500 分）。负责人可以调整售价和扩产，生产与设备款实际付给企业部门池，已承诺的工资不可挪用。顾客用个人活期购买，记入家庭成员消费类别 `organization_goods`，无独立账户的被抚养人不能下单。订单按报出的单价整笔成交，改价、缺货或资金不足均拒绝。购买是额外消费，未替代原有日常开销。

`business.json` 的 `daily` 是逐日记录。经营利润为销售额减已售件数对应的投入，再减当日新发生的工资、奖金及公积金义务。拨款、补付旧工资与投资单列。未售库存按成本计，不模拟折旧、清算拍卖或消费效用。按上述例子，首件卖出后还有两件库存，未计工资的经营利润为 125 分。连续 `bankruptcy_days` 个日终仍有欠薪（默认 7 天）会关闭企业、岗位并解除雇佣。欠薪债权保留，可继续补款偿还。

## 钱从哪里来

详情里的「可用资金」等于账面余额扣除承诺未付的金额，最低为零。工资欠付已计入承诺未付。例如账户有 1,000 元，已承诺 300 元，其中欠薪 100 元，可用资金为 700 元。

每笔拨款都要注明来源，初始资金也一样。资金可以来自政府账户 `government` 或企业部门账户 `firms`。这两个部门账户可以出现负余额，具体组织的账户不能透支。

资助按转移收入处理，不计入劳动收入税基。工资沿用原有的劳动收入和税费规则。

核对一笔付款时，用交易 ID 查找对应的扣款。记录会显示用途、实付金额和未付金额。开启组织功能后，资金总额核对表还会列出组织余额合计 `organizations_total`。

下面的示例分别展示如何修改名称与目标、交接负责人、拨款和变更规则。

```sh
python -m gaworld.organizations command --json '{"type":"update_profile","organization_id":"care","name":"河畔互助会","goal":"优先保障困难成员的基本生活"}'
python -m gaworld.organizations command --json '{"type":"handover","organization_id":"care","leader_id":2}'
python -m gaworld.organizations command --json '{"type":"fund","organization_id":"workshop","amount_cents":100000,"source":"firms"}'
python -m gaworld.organizations command --json '{"type":"set_rule","organization_id":"care","rule":"equal_split","rule_params":{"max_award_cents":15000}}'
python -m gaworld.organizations detail care
python -m gaworld.organizations history care --limit 100
```

在组织页选择“修改名称与目标”即可提交 `update_profile`。可以只改名称 `name`，也可以只改目标 `goal`。名称不能为空。模拟运行中提交的修改会在切换到下一个模拟日时生效。已关闭的组织无法再改名或调整目标。

修改后，组织编号、世代和成员都保持不变，规则版本、余额和历史决策也会保留。记录中可以查到谁改了什么，以及修改前后的值。

## 组织治理：提案—表决—执行

治理是独立开关，默认关闭。在配置的持久组织区开启 `organizations.enabled` 和 `organizations.governance.enabled`，例如：

```json
{"distributed":{"enabled":false},"organizations":{"enabled":true,"governance":{"enabled":true,"mode":"member_vote","threshold":"quorum_majority","voting_days":1}}}
```

这段是配置片段；保留原有运行路径、经济配置和种子。治理不额外调用模型，居民继续使用现有行动选择。新组织使用配置中的默认治理方式；正常续跑的已有组织第一次启用时登记默认政策，此后以组织自身持久政策为准。也可在 create 命令中指定 `governance`，或在组织页选择 **设置组织治理**。

方式包括 `off`（关闭该组织治理）、`leader`（负责人决定）和 `member_vote`（成员表决）。成员可提案修改社区的资助规则与单人上限，或企业的招聘规则。提案不能改变资金、工资、成员资格和负责人；每个组织同时处理一个未完成提案。

成员表决默认 `quorum_majority`：至少半数有资格成员参与，赞成多于反对。弃权计入参与人数，平票不通过。`electorate_majority` 要求全体有资格成员过半赞成；`simple_majority` 不设参与门槛，只比较赞成与反对。没有参与或未满足参与门槛为 `expired`，其余未通过为 `rejected`。负责人模式只接受提案开启时负责人的赞成或反对。

以下使用当前世界已有组织 care；每条命令同样等待日边界。先设置治理，再开启提案，看到提案为 open 后才提交票：

```sh
python -m gaworld.organizations command --json '{"type":"set_governance","organization_id":"care","governance":{"mode":"member_vote","threshold":"quorum_majority","voting_days":1}}'
python -m gaworld.organizations command --json '{"type":"propose_rule","organization_id":"care","agent_id":1,"proposal_id":"aid-reform","rule":"equal_split","rule_params":{"max_award_cents":20000},"reason":"希望提高支持额度并等额分配"}'
python -m gaworld.organizations command --json '{"type":"cast_vote","organization_id":"care","proposal_id":"aid-reform","agent_id":1,"choice":"yes","reason":"支持提高额度"}'
python -m gaworld.organizations command --json '{"type":"cast_vote","organization_id":"care","proposal_id":"aid-reform","agent_id":2,"choice":"abstain","reason":"暂不确定"}'
```

如果该组织只有三名有资格成员，上例两票构成参与门槛，赞成 1、反对 0、弃权 1 可以通过。负责人模式用 `leader_decide` 替换 `cast_vote`，只允许负责人，选择为 `yes` / `no`。控制台的“代成员提交规则提案”“代成员投票”“代负责人决策”是研究者代理操作，仍由执行时的资格检查决定是否接受。

时间分开记录：Day D 日边界开启，截止为 D + voting_days；默认 1 天时，Day D 行动产生的票在 Day D+1 日边界接收并结算，批准后的规则在 Day D+2 日边界执行。例如 Day 1 开启、Day 2 通过、Day 3 生效。截止日边界之后入队的票不能追补；通过当天仍使用旧规则。新规则生效后，沿已有资助和招聘执行层决策，没有直接发钱或叙述改账。

提案开启时固定未退出成员名单、负责人、规则与治理版本。缺席成员保留在成员表决分母中，后加入者不能参与旧提案；开启后退出者保留旧提案资格，但实际投票必须是本次运行中的居民。模型不额外设置投票年龄限制。首次有效选择不可改，相同选择重发不重复计票；理由缺失如实显示“未提供”。开放期间居民只感知自己的票，截止后感知总票数，研究者控制台可查看完整票记录。

人工改规则、改治理方式或关闭组织会让未决提案失效；负责人模式中发生交接也会失效，包括交接后又交回。已通过、尚未执行的决议遇到这些变化时记录 `execution_failed`，保留 `decision_outcome=approved`。队列按入队顺序执行：治理执行命令早于后来的人工命令时，先执行治理，再执行人工修改，各自有独立版本和历史。

正常日边界恢复保留提案、票和待执行命令；新世代不能接收旧世代治理命令。关闭全局治理后，未决提案失效，尚未执行的批准记录执行失败，不继续改变规则。中断日仍适用下一节的恢复约束。

组织详情增加 proposals / ballots；提案连起前后规则、固定成员、政策、来源、理由、决议与执行日、执行命令及执行规则版本。有效组织输出目录另有 `governance.json`，每个完成日也归档一份。其范围为本世代累计，参与率的分子/分母按已结算成员表决的参与席位/有资格席位求和，不能当作独立居民人数，也不要把每日累计文件相加。已有经济 metrics.json / CSV 的口径保持原样。记录器增加 `organizations.governance.proposal`、`.ballot`、`.resolution`、`.execution`、`.policy` 事件。

这些记录便于比较模型中的组织过程；治理方式的现实有效性仍需另行研究设计与验证。

## 成员发声、复议与自发结社

在「配置 → 持久组织」开启组织和组织治理，再按需开启「成员发声与退出」「居民自发结社」。这两项默认关闭，可独立启用。以下为配置片段。

```json
{
  "organizations": {
    "enabled": true,
    "governance": {"enabled": true, "mode": "member_vote"},
    "participation": {"enabled": true, "petition_percent": 50, "petition_days": 7},
    "founding": {"enabled": true, "minimum_members": 3, "recruitment_days": 7}
  }
}
```

### 从零个组织开始

居民可在日常行动中发起照护或失业救助互助会，选择资助规则和治理方式。其他居民看到倡议后可加入、拒绝或保持沉默。签署者在成立前可以撤回，发起人撤回则取消。每人同时只能发起一个招募中的倡议。同一倡议中拒绝或撤回后不能重复签署。

研究者也可以在「组织 → 代居民发起互助会」指定名称和目标。提交并运行到下一模拟日，在「居民结社倡议」选中招募中的倡议，代其他居民回应。可用以下命令复现，第一条处理后再提交后两条。

```sh
python -m gaworld.organizations command --json '{"type":"found","organization_id":"river","agent_id":1,"name":"河畔互助会","goal":"邻里照护","rule":"equal_split","mode":"member_vote"}'
python -m gaworld.organizations command --json '{"type":"charter","organization_id":"river","agent_id":2,"choice":"join"}'
python -m gaworld.organizations command --json '{"type":"charter","organization_id":"river","agent_id":3,"choice":"join"}'
python -m gaworld.organizations charters
```

系统在开启招募时固定章程、最低人数和截止日。日初先处理当批全部回应，再按本次运行中仍在场的签署者人数结算。达到门槛即成立，发起人任首任负责人。未达门槛到期、发起人不在场或关闭结社功能时结束招募。预留的代号保留在本世代历史中。新组织余额为零，可通过已有拨款命令补充。成立日期和实际创始成员以结算记录为准。

### 回应规则

在「管理这个组织 → 代成员回应规则」填写居民编号并选择回应。下例中，成员 2 对刚生效的第 2 版规则联署复议。

```sh
python -m gaworld.organizations command --json '{"type":"respond","organization_id":"river","agent_id":2,"rule_version":2,"choice":"petition","reason":"希望恢复上一版规则"}'
```

成员可明确留下（`stay`）、投诉（`complain`）、联署复议（`petition`）或主动退出（`leave`）。投诉本身不改规则，负责人先交接才能退出。员工主动退出时解除雇佣并释放岗位，已经产生的欠薪继续保留。选择在日初复核，旧规则编号不能用于新版。

从开始观察每版规则时固定原成员名单。第 1 版没有上一版可恢复。规则实质改变后，默认 7 天内需原成员的 50% 联署，人数向上取整。新成员不能签旧名单的联署，已退出者的签署不计入当日有效人数。达到门槛且有在场签署人、没有其他未完成提案时，以现行治理方式启动一次新决策。席位被占用时等待至截止日。通过后最早次日恢复上一版完整规则和参数，规则版本继续递增，已发资助不追回。

在组织详情及完成日的 `governance.json` 查看每版的 `participation` 和全部 `charters`。同一成员可能先投诉再退出。明确留下、未表态、退出、实际留会分别统计，不能把未表态视为支持。记录保留居民自主或研究者代理的来源。自主选择只有动作时，理由留空。

## 组织签约与重组

在持久组织和组织治理已启用时，打开「组织签约与重组」。对应配置为 `organizations.agreements.enabled`。签署期 `decision_days` 默认 7 天。打开一个组织，选择「代居民提出协议」。提交并运行到下一天后，打开协议任一方，选择「代居民签署或拒绝」。签署时核对协议编号。每人签一次，发起人自动签署。下表是此模型的决策假设。

| 协议 | 谁参与 | 执行结果 |
| --- | --- | --- |
| 共享资金 | 两个组织各自的负责人，两人须不同 | 按约定金额划转，不能透支或动用预留款。企业也可参与 |
| 邀请加入 | 社区负责人和受邀居民 | 居民可分别接受或拒绝不同组织的邀请，允许同时参加多个社区 |
| 分立 | 社区普通成员发起，原负责人批准，至少两名普通成员自愿签署 | 签署的普通成员转入分会，发起人任负责人。按转出人数占比向下取整到分，其余款项留在原会 |
| 合并 | 两个社区的全体成员一致同意，双方负责人须不同 | 发起方余额和成员转入存续方，原组织终止，存续方沿用自身规则，重复成员只计一次 |
| 解散 | 社区全体成员一致同意 | 全员离会，余额退回该组织登记的拨款部门，组织终止 |

签约独立于规则提案的多数门槛。成员、负责人任期、规则或治理版本改变时，待签协议失效。日初按命令入队顺序记录签名，处理完当批命令后结算，到期日接收最后一批回应。终止与管理菜单中的普通关闭不同，终止后不能再拨款。成员主动提出的资金共享默认取可用余额的十分之一，研究者代理可指定金额。

例如，先让组织 river 的负责人 1 提出共享 3 元。运行到下一天后从组织详情读取协议编号，用它替换下方的 `agreement-id`，再让收款方 lake 的负责人 4 签署。

```sh
python -m gaworld.organizations command --json '{"type":"offer","organization_id":"river","agent_id":1,"operation":"share","target_id":"lake","amount_cents":300}'
python -m gaworld.organizations detail river
python -m gaworld.organizations command --json '{"type":"sign","organization_id":"river","agent_id":4,"agreement_id":"agreement-id","choice":"accept"}'
```

在 `governance.json` 的 `agreements` 查看原始条件、签名、结算结果。在双方交易记录核对同一份回执。组织总流入包含收到的协议款，计算全市新增资金时不能重复统计内部转账。

## 公共空间规范

启用 `organizations.norms.enabled` 后，每个组织有一处共享空间。每天每位成员可收拾一次（`practice`，`choice=tidy`）、留下杂物（`mess`）或不行动。现存杂物按当日净增减计算，最低为零。开启 `observe` 可模仿（`imitate`）其他成员此前的行动。再开启 `feedback` 可赞许（`praise`）或提醒（`remind`），当事人会在后续感知中读到反馈。两项默认开启，可分别关闭作对照。后三种命令使用所观察行为的 `event_id`，可从组织详情的 `practices` 查看。所有命令另传组织代号及居民编号。反馈只产生社会压力，不代替居民决定。

怎样判断一种做法是否已经成为组织规范？打开组织详情或查看 `norms.json`。系统只看最近 `window_days` 天内每位现有成员最后一次的做法，默认看 3 天。没有行动的成员也算在总人数里。

要达到“形成”标准，至少两人采用同一做法，且占全体成员的比例达到 `threshold_percent`（默认 67%）。在公开反馈的人中，支持者还要多于反对者。提醒别人改用另一种做法，计作支持另一种做法。

每天的记录会区分规范是否已经形成。形成后，还会跟踪它是持续、改变还是消失。这些记录反映模拟中的行为，单靠出现频率无法判断成员内心是否认同。

## 议题联盟与少数票

治理开启后可打开 `organizations.factions.enabled`。成员用 `organize` 提出议题（`rule`）和投票建议（`choice=yes/no`），发起人用 `invite` 指定 `faction_id`（组建命令 ID）和 `invitee_id`。被邀请人用 `align` 指定 `faction_id` 和 `choice=join/decline/leave`。同一规则每人最多加入一个联盟，发起人离开即解散。

每位成员始终独立投票。控制台展示联盟与提案统计。只按投票时明确加入的关系归组。成员数低于选民半数记为少数联盟。固定选民分母和通过门槛，移去该联盟至少两张与建议相同的票，若是否通过发生变化则标记关键票。这个检验只衡量票数作用，不能证明说服或操控。

## 负责人选举与罢免

打开治理与 `organizations.elections.enabled`，默认任期 `term_days` 为 30 天，末尾 `voting_days` 为 3 天。任期至少比投票期长两天。开届时冻结选民名单，投票者仍须在籍。任期前段可用 `stand` 声明竞选并承诺一项规则 `rule`。投票期用 `elect` 选择 `candidate_id`，全体选民过半才当选，否则原负责人留任。所有选举命令须传届次 `term`。

其他成员可在提名期用 `recall` 自荐接任并提出规则承诺，每届一次。下一日起按相同投票天数用 `confidence` 选择 `remove` 或 `retain`，全体过半支持更换时优先于同期选举。换人即时更新审批权限，下一届从次日起计。控制台按届展示承诺及履行情况。履约仅指任内观察到承诺的规则已生效，保留版本证据，无法归因到某个人。直接手工交接会中断原届。

## 制度学习与扩散

打开治理与 `organizations.diffusion.enabled`。负责人可用 `publish_result` 发布当前规则版本截至上一完成日的申请、资格、实际获助或录用总数，以及社区资助金额和单人上限。无已决申请时不能发布。其他同类组织可观察 `visible_days` 天（默认 7），将 `observe` 设为 false 可建立无信息对照。

成员用 `learn` 指定 `report_id` 和选择。借鉴（`copy`）使用公开规则和已披露的资助上限，保留本地资格限制。修改（`adapt`）将已披露上限减半取整，要求原上限至少 2 分。拒绝（`decline`）只留记录。前两项仍须按现行治理表决、到期执行。组织详情和 `diffusion.json` 保留来源版本与执行结果。公开数据来自自愿发布，无法据此判断哪项规则更有效。

## 多数意见与公共议程

`organizations.opinions.enabled` 启动一次三阶段的原规则保留调查，按开始日 `round_id` 冻结成员。依次用 `opinion` 提交私下选择 `position=yes/no` 和多数预期 `expect=yes/no/unknown`，`express` 与 `reconsider` 分别提交两轮 `choice=yes/no/silent`。缺答和主动沉默分列。全体成员过半选择同一立场才有明确多数。答复人数达到 `minimum`（至少 3 人）后可计算汇总，打开 `feedback` 才会在第二轮公开表达前向居民显示匿名汇总。研究者可在世界本地 SQLite 和运行原始记录中查看单人数据，模拟中的匿名反馈不提供真实隐私保护。

`organizations.agenda.enabled` 需要开启治理。用 `raise_issue` 提交期望的规则 `rule` 和可选诉求 `reason`。每天展示 `slots` 个议题（默认 2 个），`ranking` 取 `fifo`（最早）、`recent`（最新）或 `support`（支持人数）。曝光记录表示进入可见列表，未测量实际阅读。成员对已展示的 `issue_id` 可 `endorse` 联署，负责人可 `reply_issue` 回应 `consider/oppose`。在 `days` 天内（默认 7 天）获得至少两人且达到原成员数一半的有效联署后，按已有治理流程提案。负责人反对不会抹除已收集的联署。`agenda.json` 逐日保留候选、展示及未发起诉求的成员。

## 集体行动

打开 `organizations.collective.enabled`，由一位成员用 `commons` 和 `kind=room` 发起共建休息室。其他成员可用 `contribute` 指定 `project_id` 和 `choice=pay/labor`，每人只能选一种。默认募集 `duration` 为 3 天，需 `workers` 一份劳动和 `cost_cents` 500 分。付款者均摊，受个人活期余额限制，可能由一人承担全款。截止时资金或劳动不足，所有人均不扣款、不消耗劳动。

成功时实际费用付给供应部门，劳动者时间压力增加 0.1，原名单中仍在场且在籍的全体成员压力下降 0.05，均限制在 0 到 1。时间压力超过 0.9 者无法出工。这些数值是试验设定。`collective.json` 保留回执、压力变化、无能力者和未参与者。

## 代际流动和劳资协商

打开 `organizations.mobility.enabled` 后可查 `mobility.json`。按家庭模块的明确亲子关系去重，采用父母首次有账户时的四类账户资产和成年子女当期资产，分别按人去重排序，同值取中间名次，按亲子对计入五乘五矩阵。一个孩子有两位已知父母时会出现两对。缺失父母、没有观测到亲代、未成年或缺少账户的孩子另列。共同的在职联系人不代表实际求职引荐，教育使用居民已有记录。

附加开关 `bequests` 默认关。启用居民生命周期且发生死亡时，正的活期余额均分给仍在场且已有独立账户的子女，余分按居民编号顺序分配。没有合格子女时保留原余额。储蓄、投资和公积金不转移，开局模拟的家庭资产也不计作本次继承回执。

打开 `organizations.labor.enabled`。企业员工用 `union` 选择 `join/leave`。至少两名会员时，会员可用 `demand` 和 `raise_percent`（1 至 100 的整数）提出集体涨薪。负责人用 `negotiate` 选择接受、拒绝或还价（`accept/reject/counter`，还价取一半向下取整，最低 1%）。会员用 `ratify` 选择 `yes/no`，两步均带协商编号 `bargain_id`。每段时限 `days` 默认为 3 天，全体会员过半赞成更新个人合同，非会员和新招聘岗位不受影响。协商中人员或工资基准改变会失效。按原工资链路支付并记录欠薪。

## 政策执行与参与式预算

想手动参与预算时，建议按天推进仿真。启用治理和参与式预算后，在社区组织详情里查看预留资金和当前阶段。先选择成员提交项目，进入讨论阶段后选择项目并填写意见，投票阶段再为成员选定一个项目。每次提交后推进一个模拟日查看结果。投票结束后，面板还会显示哪些项目已交付、实际受益人数和模拟压力变化。

打开 `organizations.delivery.enabled` 时，政府部门池按每个社区 `budget_cents` 拨入专项资金并预留，每人补助 `grant_cents`。负责人通过 `assign_staff` 指定经办成员 `staff_id`。成员可用 `request_grant` 申请一次。次日起，经办人对别人的 `case_id` 可用 `process_grant` 选择 `pay/deny/defer`。每日办理上限 `capacity` 默认 2，`days` 默认 7。到期未决申请失效，余款退回政府。默认每社区 10000 分、每人 1000 分。每个社区只开一轮。`delivery.json` 保留政府、机构、申请、裁量、回执和退回记录。本项按政府账户记账，不改写公共部门的其他转移支付。

治理开启后可启用 `organizations.budget.enabled`，社区从未承诺余额预留至多 `budget_cents`（默认 10000 分）。每阶段一天。成员分别可用 `project` 提出一个休息室或互助照护项目（`kind=room/care`，`cost_cents` 为正整数分），用 `discuss` 对指定 `project_id` 留下 `support/oppose` 和理由，最后用 `allocate` 选一个项目。按得票降序、同票按提交顺序，跳过无票或余款不足的项目。未分配款释放，次日将获选项目款付给供应部门。休息室降低当期在场成员的压力，照护降低时间压力，幅度为 0.05。无人在场时不付款并标记未交付。`budget.json` 可核对提案、讨论、得票和实际受益。

## 同世界跨城流动

`organizations.migration.enabled` 使用同一世界的多个城市辖区，按 `cities` 列表的首个代号登记初始居民。默认 `["east","west"]`。辖区按常住地划分招聘市场，共用一个政府部门池和一张底图。该模型不切换城市数据包，不改写原始人口文件。

世界管理者可提交 `city_policy`，用 `organization_id` 指定城市代号，`resident_cents` 和 `company_cents` 指定首次迁入奖励，`capacity` 指定人数上限。居民以原城市为 `organization_id` 发出 `relocate`，企业负责人以企业代号发出 `move_company`，均用 `destination` 指定目的城市。原合同保留，只有同城才能新应聘。相同主体在同一目的地至多获补一次。没有独立账户的居民不收款。`migration.json` 汇总各城市人口、居民资产和企业资金。失败不改动原归属，未完成日沿用组织恢复检查。

## 持久化、隔离和恢复

`stateful=true` 在正常日边界续跑，`stateful=false` 开始新世代。只读 API 可带 `generation_id` 查看旧世代；CLI 可用 `--generation <id>` 读取旧名册和历史，不能向旧世代写入。组织状态位于有效 `memory_dir/organizations.sqlite`，经济回执与居民账户一起保存，组织经济检查点也在 memory 目录。城市、账号世界和平行实验通过既有运行路径隔离；CLI 可用 `--world <已有世界ID>` 选择本地世界。API 只能操作当前世界，客户端不能指定存储路径，写入限世界拥有者或管理员。

旧世代的列表返回该世代最后完成日与恢复标记，执行状态为 `historical_read_only`。更早、没有保存这些元数据的世代返回空值，不借用当前世代的运行状态。

一个目录只允许一个组织执行者。更换居民子集不删除其他成员。居民 ID、姓名、性别、出生日期指纹和人口来源用于发现不兼容的旧状态。组织时间与居民时钟矛盾时拒绝恢复。`python generative_city_sim.py reset` 清理居民与组织运行状态及导出，保留配置中的种子定义。

SQLite 与居民 JSON 不是统一的世界事务。首版保证正常日边界恢复；中途未达到检查点、回执缺失、文件损坏或账目矛盾时显示 `recovery_required` 并停止付款，不能用重试绕过重复支付检查。完整任意 tick 回滚和自动故障修复仍需世界检查点能力。

## 输出和规则对照

有效 `organizations.output_dir` 下有最新 `snapshot.json`、`metrics.json`、`metrics.csv`，并在 `generations/<世代>/day-<日>/` 保留每个完成日的 JSON 快照和指标。记录器还有组织、成员、申请、决策、交易与摘要六类表。每项带世代和日标识；指标说明岗位占用、录用、实付、欠付、预算利用率、等待与拒绝。

社区覆盖率是已实付资助申请数除以已决策合格申请数；企业覆盖率是录用数除以已决策合格应聘数。拒绝按原因统计。分组使用每项申请在决策前冻结的年龄（35 岁以下、35–64 岁、65 岁及以上）、性别和就业状态，保留未知值，并输出申请数、合格数、实付资助、录用、拒绝和等待天数。这里按申请计数，同一个居民跨日申请会重复计数；原始 CSV 的分组列和拒绝原因列使用 JSON 编码。目前未接入研究工作台预注册假设的多来源自动评分。

`gaworld/organizations/examples/equal_lottery.json` 与 `need_skill.json` 提供相同居民、预算、种子下的规则对照配置；分别使用独立运行目录，并在两个世界提交相同申请与岗位命令。不要把两套规则当作现实政策有效性的结论。经营收入取决于实际成交，劳资协商取决于员工参与、报价和表决。

### 离线生成规则对照报告

在控制台的 **组织** 页点击右上角 **下载 Day N 指标 JSON**，即可保存当前世界最近完成日的原始指标。查看者即使没有管理权限也可以下载；尚未完成第一日时按钮不可用。下载请求固定世代与完成日，文件名包含二者，不会因为正在开始新世代而误取旧的顶层文件。两个世界的文件下载后，可直接作为下列 `compare` 命令的输入。

接口 `GET /api/organizations/exports/metrics` 也可读取当前世界的档案；可选 `generation_id=<世代>&day=<完成日>` 查询历史。参数省略时使用所选世代最后完成日；更早没有完成日元数据的世代必须显式指定 `day`。后续某日尚未完成或需要恢复时，之前已完成日的档案仍可下载。缺失档案返回 404，损坏或标识不匹配返回 409，非法、重复或跨世界路径参数返回 400。

在页面上下载时，系统会直接保存文件内容。如果自己调用接口，请从返回的 JSON 对象里取出 `content`，按原始 UTF-8 内容保存，保留整数金额。把整个返回对象保存为 `metrics.json` 会多出一层字段。

用 `filename` 和 `content_type` 确认文件名和格式，用 `sha256` 核对原始文件。其余的 `generation_id`、`day` 和 `scope` 标明世代、模拟日和统计范围。客户端不能指定服务器文件路径或其他世界。

两个世界运行完成后，选择同一完成日的 `metrics.json`，可一次比较社区与企业：

```sh
python -m gaworld.organizations compare \
  /path/to/equal-world/organizations/metrics.json \
  /path/to/need-world/organizations/metrics.json \
  --output-dir /path/to/reports/organization-comparison \
  --left-label '等额资助 / 抽签招聘' \
  --right-label '困难优先 / 技能优先'
```

路径替换为两个运行的实际导出位置。最新导出日不同时，使用 `generations/<世代>/day-<日>/metrics.json` 选择同一天。加 `--organization-id mutual-aid` 可只比较一个共有组织。输入文件已经确定来源，因此 `compare` 不接受全局 `--world` 或 `--generation`。

输出目录包含 `comparison.md`（中文表格）、`comparison.json`（完整结构）和 `comparison.csv`（一行一个指标或群体指标）。差值统一为右减左；Markdown 的比例差使用百分点、金额使用元，JSON/CSV 金额保持整数分。报告保留输入绝对路径与 SHA-256、世代、完成日、当前规则及其版本。工具只读导出文件，不打开组织数据库，不运行仿真或调用模型；输出不能覆盖输入文件。无效输入会返回退出码 2。

导出范围必须是 `cumulative_current_generation`，表示截至该日的世代累计值，不应把每天的快照相加。比较器检查同日、组织 ID 和类型、整数金额、申请结果分割、欠付与应付实付的一致性、群体合计与覆盖率分母。覆盖率和平均等待按整数计数重新计算；零分母保留为空，任一侧无分母时差值也为空。未知群体保留，全部零值分组保存在 JSON/CSV 中。

预算利用率的分母为拨款、销售与组织间转入的累计总额。现有指标没有单列支出分币数，工具不会从浮点比例反推金额。拨款的部门来源须查配置和交易历史。当前规则版本大于 1 时，报告提示累计结果可能含有较早规则的决策。

同日、同组织只是文件可比较的必要条件。人口、初始预算、拨款安排、申请输入、种子和代码版本仍须结合原始运行资料核验。报告提供描述性差异；因果推断、重复种子的统计分析和预注册评分需另行设计。

## 社会机制研究

以下工具都读取本地 JSON。先在当前世界的 `organizations.output_dir/generations/` 里找到要研究的世代，核对目录下的 `day-N` 和对应快照。示例假设组织代号为 `care`，世代有六个完成日。用实际世代路径替换第一行。每次运行请选择新的输出文件，命令不会覆盖旧报告。

```bash
archive="output/organizations/generations/实际世代代号"
python -m gaworld.research.society trace "$archive" --organization care --day 3 --out trace.json
python -m gaworld.research.society evolution "$archive" --out evolution.json
python -m gaworld.research.society emergence "$archive" --baseline-days 2 --out emergence.json
python -m gaworld.research.society spillover "$archive/day-6/spillover.json" --out spillover.json
```

### 机制追踪与制度演化

- `trace` 比较相邻完成日的资助、录用、工资、欠付、余额和申请数。从当天决策的申请追到居民、规则版本、来源提案、投票人和信息记录。资助另按交易编号核对已入账回执。查看 `gaps`，缺少前日指标时差值留空，缺回执或无法核验提案时保留缺口。报告只说明记录能否关联，不推断同一天内未记录的顺序或因果关系。
- `evolution` 按日终快照回放组织、负责人、规则和余额变化。分裂、合并与解散核对谱系和应有的转出、转入账目，查看 `lineage[].verified`。遇到缺日时重新标记首次观测，避免跨越空档推断交接。日内先后发生的多次换人可能只看到最终状态。
- 报告保留 `generation_id` 和读取文件的 `source_sha256`。快照世代、日期不一致或尚未结算的输入会被拒绝。不同实验请各自使用独立世代。

### 网络溢出实验

在干预前启用 `organizations.spillover.enabled`。首次启用的日初、处理组织命令前冻结当时的居民、朋友、家庭与街区，本世代仅分配一次。按街区人数排序后相邻配对，在每对中随机选一个街区覆盖一半居民（人数向下取整），另一个覆盖率为零。种子 `seed` 默认 42，政府部门池为被选中且有独立账户的居民发放一次补助，`amount_cents` 默认 1000 分。实际到账以回执为准。缺少街区和未能配对的街区另列，不能当作零覆盖对照。

`spillover` 读取指定日的实验记录，比较活期、储蓄、投资、公积金四项合计相对基线的变化，单位为分。直接比较在高覆盖街区内按是否被分配分组。其余三项只看未被分配者，分别按朋友或同户成员是否被分配、所在街区是否高覆盖分组。分组依据是分配，报告另列到账人数、缺测与暴露重叠。按街区对整体重抽样 500 次，至少两对且至少 400 次有效才给出 95% 分位数区间。朋友与家庭关系可能重叠，其他同期支付也会改变余额，不宜将这些未调整差异单独归因于一种传播途径。

### 自然涌现实验

从项目根目录使用独立研究命令。先在本机 Ollama 准备支持结构化输出的模型，默认使用 `gemma4:e4b`。首条命令会实际调用本机模型。数据来自仓库中的杭州虚拟居民，结果保存在全新目录，不切换控制台世界。已有输出不会覆盖。

```bash
study="output/natural-study-01"
python -m gaworld.research.society.natural --out "$study" --size 8 --days 10 --seeds 20261213 20261214
python -m gaworld.research.society.natural_audit "$study" --out "$study/audit"
python -m gaworld.research.society.natural_replay "$study" --out "$study/replay.json"
python -m gaworld.research.society.order_check "$study" --out "$study/order.json"
```

抽样种子固定为 20261213，从姓名匹配、成年且职业、生活、性格和价值观完整的档案中不放回抽取。每人起初认识抽样顺序环上的两个邻居。各轮保留同一名册和初始关系。每个种子分别控制模型采样、菜单顺序及经济随机过程。使用按日简报、经济和组织插件，居民均可不办理事务。没有预置组织、指定选择或研究者拨款。发起人选择互助类型、分配办法和治理模式。已报名的发起人可撤回，满三人且发起人仍在时成立，由发起人担任首任负责人。

同日所有居民选择完成后按固定名册顺序提交，次日按入队顺序处理，整批处理后判断是否成团。末尾增加一个仅结算、不再生成选择的模拟日，示例中为第 11 天。进行中的招募不能算作失败。模型在简报中说做了某事也不能代替受理记录。

如需检查问法敏感性，继续运行以下命令。前两条会实际调用模型。第一条只对首日做配对的意愿询问。第二条复用首日已核对的意愿回答，并从相同名册另跑全程。此后每天先问是否办理，拒绝时只生成日常简报并更新状态和记忆，愿意时仍可放弃具体动作。两种流程同时改变了提示及回答格式，后续可见机会会随经历分化。首日对照用于检查敏感性，不宜据此单独估计某一个因素的影响。

```bash
python -m gaworld.research.society.intent_check "$study" --out "$study/intent"
python -m gaworld.research.society.opt_in "$study" --out "$study/opt-in"
python -m gaworld.research.society.natural_audit "$study/opt-in" --out "$study/opt-in/audit"
python -m gaworld.research.society.natural_replay "$study/opt-in" --out "$study/opt-in/replay.json"
python -m gaworld.research.society.natural_report "$study" --out "$study/report.html"
```

- `protocol.json` 记录名册、参数、观察口径和文件指纹。模型通过本机 11434 端口调用，每个居民日一次简报，对照另加一次意愿回答。失败或越界选择会中止，保留已有证据。请换新目录重试。
- `audit/decisions.csv` 每位居民每天一行，包含日简报、记忆、选项、入队编号和结算结果。按种子查看 `calls/` 中的原始提示和回复。对照中 `prompt` 保留问意愿前的完整上下文，实际简报提示记录在 `digest_prompt`。原始材料包含居民档案，请按研究用途保管。
- `audit/summary.json` 按每天看到过该类候选的居民人数累计机会，同一居民同一天遇到多份同类倡议只计一次。对照的机会数取自询问意愿时的完整菜单，放弃办理仍计入该分母。议题联盟至少需两名成员，规范使用三日窗口和反馈条件，分立须有执行记录和分会。运行中组织不足两个时，负责人集中度留空。没有机会时不能把零次行动解读为居民拒绝。
- `replay.json` 来自离线重放。用已存回答在临时目录重新执行，核对提示、候选、逐日状态和资金账本，允许新世代的标识符和创建时间不同。重放一致只说明程序处理相同输入的结果一致。
- `order.json` 检查同日多人回应同一倡议时的处理顺序。每个有冲突的日期从原始经历单独重放，保留同一天所有人的选择，仅倒转当天提交顺序，核对次日回执和成立名单。变更后的结果不传到后续日期。此检查不调用模型。
- 直接打开 `report.html`，切换种子或决策方式，点选居民日格子核对其简报及受理结果。倡议时间线按处理顺序列出签署变化。

### 社会涌现信号

`emergence` 取前 `--baseline-days` 天的均值为基线。此后连续两个自然日均达到表中增幅才记录信号，确认日是第二天。缺测和未达到阈值分别记作 `missing` 和 `no_signal`。

| 信号 | 每日统计口径 | 相对基线至少增加 |
| --- | --- | --- |
| 分层 | 代际流动档案中符合条件的子女去重后计算资产基尼系数，负值截为零 | 0.10 |
| 表决分歧 | 运行中组织有明确通过或否决结果、至少两张赞成或反对票的成员提案，累计平均 `4 × 赞成 × 反对 / (赞成 + 反对)²` | 0.25 |
| 权力集中 | 在任负责人各自负责的组织占比的平方和 | 0.20 |
| 合作网络 | 运行中组织间已执行共享资金协议的无向关系密度，需开启组织协议 | 0.15 |
| 规范 | 当天记录到公共空间规范的组织占有观测组织的比例 | 0.25 |

这些阈值用于筛选值得回放的时间段，尚未做显著性检验或现实数据校准。缺少相应功能的记录时，不能把缺测解释为社会现象不存在。

## API

- `GET /api/organizations` 返回当前世界组织与执行状态。`institution_commands` 列出已启用机制的命令、字段和治理依赖，`command_day` 是最近已处理命令的模拟日。`launch_issue` 说明当前组织配置的启动冲突，最终启动时还会检查存档和运行环境。旧世代只读。
- `GET /api/organizations/<id>`、`/<id>/history`：实际状态与审计历史。
- `GET /api/organizations/commands`、`/commands/<id>`：排队、已应用或拒绝状态。
- `GET /api/organizations/exports/metrics`：当前世界已完成日的指标下载，可选世代和完成日。
- `POST /api/organizations/commands`：提交命令，返回 202；使用 `command_id` 幂等提交并查询最终状态。

创建、名称与目标修改、加入/退出、交接、拨款、资助申请、岗位发布、应聘、规则修改、关闭，以及治理设置、提案、投票、负责人决策均使用这一命令协议。OpenAPI 包含完整路由和命令字段。
