# 运行学校与大学
> **类型**：使用教程 ｜ **状态**：✅ 可用 ｜ **更新**：2026-12-13 ｜ [文档索引](../README.md)
> 中文 | [English](SCHOOL_SYSTEM.en.md)

在控制台 **组织 → 大学** 点「启用学校与大学」，再从运行面板启动当前世界。开关 `education.enabled` 影响所有学段，默认关闭。内置情景有幼儿园、小学、初中、普高、中职、大专、本科护理与会计，以及硕博项目。校名、学位数、学制和费用均为可修改的模拟参数。

## 从组织页办理大学学籍

1. 搜索院校、院系或专业。首次运行前，页面展示大专、本科、硕士和博士的培养方案，并标明「配置预览」。运行后改为显示该世界保存的专业、名额和学籍。休学占用学位，待报到名额也会保留。可用名额还受导师余量限制。
2. 从名册点学生姓名，或点「查询与办理学籍」按居民编号查询。仿真运行时，系统根据学籍提供申请入学、报到、转专业、休复学、实习签认或评审等选项。入学志愿会在下一次招生时参与匹配。收到报到通知后，放弃录取会释放名额。
3. 提交后先看队列回执。仿真处理后再核对结果，未通过时可查看原因。同一居民有待处理请求时请先等处理完成。旁观者可查阅记录，无法代办。

控制台直达地址为 `/console#organizations?tab=university`。接口 `GET /api/education/schools?view=university` 返回高校目录，加上 `&program=nursing` 可查护理专业的名册。保留「城市」页的全学段概览。

## 看一届学生

1. 让运行区间覆盖开学与期末。默认两个学期分别为 3 月 1 日至 6 月 30 日、9 月 1 日至次年 1 月 31 日。模拟起始日期由 `calendar.start_date` 决定。
2. 在「城市 → 当前世界的学校与大学专业」展开列表，查看学位占用、申请、候补和课程或实习容量瓶颈。在「智能体工作台」选择居民，展开「学籍与培养进度」，可查本学期课程、缺项、导师、实习及毕业日期。跨城只读浏览时，学籍留在对应的运行世界。
3. 对只有「大学生」标签的人，院系、专业与学分保留未知。具体在读阶段能匹配到项目的居民从模拟开学日起修读，之前的课程不补记。招生事件保存志愿来源、种子和排序结果。学籍写入当前运行的 `records/education.sqlite`。继续运行沿用该世界的记录，重置仿真会清除运行记录。
4. 历届统计按专业和实际报到届别分组。按期毕业率的分母是该届报到人数；六个月就业读数的分母是已满观察期的毕业生。截止日缺少状态观测者计为未知，未满六个月者单列。

## 三天复现一个实习瓶颈

在新的实验世界里，让居民 1 和 2 都参加运行。以下是可合并到世界配置的 JSON。这个短学期专门用于验收容量机制；常规世界沿用原有学制。

```json
{
  "calendar": {"start_date": "2025-09-01"},
  "agent_ids": [1, 2],
  "random_seed": 42,
  "education": {
    "enabled": true,
    "terms": [["09-01", "09-03"]],
    "programs": {
      "nursing": {
        "school": "城市大学", "department": "护理学院", "stage": "本科",
        "name": "护理", "terms": 1, "capacity": 2, "entry_degrees": [],
        "courses": [{"id": "theory", "name": "护理理论", "credits": 4, "slot": "am"}],
        "practice": {"provider": "教学医院", "capacity": 1}
      }
    },
    "students": {
      "1": {"choices": ["nursing"], "continue": false},
      "2": {"choices": ["nursing"], "continue": false}
    }
  }
}
```

运行三天。两人完成理论课且没有缺勤或时间冲突时，只有得到医院名额的人能通过实践审核。复制相同初始世界，只把医院的 `capacity` 调到 2，再运行三天。在研究工作台的「平行世界」可以用相同居民与种子做这组对照。报告的 `education_cohorts` 和 `education_cohorts.csv` 保存各届人数、截止日及可比时的毕业人数差。样本和观察日期不一致时，差值为空。

## 调整招生和培养

- `students` 以居民编号为键，`choices` 是首轮有序志愿，`next_choices` 是后续升学志愿。系统检查升学路径、项目要求的 `entry_degrees` 和 `districts`。同顺位按独立种子打破平局。通过 `priority` 可为特定居民配置各专业的优先级。启用 `manual_report` 后录取名额保留到期末，学生可主动报到或放弃；主动放弃时按本批原顺位递补。
- 项目保存入学时的培养方案。课程可指定学期 `semester`、先修课 `requires`、学分、教室、教师、容量和最低出勤率。`teacher_id` 可绑定本世界教师居民，`teacher_load` 限制教师每期开班的时段数。学生的 `electives`、`max_courses` 和 `busy_slots` 分别控制选修、负荷和被占用时段。项目可设置毕业所需 `min_credits`、班额 `class_size` 与辅导名额 `support_capacity`。
- 每个教学日按课表和请假记录估算出勤。逐日运行会将课程、授课、接送和实践加入日程；兼职、照护或社团占用课程时段时会记下冲突。快进模式按覆盖时段作汇总估算，课程结果标明来源。
- `practice.requires_signoff` 设为 `true` 时，学校需收到实习签认。研究生默认需要导师和逐项评审；每次只确认下一个未通过的节点。毕业后读取世界中可观测的就业状态；开启真实工作市场时，毕业生还能看到当前适配的工作机会。
- 项目用整数分设置 `tuition_cents`、`aid_cents` 和与家庭估算重叠的 `overlap_cents`。学生可指定付款人 `payer`；成为居民的家庭儿童优先使用同住家长。助学金受全世界的 `aid_budget_cents` 和来源余额双重限制，`aid_source` 可为企业池 `firms` 或已开启公共财政的 `government`。收费受付款人活期余额限制，回执分别列实收、资助和未付款。经济模块未开启时，账单保持待处理。

## 运行中办理学籍

向当前运行世界的 `POST /api/interventions/education.change` 提交操作。例如 `{"resident_id": 2, "action": "transfer", "target": "accounting"}` 申请同学段转专业。使用通用干预面板或查询 `GET /api/interventions` 核对应用结果。

| 操作 | 参数和结果 |
| --- | --- |
| `apply`、`report`、`decline` | 申请时传项目编号；待报到居民可确认或释放已获名额 |
| `pause`、`resume`、`withdraw` | 休学、复学或离校；休学保留学籍和既得学分 |
| `transfer`、`absence` | 转学或转专业先检查余位，按目标项目的 `transfer_credit_ids` 认定课程；请假登记当前模拟日 |
| `mentor`、`review`、`signoff` | 更换导师时传姓名，离任时传空串；评审传节点名；实践签认作用于当前岗位 |
| `outcome` | 手动记录当前日去向，取值为 `employed`、`unemployed`、`further_study` 或 `unknown` |

用 `GET /api/education/resident?id=2` 读完整证据与账单；用 `GET /api/education/schools?cohort=1` 按入学模拟日筛选专业和届别统计。所有读取均使用当前世界的权限和运行目录。
