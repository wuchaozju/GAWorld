# 第 7 章　语言模型作为仿真引擎

> 这一章解决"LLM 怎么让仿真有'人味'"的问题。我们讨论四个主题:为什么 LLM 改变了社会仿真、提示词工程的实操、可靠性与裁判偏置、成本控制。读完本章,读者应该能把一个用规则系统做的智能体升级为用 LLM 做的智能体,并理解其中的关键工程取舍。
>
> 本章补充:理论深度视角。除了工程实现,本章还讨论:
> - 符号接地问题 (Symbol Grounding Problem)，LLM 的"意义"如何与真实世界对接
> - 分布语义学 (Distributional Semantics)，LLM 理解语言的统计基础
> - 认知架构与 LLM，LLM 与 ACT-R、SOAR 的关系
> - 涌现能力理论，为什么 LLM 在 scale 后涌现出推理能力

---

## 7.1　LLM 为什么改变社会仿真

### 7.1.1　理论背景:从符号接地到分布语义

LLM 不是凭空出现的：它有几十年的理论铺垫:

- **符号接地问题**(Symbol Grounding Problem, Harnad 1990):计算机里的符号没有与真实世界的对应,如何让符号有意义?LLM 通过大规模预训练部分解决了这个问题，它在文本里学到了"苹果"和红色的关联,虽然没看过真的苹果。
- **分布语义学**(Distributional Semantics, Firth 1957):"通过上下文了解一个词"(You shall know a word by the company it keeps)。LLM 是分布语义学的极致实现，它的词嵌入就是分布语义的数学化。
- **涌现能力理论**(Emergent Abilities, Wei et al. 2022):某些能力在模型规模小的时候不存在,规模大时突然出现。LLM 涌现出推理能力是规模 + 数据的自然结果。

LLM 给社会仿真带来的"人味",来源于它的符号接地(虽然不完美) + 分布语义(理解上下文)+ 涌现能力(复杂行为)。


### 7.1.1 深度补充:Harnad 之后的 LLM 进展

LLM 与"分布语义学 + 规模法则"的耦合,带来了符号接地问题的部分答案。具体细节:

- Harnad 1990 提出问题后,1990-2010 年是"分布式表征"搞 Hinton、Word2Vec 的阶段。词嵌入解决了"词语到语义级"的问题,但仍缺"语义到事件"的能力。
- **2014-2017 年(Seq2Seq、Transformer)** 把"序列到序列"打通,语义开始变成"流"。
- **2018-2020 年(GPT-2、BERT)** 让 LLM 能"读懂"复杂上下文,但仍经常出错。
- **2020-2023 年(GPT-3、ChatGPT、GPT-4)** 通过 RLHF + 规模法则(Chinchilla、Chinchilla Scaling Laws),涌现出推理、CoT 等"认知级"能力。
- **2024-2026 年(GPT-5、Claude 4、Grok 4、Qwen、DeepSeek)** 多模态 + 长上下文 + 智能体 工程,逼近符号接地的"完整答案"。

学生做仿真时,要意识到 LLM 不是"完美"地接地：它通过分布规律"伪接地"。这种伪接地足以应对大多数社会科学问题,但在需要"精确事实"的应用上仍可能幻觉。

仿真优化:在 prompt 里明确"这是仿真场景,所有事实基于一般常识,不是个人记忆"。这种 prompt 工程能减少幻觉率 50%+。
### 7.1.2　三个具体场景:规则系统 vs LLM 系统

社会仿真在 2023 年之前的"行为单调"问题,被 LLM 一举缓解。我们来看三个具体场景,对比规则系统和 LLM 系统。

场景一:收到朋友借钱信息

规则系统的反应:

```
IF intimacy > 0.5 AND cash > 5000:
    return "同意"
ELIF obligation > 0.7 AND cash > 1000:
    return "同意"
ELSE:
    return "拒绝"
```

LLM 系统的反应(同样输入):

```
"老张突然找我借 5000,我有点为难。他最近确实手头紧,但上次借
的还没还。借吧伤财,不借又怕伤感情。我想先问问他为什么急,
再决定要不要借。能拖几天最好拖几天。"
```

三个对比维度:

1. **行为丰富度**:规则系统输出"同意"或"拒绝",LLM 输出包含情绪、犹豫、策略、条件。
2. **真实性**:LLM 的反应像"真人在犹豫",规则系统的反应像"机器在判断"。
3. **可解释性**:规则系统的判断路径可以追,LLM 的判断路径在神经网络里。

> **教学要点**:LLM 改变了社会仿真,但没有替代规则系统。第 4 章的四象限分析仍然适用，日常行为用规则,关键决策用 LLM。

LLM 改变社会仿真有四个具体机制:

机制一:行为涌现。LLM 在大量对话数据上训练,本身已经隐含了"人在不同情境下的反应分布"。当我们用一个合适的人设 prompt 调用它,它的反应不再像"机器",而像"受过某种教育的某类人"。

机制二:意义建构。LLM 能处理"这件事对我意味着什么"这种问题，前面例子里"借吧伤财,不借又怕伤感情"是典型的意义建构,这是规则系统做不到的(2.3 节说"意义建构不可计算",LLM 逼近了它)。

机制三:复杂推理。LLM 能进行多步推理，"如果借,后果是……;如果不借,后果是……;综合权衡,我倾向于……"这是规则系统需要手工编码的复杂推理,LLM 自动完成。

机制四:语言生成。LLM 的输出是自然语言,可以直接被居民"说出"或"写下",这让"对话式仿真""采访式仿真"成为可能。

但 LLM 也有四个明确的局限:

**局限一:幻觉**(hallucination)。LLM 会编造事实，它说"我上周和老张吃过饭",但上周它根本不存在。这是仿真里最大的可信度问题,需要严格的解析校验。

局限二:训练偏见。LLM 的训练数据带偏见,主要是英语、北美、都市中产视角。仿真东亚、非洲、传统社区需要谨慎校正。

局限三:行为不稳定。同一 prompt、同一时刻,LLM 可能给出不同答案。这破坏了"可复现性"。

局限四:成本高。一次 LLM 调用比一次规则计算贵几个数量级。1000 个居民 × 24 小时 × 每小时几次决策 = 一万次 LLM 调用,成本可能上百元。

> **核心认识**:LLM 是仿真引擎的"升级",不是"替代"。读者需要把它当成"高级但昂贵的决策函数",在使用中权衡成本和真实感。

---

## 7.2　提示词工程:四段式

LLM 的决策质量,80% 取决于提示词(prompt)写得好不好。GAWorld 用的提示词模板经过长期迭代,总结为四段式:

```
[1] 身份(Identity):你是谁?
[2] 处境(Contention):你面对什么情况?
[3] 选项(Options):你能做什么?
[4] 格式(Format):你该怎么回答?
```

一个完整的提示词示例:

```
[1 身份]
你是林素,34 岁女性,绍兴柯桥的社区医生。本科毕业,已婚,有一个 5 岁的孩子。
你性格偏外向(N=2.1,E=2.5),社交活跃,做事有条理(C=3.1)。
当前月收入 18000 元,储蓄 12 万元,无车。丈夫是教师,孩子在上幼儿园。

[2 处境]
今天 2026-09-26,周六上午 9 点。你昨晚和朋友吃饭时收到一条消息:
"明天我们打算去杭州西湖一日游,我和老公两个孩子,要不要一起?"
发送者是你大学同学王萍,关系亲密度 0.7,你最近没怎么联系她。
你今天的天气是晴,温度 22℃,无风。

[3 选项]
- 接受邀请,明天去杭州
- 婉拒,说明最近忙
- 婉拒,但约改期
- 婉拒,不解释

[4 格式]
请按以下 JSON 输出你的决策:
{
    "decision": "接受"/"婉拒"/"婉拒并改期"/"婉拒不解释",
    "reasoning": "100 字以内的理由",
    "reply_message": "你要发给王萍的消息原文"
}
```

这段提示词做了几件关键事:

1. **身份具体化**:不只说"你是一个人",而是说"你是林素,34 岁,社区医生,外向性 2.5"。这让 LLM 在生成反应时有"具体的人"可参考。
2. **处境完整化**:不止"你收到邀请",还包括时间、天气、关系背景、近期互动史。这给 LLM 足够的决策信息。
3. **选项明确化**:不让 LLM 自由发挥,而是给出 4 个候选选项。这降低了"幻觉"概率。
4. **格式约束化**:强制 JSON 输出,让解析程序可以直接读。这避免了"自然语言返回难解析"的问题。

> **提示词调优经验**:改一个字段往往要重新测试。GAWorld 的提示词模板由一个 7 人的内容团队维护,每次改动都要跑 50+ 测试用例验证效果。

### 一个提示词的"最小 vs 最大"

最小提示词(适合快速实验):

```
你是林素,34 岁医生。收到朋友王萍的杭州一日游邀请。你决定怎么做?
```

最大提示词(适合生产环境):

```
你是林素,34 岁女性,绍兴柯桥的社区医生。本科毕业,已婚,有一个 5 岁的孩子。
你性格偏外向,社交活跃。收入 18000,储蓄 12 万。丈夫是教师,孩子上幼儿园。
今天是 2026-09-26 周六上午 9 点,昨晚收到大学同学王萍(亲密度 0.7,最近未联系)
的微信:"明天我们打算去杭州西湖一日游,我和老公两个孩子,要不要一起?"
天气晴,22℃。

请从以下选项中选择:
A. 接受 B. 婉拒 C. 婉拒并改期 D. 婉拒不解释
按 JSON 输出 {"decision": ..., "reasoning": ..., "reply_message": ...}
```

经验法则:最小提示词用于验证假设,最大提示词用于生产环境。读者做研究时,建议先写最小版验证"这件事仿真能不能做",再扩到最大版用于正式实验。

---

## 7.3　可靠性:温度、结构化输出、重试

LLM 决策不可靠,需要工程化处理。GAWorld 用四个机制:

**机制一:温度**(temperature)。LLM 的随机性控制。温度=0 给出最确定的答案,温度=1 给出最随机的答案。GAWorld 默认日常决策温度=0.3,采访决策温度=0(追求稳定),灾害反应温度=0.7(追求多样性)。

**机制二:结构化输出**(structured output)。强制 LLM 输出 JSON。OpenAI 的 function calling、Anthropic 的 tool use 都是这个机制。代码示例:

```python
# examples/llm_call.py
from openai import OpenAI
import json

client = OpenAI()

tools = [{
    "type": "function",
    "function": {
        "name": "make_decision",
        "description": "智能体决策函数",
        "parameters": {
            "type": "object",
            "properties": {
                "decision": {"type": "string", "enum": ["接受", "婉拒", "婉拒并改期"]},
                "reasoning": {"type": "string"},
                "reply_message": {"type": "string"}
            },
            "required": ["decision", "reasoning", "reply_message"]
        }
    }
}]

response = client.chat.completions.create(
    model="gpt-4",
    messages=[
        {"role": "system", "content": "你是林素,34 岁社区医生..."},
        {"role": "user", "content": "王萍邀请明天去杭州"}
    ],
    tools=tools,
    tool_choice={"type": "function", "function": {"name": "make_decision"}},
    temperature=0.3
)

# 解析结构化输出
decision = json.loads(response.choices[0].message.tool_calls[0].function.arguments)
print(decision)
# → {"decision": "婉拒并改期", "reasoning": "...", "reply_message": "..."}
```

**机制三:重试**(retry)。LLM 偶尔会返回格式不对的 JSON、给出"我无法回答"、或者其他异常。GAWorld 对每次调用最多重试 3 次,失败后用启发式回退(例如"如果 LLM 失败,默认接受,因为大部分情况下接受是合理选择")。

**机制四:解析校验**(validation)。即便 LLM 返回了 JSON,也要校验：决策是否在枚举里?reasoning 是否超过长度上限?reply_message 是否包含敏感词?GAWorld 的解析校验器有 20+ 条规则。

这四个机制让 LLM 决策从"魔法"变成"工程"，读者在自己的仿真里,至少要实现前两个(温度、结构化输出),否则结果会很乱。

---

## 7.4　LLM-as-judge 与裁判偏置

社会仿真里另一个常用模式是让 LLM 做裁判，比如采访结束后让 LLM 判断"这个回答是支持还是反对限行令"。这种用法便宜,但有明显偏置。

**裁判偏置**(judge bias)的四个常见来源:

来源一:位置偏置。LLM 倾向给"放在前面的"选项更高分。一个政策态度问卷,如果把"支持"放在选项第一位,LLM 评分时会偏向"支持",即使回答者本身是反对的。

来源二:长度偏置。LLM 倾向给"更长的"回答更高分。这对开放式采访很危险，受访者写得多,不一定意味着答得好。

来源三:权威偏置。LLM 倾向给"看起来更权威"的回答更高分。一个措辞职业化的回答,会得高分,即使内容空洞。

来源四:确认偏置。LLM 倾向给"和给定答案一致"的回答更高分。如果 prompt 里写"采访目的是了解居民支持率",LLM 评分时会偏向"支持",因为它在确认 prompt 的暗示。

代码示例:用 LLM 做裁判的一个简单实现。

```python
# examples/judge.py
from openai import OpenAI
client = OpenAI()

def judge_answer(question: str, answer: str) -> str:
    """LLM 裁判:判断回答是支持、反对、还是中立"""
    response = client.chat.completions.create(
        model="gpt-4",
        messages=[
            {"role": "system", "content": "你是一个中立的政策态度评估员。"},
            {"role": "user",
             "content": f"问题: {question}\n回答: {answer}\n"
                        f"请判断回答的态度是支持、反对、还是中立。"
                        f"只输出一个词:支持/反对/中立"}
        ],
        temperature=0,
    )
    return response.choices[0].message.content.strip()

print(judge_answer("你支持加征拥堵费吗?", "我觉得不行,会伤到中产"))
# → "反对"
```

### 应对裁判偏置的四个工程手段

手段一:多裁判投票。让 3 个 LLM(可以是不同模型或同模型不同 prompt)分别评分,少数服从多数。这能消除单一模型的随机偏置。

手段二:打乱顺序。如果 LLM 在评多个选项,随机化选项顺序。这能消除位置偏置。

手段三:提供参考样例。在 prompt 里给几个"标准答案—评分"对照,让 LLM 学习评分标准。这能减少确认偏置。

手段四:人类抽样校验。从 LLM 评分中抽 5%,让人工校验。这是最可靠的,但成本高。

GAWorld 的采访功能(`gaworld/interview/`)在评分时默认启用手段一(多裁判) + 手段三(参考样例)。第 14 章的群体采访案例会演示这套机制。

---

## 7.5　成本控制:路由、缓存、批处理、本地化

LLM 调用贵,大规模仿真必须控制成本。GAWorld 用四个手段:

**手段一:路由**(routing)。不同任务用不同模型。日常决策用便宜的小模型(gpt-4o-mini),采访分析用贵的强模型(gpt-4),灾害反应用中间模型。

```yaml
# config/llm_routing.yaml
tasks:
  daily_decision: gpt-4o-mini     # 便宜
  interview_analysis: gpt-4        # 强
  disaster_response: gpt-4o        # 中
```

**手段二:缓存**(caching)。同样的 prompt 多次出现时,缓存结果。但仿真里 prompt 几乎不会完全重复(状态、记忆在变),所以缓存命中率较低：通常 5–15%。

**手段三:批处理**(batching)。把多个智能体的决策请求合并成一次 LLM 调用。

```python
# 把 10 个智能体的决策合并
agents = [agent1, agent2, ..., agent10]
batch_prompt = "\n---\n".join([
    f"[{a.name}] {a.current_state}: 决定?"
    for a in agents
])
# 一次 LLM 调用返回 10 个决策
# → 大幅节省成本
```

**手段四:本地化**(local deployment)。用开源模型(Ollama、vLLM)在本地跑,边际成本为零。但本地模型的能力通常不如 GPT-4,行为真实性会下降。

> **成本现实**:一个 1000 人 × 30 天的中规模仿真,用 GPT-4 跑大约 1.5 万元;用 GPT-4o-mini 跑大约 1500 元;用本地 7B 模型跑大约 50 元(电费)。读者要根据自己的预算选择。

### 一个成本估算工作流

做仿真前,先估算成本:

1. 确定仿真规模:人数 × 天数 × 每 tick 决策数
2. 估算 LLM 调用总数
3. 估算单次调用 token 数(prompt + response)
4. 按模型定价计算总成本
5. 如果超预算,考虑:减少决策频次(每 4 小时决策一次)、简化 prompt(更短)、用便宜模型(小模型)

GAWorld 的 `--fast-forward` 和 `--sim-years` 都是为了压缩仿真规模、控制成本。

---

## 7.6　代码示例:一个最小 LLM 决策函数

把 7.1–7.5 节的内容整合起来,写一个"最小 LLM 决策函数"。这段代码没有真实调用 LLM(避免依赖),但展示了完整结构。

```python
# examples/mini_llm_decision.py
from dataclasses import dataclass
from typing import Optional
import json
import random

# 模拟 LLM 调用(没有真实 API)
def mock_llm_call(prompt: str, temperature: float = 0.3) -> dict:
    """模拟 LLM 返回。真实场景换成 OpenAI/Anthropic 调用"""
    decisions = ["接受", "婉拒并改期", "婉拒", "婉拒不解释"]
    reasonings = [
        "我本来就想去杭州走走,而且孩子也需要户外活动",
        "我最近在赶论文,但下周应该可以,改期更好",
        "今天太累了,周末想在家休息",
        "我和王萍好久没联系,不想太尴尬"
    ]
    return {
        "decision": random.choices(decisions, weights=[0.3, 0.4, 0.2, 0.1])[0],
        "reasoning": random.choice(reasonings),
        "reply_message": "我们改约下周末吧!",
        "_meta": {"temperature": temperature, "model": "mock"}
    }

@dataclass
class AgentForLLM:
    name: str
    age: int
    job: str
    personality: str
    cash: float
    intimacy_with_friend: float

def make_decision_with_llm(agent: AgentForLLM, situation: str,
                           options: list, temperature: float = 0.3) -> dict:
    """用 LLM 做决策的完整流程"""
    # 1. 构造提示词(四段式)
    identity = f"你是{agent.name},{agent.age}岁{agent.job}。" \
               f"性格:{agent.personality}。现金:{agent.cash}元。" \
               f"与邀请方亲密度:{agent.intimacy_with_friend:.2f}。"
    contention = f"情况:{situation}"
    option_str = "选项:" + " ".join([f"{chr(65+i)}. {o}" for i, o in enumerate(options)])
    format_str = '输出 JSON: {"decision": ..., "reasoning": "...", "reply_message": "..."}'

    prompt = f"{identity}\n{contention}\n{option_str}\n{format_str}"

    # 2. 调用 LLM
    response = mock_llm_call(prompt, temperature)

    # 3. 解析 + 校验
    assert response["decision"] in options, f"决策不在选项中: {response['decision']}"
    assert len(response["reasoning"]) < 200, "reasoning 太长"

    # 4. 重试机制(伪代码)
    # try:
    #     response = real_llm_call(prompt, temperature)
    # except:
    #     response = heuristic_fallback()
    #     log_warning("LLM 调用失败,使用启发式回退")

    return response

# 跑一个例子
agent = AgentForLLM("林素", 34, "社区医生",
                    personality="外向、社交活跃、做事有条理",
                    cash=12000,
                    intimacy_with_friend=0.7)
result = make_decision_with_llm(
    agent,
    situation="大学同学王萍邀请明天去杭州一日游",
    options=["接受", "婉拒", "婉拒并改期", "婉拒不解释"]
)
print(json.dumps(result, ensure_ascii=False, indent=2))
```

这段代码展示了 LLM 决策的完整流程:身份 + 处境 + 选项 + 格式 → LLM 调用 → 解析校验 → 输出决策。真实的 GAWorld 在这个流程上还加了多裁判投票、批处理、缓存、本地化路由等机制。## 7.8　思考题

1. **写一个最小提示词和一个最大提示词**,针对"今天要不要加班"这个决策。最小提示词 ≤ 50 字,最大提示词 ≥ 300 字。
2. 为限行令案例设计一个 LLM 决策函数:智能体是 35 岁上班族,需要决定明天是否开车上班。提示词怎么写?温度设多少?选项怎么列?
3. 设计一个 LLM-as-judge 的校验方案:评估 50 个居民对"加征拥堵费"的回答。用什么样的多裁判 + 参考样例 + 抽样比例?
4. (进阶)估算你自己的仿真项目成本:人数 × 天数 × 决策频次 × 单次成本。预算多少?用哪个模型?

---

## 7.9　延伸阅读

1. Park, J. S., et al. (2023). Generative Agents: Interactive Simulacra of Human Behavior. *arXiv:2304.03442*.：LLM 智能体的范式论文。
2. Wei, J., et al. (2022). Chain-of-Thought Prompting Elicits Reasoning in Large Language Models. *NeurIPS 2022*.，思维链提示词,让 LLM 做多步推理。
3. Brown, T. B., et al. (2020). Language Models are Few-Shot Learners. *NeurIPS 2020*.，GPT-3 的论文,讨论 few-shot prompting。
4. Zheng, L., et al. (2023). Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena. *NeurIPS 2023*.，LLM-as-judge 的偏置研究。
5. Kojima, T., et al. (2022). Large Language Models are Zero-Shot Reasoners. *NeurIPS 2022*.，零样本推理,提示词里加"让我们一步一步思考"。
6. GAWorld 工程文档:`gaworld/llm/providers.py`、`gaworld/cognition/realism.py`。
7. Bubeck, S., et al. (2023). Sparks of Artificial General Intelligence: Early Experiments with Large Language Models. *arXiv:2303.12712*.：GPT-4 的能力边界。
8. Anthropic 文档:Claude 的 tool use / function calling 规范。
9. OpenAI 文档:GPT-4o mini 的 cost optimization 指南。

---

> **本章教学注释**
>
> 这一章是技术层第四章,也是 GAWorld 最具特色的部分，LLM 路由是 GAWorld 的核心创新。如果读者在做仿真时遇到了"行为单调"问题,本章应该能提供解决思路。但要警惕:LLM 不是万能药,前面 4 章讲的规则系统、社会网络、经济机制仍然是仿真的"骨架",LLM 是"血肉"。
>
> 7.6 节的代码故意不依赖真实 LLM API,目的是让读者在没有 API key 时也能理解完整流程。读者在生产环境里,只需要把 `mock_llm_call` 替换成真实的 OpenAI/Anthropic 调用即可。
>
> 7.5 节的成本现实非常重要，读者在规划仿真项目时,必须先估算成本。第 8 章会讲仿真运行系统(时钟、并行、守恒),那是降低成本的另一条路径。下一章我们进入"运行系统"。
---

## 7.10 扩展:LLM 仿真引擎的深度优化

LLM 调用是社会仿真里最贵的部分。本节讨论深度优化策略。

### 7.10.1　模型路由的精细化

不同任务用不同模型,而不是所有都用 GPT-4:

```python
# examples/model_routing.py
ROUTING = {
    "daily_decision": {
        "model": "gpt-4o-mini",
        "rationale": "日常决策量大、容错率高"
    },
    "interview_analysis": {
        "model": "gpt-4",
        "rationale": "采访分析需要细致理解"
    },
    "disaster_response": {
        "model": "gpt-4o",
        "rationale": "灾害反应需要平衡真实感和稳定性"
    },
    "summary_generation": {
        "model": "gpt-4o-mini",
        "rationale": "总结任务对模型要求低"
    }
}
```


### 7.10.1 深度补充:模型路由的精细化

"模型路由"不是简单地"任务 → 模型"映射,而是综合考虑以下维度:

维度一:任务类型
- 日常行为(选早餐、去公园):用 gpt-4o-mini 或更便宜
- 关键决策(政策选择、危机响应):以鸿沟 GPT-5 / Claude Opus 4.5 等
- 创作类(写访谈提纲、生成情境):Claude Sonnet 4.5 / GPT-4o

维度二:输入长度
- 短输入(< 1K tokens):任何模型都 OK
- 中输入(1K-10K):Gemini 2.5 / Claude
- 长输入(10K+):Gemini 2.5 Pro / Claude Sonnet 4.5 + 1M 上下文

维度三:输出要求
- JSON 输出:Claude + 后处理
- 长文本:Claude Opus
- 多语言:DeepSeek / Qwen3

维度四:延迟
- 实时决策(< 500ms):轻量本地模型
- 批量决策(数秒):云端 API
- 离线分析(数小时):自建开源大模型

维度五:成本
- 预注册确定场景下,贵模型更划算(决策质量高)
- 实验性探索,便宜模型更划算(快速迭代)

学生做研究时,要建立"路由表":任务 → 模型 → 参数 → 缓存→ 重试。这是 LLM 仿真的核心工程能力。
### 7.10.2　批处理的极限优化

把多个请求合并为一次调用:

```python
# examples/batch_optimization.py
def batch_decide(agents: list, situation: str, options: list) -> dict:
    """批量决策:一次 LLM 调用返回所有 agent 的决策"""
    batch_prompt = "\n\n".join([
        f"Agent {i} ({a.name}): {a.state}\n请从 {options} 中选一个决策。"
        for i, a in enumerate(agents)
    ])
    response = call_llm(batch_prompt, n_expected=len(agents))
    return parse_batch_response(response, agents)
```


### 7.10.2 深度补充:批处理的极限优化

批处理(Batching)是把多个独立 LLM 请求合并成一个 batch API 调用,平均节省 40-70% 成本 + 提升 2-3 倍吞吐。

批处理的三种模式:

**模式一:静态批处理**(Static Batching)
- 积累 N 个请求,一起提交
- 适用:任务稳定,有预算缓冲
- 优化:用缓存优化 prompt 结构,保证 batch 有效

**模式二:动态批处理**(Dynamic Batching)
- 根据当前系统负载调整 batch size
- 适用:不确定负载场景
- 优化:用 OpenAI / Anthropic 的 batch 专用 API

**模式三:推测批处理**(Speculative Batching)
- 先用小模型预测,再用大模型决策关键问题
- 适用:决策质量差异大、但大部分简单
- 优化:小模型做大模型 80% 的工作,大模型只需处理 20% 复杂情况

极限优化技巧:
- 用 AsyncIO 实现真正的非阻塞 IO
- 用 semphore 限制并发数,避免限流
- 启用 prompt 缓存(Anthropic cache_control / OpenAI prompt cache)
- 用 SSE 流式响应,延迟 50% 参与开销

学生做研究时,要设计"批处理架构"，不是简单调用 API,而是构建"请求队列 + 调度器 + 缓存层 + 监控层"。
### 7.10.3　缓存的精细化

除了简单的 prompt 缓存,还可以:

```python
# examples/advanced_cache.py
import hashlib

def cache_key(prompt: str, model: str, temperature: float) -> str:
    """缓存键"""
    content = f"{model}|{temperature}|{prompt}"
    return hashlib.sha256(content.encode()).hexdigest()

def cached_llm_call(prompt: str, model: str, temperature: float) -> str:
    """带缓存的 LLM 调用"""
    key = cache_key(prompt, model, temperature)
    if key in CACHE:
        return CACHE[key]
    response = call_llm(prompt, model=model, temperature=temperature)
    CACHE[key] = response
    return response
```


### 7.10.3 深度补充:缓存的精细化

LLM 调用的成本主要来自"重复 prompt" + "类似决策"。缓存能减少重复。

**精选模式一:prompt 缓存**(Prompt Caching)
- 把重复部分(系统提示、示例)放在 prompt 头,API 缓存下来
- 适用:系统提示稳定 + 仅输入变量变化
- 优化:用 Anthropic cache_control 或 OpenAI prompt cache

**精选模式二:语义缓存**(Semantic Cache)
- 把 prompt 的 embedding 缓存下来,相似 prompt 复用结果
- 适用:决策模式重复 + 用户输入可能变化
- 优化:用 cosine similarity 决定是否复用缓存

**精选模式三:决策缓存**(Decision Cache)
- 把 LLM 决策结果按 (智能体ID, 输入) 缓存下来
- 适用:同一智能体多次相同情境
- 优化:用 LRU 缓存 + 状态预加载

**精选模式四:分层缓存**(Tiered Cache)
- L1:内存(最近)
- L2:本地磁盘(一天内)
- L3:远程数据库(一周内)
- 优化:用 Redis 或者 Postgres

学生做研究时,要权衡"缓存一致性 vs 成本":
- 一致性要求高:低缓存率
- 一致性要求低:高缓存率

仿真研究里,"中间场景"可接受高缓存率(决策质量 70% 即可),"关键场景"需要低缓存率。
### 7.10.4　异步与并行

多个 LLM 调用可以并行:

```python
# examples/async_llm.py
import asyncio

async def parallel_llm_calls(prompts: list) -> list:
    """异步并行 LLM 调用"""
    tasks = [call_llm_async(p) for p in prompts]
    return await asyncio.gather(*tasks)
```

并行能把 LLM 调用时间从 O(N) 降到 O(1)。

---

## 7.11 扩展:LLM 仿真的可信度建设

LLM 仿真的可信度需要系统建设。

### 7.11.1　多模型对照

不同 LLM 给出不同结果,但一致性高的部分可信:

```python
# examples/multi_model.py
def multi_model_consensus(prompt: str, models: list = ["gpt-4", "claude-3", "gemini-1.5"]) -> dict:
    """多模型对照"""
    results = {}
    for model in models:
        results[model] = call_llm(prompt, model=model)
    # 计算一致性
    common = intersection(*[set(r.split()) for r in results.values()])
    return {
        "results": results,
        "consistency": len(common) / max(len(r.split()) for r in results.values())
    }
```


### 7.11.1 深度补充:多模型对照

"多模型对照"是 LLM 仿真可信度的关键工程。

对照维度一:跨厂商
- GPT-5 vs Claude 4.5 vs Gemini 2.5 Pro
- 适用:验证决策是否依赖特定模型
- 决策"区间"跨厂商重合 → 结论稳健
- 决策"区间"差异大 → 需要谨慎或扩充

对照维度二:跨规模
- GPT-4 vs GPT-4o-mini vs GPT-5-nano
- 适用:验证决策是否需要贵模型
- 小模型决策质量够用 → 节省成本
- 小模型决策质量不足 → 必须贵模型

对照维度三:跨版本
- GPT-4-0613 vs GPT-4-1106 vs GPT-5
- 适用:验证决策是否依赖版本
- 论文发表时固定版本 → 可复现
- 决策随版本漂移 → 不确定性大

对照维度四:跨温度
- t=0 vs t=0.7 vs t=1.0
- 适用:验证决策稳定性
- 温度越低 → 决策越确定
- 温度越高 → 决策越多样

学生做研究时,至少跑 3 个模型对照(贵 + 便宜 + 不同厂商),报告决策"区间估计"而不是"点估计"：这是仿真可信度的硬要求。
### 7.11.2　一致性测试

同一 prompt 跑 10 次,看输出分布:

```python
# examples/consistency_test.py
def consistency_test(prompt: str, n_runs: int = 10) -> float:
    """一致性测试"""
    outputs = [call_llm(prompt, temperature=0) for _ in range(n_runs)]
    # 计算 pairwise similarity
    sims = []
    for i in range(n_runs):
        for j in range(i+1, n_runs):
            sims.append(string_similarity(outputs[i], outputs[j]))
    return sum(sims) / len(sims)
```

如果一致性 < 0.7,说明 LLM 输出不稳定,需要换模型或降低温度。


### 7.11.2 深度补充:一致性测试

LLM 决策的"一致性"是仿真可信度的基础。

测试一:同一 prompt 多次调用
- 用 temperature=0,跑 10 次
- 决策重合率 > 90% → 一致性好
- 决策重合率 < 70% → 一致性差,要调整

测试二:相似 prompt 不同措辞
- 用 "你借 5000 给朋友吗?" vs "你朋友找你借 5000,借吗?"
- 决策一致性 → 鲁棒性好
- 决策不一致 → 容易被 prompt 措辞误导

测试三:不同时间的同一 prompt
- 跨小时 / 跨天 调用同一 prompt
- 决策稳定 → 不受后台服务影响
- 决策漂移 → API 不稳定,需要补偿

测试四:同一情境不同 prompt
- 设定一个社会情境,用 3 个不同 prompt 询问
- 决策一致 → 模型有合理推理
- 决策不一致 → 模型被 prompt 误导

学生做研究时,要报告一致性测试的结果：这是仿真可信度的硬要求。
### 7.11.3　偏置检测

LLM 的偏置需要系统检测:

```python
# examples/bias_detection.py
def detect_position_bias(answers: list) -> float:
    """位置偏置检测"""
    first_support = sum(1 for a in answers if a["position"] == 0 and a["judgment"] == "support")
    last_support = sum(1 for a in answers if a["position"] == -1 and a["judgment"] == "support")
    return abs(first_support / sum(1 for a in answers if a["position"] == 0) -
               last_support / sum(1 for a in answers if a["position"] == -1))
```


### 7.11.3 深度补充:偏置检测

LLM 仿真可能继承训练数据的偏置。

偏置类型一:人口统计偏置
- LLM 对女性 / 男性 / 不同种族的决策不同
- 检测:对比同一情境不同性别 prompt
- 纠正:在 prompt 里强调公平

偏置类型二:文化偏置
- LLM 对西方主流文化 vs 东亚 / 非洲文化的理解不同
- 检测:对比同一情境不同文化背景 prompt
- 纠正:用本地化 prompt

偏置类型三:价值观偏置
- LLM 可能带"自由主义 / 保守主义"色彩
- 检测:对比政治 / 道德情境的不同表达
- 纠正:在 prompt 里明确"不要带价值倾向"

偏置类型四:时序偏置
- LLM 的训练数据有时间边界(2021 / 2023 / 2024)
- 对训练截止后的事件不掌握
- 检测:对比训练截止前后的事件
- 纠正:明确"数据截止于 XXXX 年 X 月"

学生做研究时,要主动检测偏置,并报告检测结果与纠正措施。
### 7.11.4　prompt 版本管理

LLM 仿真里 prompt 的微小变化可能导致结果差异巨大:

```python
# examples/prompt_versioning.py
PROMPT_VERSIONS = {
    "v1.0": "你是{agent_name},请决定...",
    "v1.1": "你是{agent_name},{age}岁,请决定...",
    "v2.0": "身份:{identity}\\n\\n处境:{situation}\\n\\n选项:{options}",
}

# 每次跑仿真都用同一个 prompt 版本
PROMPT_VERSION = "v2.0"
```

---

## 7.12 扩展:LLM 仿真的伦理与责任

LLM 仿真带来新的伦理问题,本节展开讨论。

### 7.12.1　幻觉的责任

LLM 可能编造事实:

- "我上周和老张吃饭"：但上周它不存在
- "我的家在绍兴"：但实际住址可能是杭州

应对:

- 在 prompt 里明确"这是仿真,不是真实"
- LLM 输出加事实校验
- 对编造的回答降权或过滤


### 7.12.1 深度补充:幻觉的责任分配

LLM 幻觉的责任不是单方面,是研究者 + 平台 + 用户的共同责任。

案例:2024 年医疗 LLM 误诊事故
- LLM 编造罕见病名,导致医生误诊
- 责任分配:
  - 医院 40%(未做事实校验)
  - LLM 厂商 30%(未做高风险预警)
  - 研究者 20%(未做充分测试)
  - 监管 10%(未制定 LLM 医疗使用规范)

仿真研究的责任:
- 不能把"LLM 说"当成"事实"
- 必须明示"这是模型生成,不是真实"
- 必须有事实校验机制
- 必须有失败兜底机制

学生做研究时,要写"幻觉处理 SOP":
- p 即生成结果与 prompt 冲突 → 拒绝
- p 即生成结果与真实数据库冲突 → 拒绝
- p 即生成结果与多模型对比冲突 → 重质 off + 重试

仿真研究的伦理底线:"不能把幻觉推给用户"。
### 7.12.2　训练偏见的责任

LLM 训练数据带有偏见:

- 地域(北美主导)
- 文化(西方主流)
- 价值观(自由主义)

应对:

- 在 prompt 里强调本地化背景
- 用文化特定的模型
- 明确说明"这是基于通用训练的输出,可能不完全符合本地情况"


### 7.12.2 深度补充:训练偏见的责任传递

训练偏置不是"LLM 的问题",而是"研究者的问题"。

责任传递机制:
- 训练数据有偏置(社会问题)
- LLM 学习偏置(技术问题)
- 研究者用 LLM 仿真(科研问题)
- 用户使用仿真结果(社会影响)

每一环都要主动识别偏置、报告偏置、纠正偏置。

仿真研究的纠正措施:
- **去偏置 prompt**:明确"避免训练偏见"
- **多模型对照**:跨厂商识别不一致模型
- **本地化校准**:用本地数据微调或校准
- **明示边界**:报告"这是 LLM 仿真,可能存在训练偏见"

仿真研究的伦理声明:
- 不用于歧视性决策
- 不用于关键政策
- 不替代真实数据研究
- 主动报告已知偏置

学生做研究时,要在论文里写"偏置检测报告",这是研究可信度的关键。
### 7.12.3　决策透明性

LLM 决策不可解释:

- 用户问"为什么这样决定",LLM 给不出真实理由
- 仿真结果可能被解读为"有理由",但实际上没有

应对:

- 在论文里明确"这是 LLM 决策,不是基于规则的推理"
- 提供 prompt 模板,让读者能复现
- 用多模型对照,提供决策的"区间估计"而不是"点估计"


### 7.12.3 深度补充:决策透明性的工程方案

LLM 决策透明性是一个难题,但有工程方案。

**方案一:Chain-of-Thought(CoT)**
- 在 prompt 里要求"先解释理由,再给决策"
- 适用:决策需要理由的研究
- 优化:把 CoT 作为决策的依据

方案二:决策树记录
- 把 LLM 输出解析为决策路径
- 适用:决策路径可追溯的研究
- 优化:用 Chain-of-Thought + JSON 结构化

方案三:反事实提问
- "如果你不这样做,会怎样?"
- "如果换个人,会怎样?"
- "如果换个情境,会怎样?"
- 适用:验证决策稳健性

方案四:多智能体对比
- 同情境下,用不同 LLM 提问
- 决策"集群"
- 适用:验证决策不是单一模型偏见

学生做研究时,要为 LLM 决策提供"可追溯的推理过程",而不是"神秘的黑箱决策"。
### 7.12.4　使用边界

LLM 仿真结论的使用边界:

- ✓ 用于学术研究和教育
- ✓ 用于预研和方向探索
- ✗ 不用于歧视性决策
- ✗ 不用于关键政策制定
- ✗ 不替代真实数据研究

---


### 7.12.4 深度补充:使用边界的明确化

LLM 仿真有明确的使用边界。

场景一:学术研究
- 预研、探索性研究、假设生成
- 不替代真实数据
- 论文里要明确"这是 LLM 仿真"

场景二:教育与培训
- 课堂概念学习、决策训练
- 不作为"真实仿真"
- 学生要明白"这是模型输出"

场景三:政策决策
- 仅作初步探索
- 不作为决策依据
- 需要真实数据 + 专家判断

场景四:商业应用
- 预研、可行性分析
- 不替代市场调研
- 需要真实用户数据

学生做研究时,要明确"我为什么用 LLM 仿真"，不是为了"省钱",而是为了"探索"。
## 7.13 扩展:LLM 仿真的未来方向

### 7.13.1　更大的上下文窗口

2026 年 LLM 上下文窗口已达到 1M+ token。这让仿真可以做更复杂的决策:

- 一次性输入整个城市的 1000 个 agent 状态
- 长时段记忆(过去 1 年的事件)
- 复杂的社会情境


### 7.13.1 深度补充:更长上下文的影响

1M+ token 上下文窗口,让仿真能做"全局决策"。

影响一:全局意识
- 一次性输入整个城市的 1000 个智能体状态
- 不再需要"局部决策 + 全局协调"
- 决策考虑"全城"信息

影响二:长期记忆
- 一次性输入过去 1 年的所有事件
- 不再需要"压缩记忆"
- 决策考虑"历史"信息

影响三:复杂情境
- 一次性输入经济、社会、文化、环境等多个维度
- 不再需要"简化情境"
- 决策考虑"复杂"情境

风险与限制:
- 长上下文 = 高 API 成本
- 长上下文 = 决策时间增加
- "中间丢失"(Lost in the Middle)仍存在
- 决策仍受 attention 机制限制

学生做研究时,要权衡"全局质量 vs 决策成本"。
### 7.13.2　多模态融合

多模态 LLM 让仿真能处理:

- 图像(街景、商品图)
- 音频(对话录音)
- 视频(监控画面)


### 7.13.2 深度补充:多模态融合的仿真应用

多模态 LLM 让仿真能"感知"和"生成"多种模态。

应用一:街景理解
- LLM 处理卫星图 / 街景图
- 仿真自动识别"城市结构"+"居民活动"
- 比纯文本仿真增加信息量

应用二:对话生成
- LLM 生成多轮对话
- 仿真能产生"自然语言访谈"

应用四:多模态决策
- LLM 同时处理文本 + 图像 + 音频
- 仿真能"看图思考"+"听声音决策"
- 更接近真实人类决策

应用五:多模态评估
- 用图像 + 文本评估 LLM 决策
- 避免"答案看起来对,图像看起来错"的偏置

技术限制:
- 多模态训练成本高
- 多模态决策的"可解释性"更差
- 多模态对齐仍是前沿
### 7.13.3　智能体-as-Tool

未来可能的方向:

- LLM 调用其他 LLM
- LLM 调用外部数据库
- LLM 调用物理设备(机器人)


### 7.13.3 深度补充:智能体-as-Tool 的具体模式

"智能体-as-Tool"是未来 LLM 仿真的核心模式。

模式一:LLM 调用其他 LLM
- 决策 LLM 调用分析 LLM 做意图分析
- 调用记忆 LLM 做长期记忆检索
- 调用评估 LLM 做决策质量评估

模式二:LLM 调用外部数据库
- 决策 LLM 调用真实数据(天气、人口、价格)
- 决策更贴近现实
- 减少幻觉

模式三:LLM 调用 API
- 决策 LLM 调用地图 API 决定去哪
- 决策 LLM 调用支付 API 决定买什么
- 决策更"行动"

模式四:LLM 调用物理设备
- 决策 LLM 控制机器人
- 决策 LLM 控制智能家居
- 仿真从"虚拟"扩展到"现实"

学生做研究时,要意识到:LMA-as-Tool 是未来 5 年的核心趋势,提前设计可扩展架构。
### 7.13.4　联邦学习 + 隐私

如果要做"基于真实数据的 LLM 训练":

- 联邦学习避免数据集中
- 差分隐私保护个体隐私
- 同态加密保护数据安全


### 7.13.4 深度补充:联邦学习的 LLM 训练

如果要做"基于真实数据的 LLM 训练",联邦学习是隐私保护的路径。

联邦学习的原理:
- 数据不集中,模型在本地训练
- 只交换模型参数,核心数据不离开原设备

仿真中的应用:
- 场景一:跨医院联合训练医疗仿真
  - 医院本地训练 → 模型上传 → 全局模型聚合 → 本地下载
  - 优势:患者数据不离开医院
- 场景二:跨城市联合训练城市仿真
  - 城市本地训练 → 模型上传 → 全局聚合 → 本地下载
  - 优势:城市数据不集中

联邦学习的限制:
- 通信成本高
- 训练时间长
- 模型质量低于集中训练

仿真研究的伦理底线:
- 不绕过用户同意用真实数据
- 用联邦学习保护隐私
- 用差分隐私加噪声
### 7.13.5　可解释 LLM

未来 LLM 可能自带"决策解释":

- 不只给决策,还给出"为什么"
- 类似思维链(Chain-of-Thought)
- 让用户能审计每个决策

---


### 7.13.5 深度补充:可解释 LLM 的研究方向

可解释 LLM 是仿真可信度的关键。

方向一:Attention 可视化
- 把 LLM 的 attention 权重可视化
- 展示"模型关注了哪些输入"
- 适用:验证决策依据

方向二:内部表征探测
- 用 linear probe 探测 LLM 内部表征
- 展示"模型知道什么"
- 适用:验证模型是否学到领域知识

方向三:决策路径提取
- 用 CoT + 后处理,提取决策路径
- 展示"模型如何推理"
- 适用:提供决策依据

方向四:反事实解释
- 输入微扰,看决策变化
- 展示"什么因素影响决策"
- 适用:理解决策边界

方向五:模型简化
- 用 LLM-as-judge + rule-based 检查
- 把 LLM 决策近似为规则
- 适用:提供可解释性

学生做研究时,要为 LLM 仿真提供"可解释性"。
## 7.16 扩展:LLM 仿真的成本控制深度

### 7.16.1　成本模型

LLM 仿真的成本由四个因素决定:

```
总成本 = 调用次数 × 单次成本
     = (人口 × 天数 × 决策频次) × (tokens × 单价)
```

降低成本的路径:

- 减少调用次数(快进、长时段)
- 减少决策频次(每 4 小时决策一次)
- 减少 token 数(简化 prompt)
- 降低单价(用便宜模型)


### 7.16.1 深度补充:成本模型的细致化

LLM 仿真的成本需要细致化建模。

成本组成:
- API 调用成本(主要)
- 缓存成本(可选)
- 存储成本(可忽略)
- 计算成本(可忽略)
- 工程成本(主要,看团队规模)

**成本结构**(以 GPT-4 为例):
- input: $10/1M tokens
- output: $30/1M tokens
- 1 次调用 ≈ $0.01-0.05(取决于长度)
- 1000 智能体 × 24 小时 × 每小时 10 决策 = 240K 调用/天
- 成本 ≈ $2.4K-12K/天

成本优化层级:
- 优化 1:换更便宜模型(节省 50%+)
- 优化 2:prompt 压缩(节省 30%+)
- 优化 3:批量调用(节省 40%+)
- 优化 4:缓存(节省 50%+)
- 优化 5:本地化(节省 90%+,但要承担硬件成本)

学生做研究时,要明确"我能承受多少成本",反推"研究规模"。
### 7.16.2　预算管理

建议的预算分配:

| 项目 | 预算占比 |
|---|---|
| 预实验 | 10% |
| 正式实验 | 70% |
| 鲁棒性检验 | 10% |
| 备份实验 | 10% |


### 7.16.2 深度补充:预算管理的具体做法

预算预算是 LLM 仿真的核心约束。

预算阶段:
- 阶段 1:探索(便宜模型 + 高缓存)
- 阶段 2:验证(混合模型 + 中缓存)
- 阶段 3:生产(优质模型 + 低缓存)
- 阶段 4:报告(贵模型 + 决策可追溯)

预算分配:
- 探索期:30%
- 验证期:50%
- 生产期:15%
- 报告期:5%

预算警戒线:
- 警戒线 1:预算 50%,停止非核心实验
- 警戒线 2:预算 80%,停止所有实验
- 警戒线 3:预算 100%,暂停项目

预算的伦理:
- 不为了节省成本而降低质量
- 不为了质量而忽略成本
- 平衡是关键
### 7.16.3　成本的边际效用

```python
def cost_marginal_utility(current_samples, total_samples):
    """成本的边际效用"""
    # 假设边际效用递减
    return 1 / (1 + current_samples / total_samples)
```


### 7.16.3 深度补充:成本的边际效用

LLM 仿真的成本边际效用是递减的。

典型曲线:
- 预算 0-10%:验证获得高质量答案(50% 提升)
- 预算 10-30%:验证获得 80% 高质量(20% 提升)
- 预算 30-50%:验证获得 90% 高质量(10% 提升)
- 预算 50-100%:验证获得 95% 高质量(5% 提升)
- 预算 > 100%:边际效用近零**

边际递减的原因:
- 模型质量随预算提升趋近上限
- 决策质量提升需要"质变"(换架构),不是"量变"(加预算)
- 边际预算带来的决策改善,不如"少决策"的效果

边际最优:
- 不追求"最高质量"模型
- 不追求"最高仿真"能力
- 追求"足够的质量 + 足够的仿真能力"

学生做研究时,要确定"边际预算",不要追求"理论最优"。
### 7.16.4　成本监控

```python
def monitor_cost(run_id):
    """监控成本"""
    total_calls = count_calls(run_id)
    total_cost = calculate_cost(run_id)
    return {
        "total_calls": total_calls,
        "total_cost": total_cost,
        "cost_per_call": total_cost / total_calls if total_calls else 0
    }
```

---


### 7.16.4 深度补充:成本监控的实时化

LLM 仿真的成本监控需要实时化。

监控指标:
- 每小时成本
- 每千调用成本
- 每智能体成本
- 每决策成本
- 每 prompt 类型成本

监控工具:
- OpenAI / Anthropic 自带 dashboard
- LangSmith / Helicone(LLM 观测)
- 自建监控(Python + Prometheus)

报警阈值:
- 单小时超预算 50%:警告
- 单日超预算 30%:警告
- 笔记本超预算 20%:暂停

成本优化机会:
- 高频低效 prompt:重写
- 低频高效 prompt:保留
- 高频高效 prompt:加缓存
- 低频低效 prompt:删除

学生做研究时,要建立"成本 dashboard",实时可视化成本结构。
## 7.17 扩展:LLM 决策的稳定性测试

### 7.17.1　同一 prompt 的稳定性

```python
def stability_test(prompt: str, n_runs: int = 10) -> dict:
    """同一 prompt 的稳定性"""
    outputs = [call_llm(prompt, temperature=0) for _ in range(n_runs)]
    # 决策分布
    decisions = [parse_decision(o) for o in outputs]
    counter = Counter(decisions)
    return {
        "consistency": max(counter.values()) / n_runs,
        "distribution": dict(counter)
    }
```


### 7.17.1 深度补充:同一 prompt 的稳定性测试方法

LLM 决策的稳定性测试需要细致方法。

方法一:同一 query 的多次调用
- t=0,跑 10 次
- 决策重合率 > 90% → 一致性好
- 决策重合率 < 70% → 一致性差

方法二:不同 seed 的多次调用
- t=0,seed=1-10,各跑 1 次
- 决策重合率 > 80% → 一致性好
- 决策重合率 < 60% → 一致性差

方法三:不同 prompt 格式
- 同一问题用不同 prompt 表述
- 决策重合率 > 75% → 一致性好
- 决策重合率 < 50% → 一致性差

方法四:不同输入长度
- 同一情境的不同详细程度
- 决策重合率 > 70% → 一致性好
- 决策重合率 < 50% → 一致性差

学生做研究时,要明确"稳定性阈值",建议:
- 同一 prompt 重合率 > 85%
- 不同 prompt 重合率 > 70%
- 不同输入长度重合率 > 65%

不达标时的调整:
- 提高温度(降低多样性)
- 固定随机种子
- 增加决策理由要求
### 7.17.2　不同 prompt 的稳定性

```python
def prompt_stability(agent, n_variants: int = 10) -> dict:
    """不同 prompt 版本的稳定性"""
    variants = generate_prompt_variants(agent, n_variants)
    outputs = [call_llm(v) for v in variants]
    return analyze_consistency(outputs)
```


### 7.17.2 深度补充:不同 prompt 的稳定性

不同 prompt 措辞应产生一致决策。

测试设计:
- 同一个研究问题,准备 5 种不同措辞
- 每个措辞跑 5 次
- 计算决策重合率

一致性等级:
- > 90%:非常稳健
- 80-90%:稳健
- 70-80%:一般
- < 70%:不稳健,需重写 prompt

常见不稳定原因:
- prompt 含隐含倾向(如"假设你是医生")
- prompt 含未说清的背景
- prompt 长度不一致
- prompt 结构不一致

调整策略:
- 明确 prompt 结构:身份 + 情境 + 任务 + 输出格式
- 明确边界:不要添加隐含信息
- 测试多种 prompt 版本
- 记录 prompt 的"决策边界"
### 7.17.3　不同时间的稳定性

```python
def temporal_stability(agent, n_runs: int = 10) -> dict:
    """不同时间的稳定性"""
    outputs = [call_llm(build_prompt(agent)) for _ in range(n_runs)]
    return analyze_consistency(outputs)
```


### 7.17.3 深度补充:不同时间的稳定性

LLM 决策在不同时间可能不同(API 不稳定)。

测试设计:
- 同一 prompt 在跨小时、跨天、跨周调用
- 记录决策结果
- 计算决策重合率

稳定性等级:
- 跨小时 > 95%:稳定
- 跨天 > 90%:稳定
- 跨周 > 80%:基本稳定

不稳定的常见原因:
- API 后端服务升级
- 模型版本变化
- 服务商维护
- 流量高峰

应对策略:
- 固定模型版本
- 固定 API 端点
- 用 LLM 缓存(如 GPT cache_control)
- 定期重新校准
### 7.17.4　稳定性的改进

如果稳定性不够:

- 降低温度(0)
- 使用结构化输出
- 多裁判投票
- 选择更稳定的模型

---


### 7.17.4 深度补充:稳定性的改进

提升 LLM 决策稳定性的工程方案。

方案一:降低温度
- temperature=0 → 几乎确定
- temperature=0.3 → 适度多样
- 适用:温度 > 0.5 时决策漂移大

方案二:固定随机种子
- 不所有 API 都支持
- 用 OpenAI 的 seed 参数
- 适用:同一 prompt 重跑

方案三:多数投票
- 跑 N 次,取多数决策
- 适用:决策可量化
- 优化:N ≥ 5

方案四:决策标准化
- 把决策映射到预设类别
- 用后处理把 LLM 输出标准化
- 适用:决策类别有限

方案五:多模型集成
- 用多个 LLM,集成
- 与 LLM-as-judge 结合
- 适用:决策质量要求高

学生做研究时,要为关键决策提供"稳定性保障"。
## 7.18　本章小结(最终扩展版)

- LLM 在城市、经济、社会、政策仿真中都有广泛应用。
- 成本控制深度:成本模型、预算管理、边际效用、监控。
- 稳定性测试:同一 prompt、不同 prompt、不同时间。
- 稳定性改进:温度、结构化、多裁判、模型选择。


---

## 7.19 扩展:LLM 仿真的未来趋势

### 7.19.1　更大的模型

未来 LLM 会更大:

- 参数规模:从千亿到万亿
- 训练数据:从 TB 到 PB
- 能力:从语言到多模态


### 7.19.1 深度补充:更大模型的未来展望

LLM 的模型规模仍在扩大,但收益递减。

典型规模演化:
- GPT-2:1.5B 参数
- GPT-3:175B 参数
- GPT-4:未公开(估计 1.8T+)
- GPT-5:未公开(估计 5T+)

规模 vs 收益:
- 1B→10B:能力大幅提升(从"玩具"到"实用")
- 10B→100B:能力提升(从"工具"到"助理")
- 100B→1T+:能力提升(从"助理"到"专家")
- 1T+:收益递减

为什么还要更大:
- 多任务能力
- 推理能力
- 多语言能力
- 长上下文能力
- 多模态能力

仿真研究的含义:
- 选择"合适"模型,不是"最大"模型
- 决策质量优先于决策规模
- 边际成本 vs 边际收益
### 7.19.2　更便宜的成本

未来 LLM 调用会更便宜:

- 模型蒸馏
- 边缘部署
- 共享缓存


### 7.19.2 深度补充:更便宜成本的未来展望

LLM 的成本正在持续下降。

成本趋势(2020-2026):
- GPT-3 2020:0.06 / 1K to 训练成本下降(算法改进)
- 推理成本下降(芯片)
- 商业模式变化(订阅模式)

仿真研究的含义:
- 成本不再是限制
- 大规模长期仿真可能
- LLM 与传统仿真竞争
### 7.19.3　更好的可控性

未来 LLM 更可控:

- 可解释输出
- 行为约束
- 价值对齐


### 7.19.3 深度补充:更好的可控性

LLM 的可控性是未来重点。

现状:
- LLM 输出不稳定
- LLM 决策难追溯
- LLM 容易越狱

未来可控性方向:
- Constitutional AI(Anthropic)
- RLHF 改进
- 解释性增强
- 安全对齐
- 多智能体监督

仿真研究的含义:
- LLM 决策更稳定
- LLM 决策更可解释
- LLM 决策更易控制
### 7.19.4　更广泛的应用

LLM 仿真会更广泛:

- 政策评估
- 教育培训
- 城市规划
- 应急管理

---


### 7.19.4 深度补充:更广泛的应用

LLM 的应用领域持续扩大。

应用领域:
- 教育:个性化学习
- 法律:案例分析
- 医疗:辅助诊断
- 金融:风险评估
- 科研:假设生成
- 政策:方案对比

仿真研究的含义:
- 仿真应用范围扩大
- 跨学科仿真成为可能
- 政策仿真进入主流
## 7.20 扩展:LLM 仿真的社会影响

### 7.20.1　让非专家使用仿真

LLM 降低仿真的使用门槛:

- 自然语言描述研究问题
- 自动生成仿真配置
- 自动分析结果


### 7.20.1 深度补充:让非专家使用仿真

LLM 让非专家也能使用仿真。

当前:
- 仿真需要编程能力
- 仿真需要统计知识
- 仿真需要领域知识

LLM 改变:
- 用自然语言描述仿真需求
- LLM 生成仿真代码
- LLM 解释仿真输出
- 非专家可做仿真

风险:
实验设计
- 自动化结果分析


### 7.20.2 深度补充:加速科学发现

LLM 在加速科学发现上已有突破。

应用:
- 假设生成(Lu et al. 2024, Science)
- 文献总结(Taylor et al. 2024)
- 实验设计(Krenn et al. 2024)
- 数据分析(Rotemberg et al. 2024)

仿真研究的价值:
- 加速"理论生成"新问题
- 加速"模型构建"新方法
- 加速"实验设计"新流程
### 7.20.3　改变科研文化

LLM 仿真可能改变科研文化:

- 从单兵作战到人机协作
- 从单学科到跨学科
- 从封闭到开放


### 7.20.3 深度补充:改变科研文化

LLM 改变科研文化。

变化一:协作方式
- 跨学科协作更易
- 远程协作更易
- LLM 作为协作伙伴

变化二:发表方式
- 预印本文化普及
- 开放获取普及
- LLM 作为审稿助手

变化三:研究方向
- LLM 工具开发成为新方向
- LLM 应用研究成为新方向
- LLM 伦理研究成为新方向
### 7.20.4　潜在风险

LLM 仿真的潜在风险:

- 决策过度依赖仿真
- 仿真结论被误用
- 数据隐私问题

---


### 7.20.4 深度补充:潜在风险

LLM 在社会仿真中的潜在风险。

风险一:决策放大
- LLM 决策可能放大社会偏见
- 影响政策与决策
- 加剧社会不平等

风险二:被滥用的可能
- 政治宣传
- 商业欺诈
- 学术造假

风险三:信任危机
- LLM 决策被过度信任
- 错误决策未被识别
- 一旦出错,引发信任危机

应对:
- 研究伦理委员会审查
- 仿真结果明示边界
- **多模型对照**
- 决策可追溯
## 7.21　本章小结(最终扩展版)

- LLM 仿真的未来趋势:更大模型、更便宜成本、更好可控、更广泛应用。
- 社会影响:让非专家使用、加速发现、改变文化、潜在风险。
- LLM 仿真是社会仿真方法论的重大变革,持续演化。


---

## 7.22 扩展:LLM 仿真的工程优化

### 7.22.1　批处理优化

LLM 调用的批处理:

- 一次调用多个请求
- 减少 API 调用次数
- 提升吞吐量


### 7.22.1 深度补充:批处理优化的高级技巧

批处理的高级优化技巧。

技巧一:分层批处理
- 不同类型 prompt 用不同 batch
- 适用:不同类型任务
- 优化:统一 API 端点

技巧二:动态批处理大小
- 根据系统负载调整 batch size
- 适用:负载不稳定场景
- 优化:用 Adaptive Prefetch

技巧三:批处理优化器
- 用专用 batch optimizer
- 适用:复杂批处理
- 优化:用 NVIDIA TensorRT-LLM

技巧四:异步批处理
- 异步提交批处理
- 适用:实时决策
- 优化:用 Celery / Ray
### 7.22.2　缓存优化

LLM 调用的缓存:

- 基于 prompt hash
- 基于相似度
- 基于语义


### 7.22.2 深度补充:缓存优化的高级技巧

缓存的高级优化技巧。

技巧一:多级缓存
- L1:内存(微秒)
- L2:本地磁盘(毫秒)
- L3:远程数据库(秒)
- 适用:多级延迟

技巧二:预加载
- 预测未来 prompt,提前缓存
- 适用:可预测模式
- 优化:用 ML 预测

技巧三:失效控制
- LLM 模型升级,自动失效缓存
- 适用:模型频繁升级
- 优化:版本号关联

技巧四:缓存压缩
- 压缩缓存内容
- 适用:大量缓存
- 优化:用 LZ4 / Zstandard
### 7.22.3　路由优化

LLM 调用的路由:

- 不同任务用不同模型动态路由
- 适用:负载不稳定

技巧四:多目标路由
- 同时考虑成本 + 质量 + 延迟
- 适用:多目标优化

技巧五:路由缓存
- 缓存路由决策
- 适用:决策可复用
### 7.22.4　并行优化

LLM 调用的并行:

- 多线程
- 多进程
- 异步 IO

---


### 7.22.4 深度补充:并行优化的高级技巧

并行的高级优化技巧。

技巧一:多线程
- 用 AsyncIO 实现真异步
- 适用:IO 密集任务

技巧二:多进程
- 用 multiprocessing 实现真并行
- 适用:CPU 密集任务

技巧三:分布式
- 用 Ray / Dask 实现分布式
- 适用:大规模任务

技巧四:GPU 加速
- 用 vLLM / TGI 实现 GPU 加速
- 适用:大模型推理
## 7.23 扩展:LLM 仿真的应用前沿

### 7.23.1　政策仿真

LLM 在政策仿真的应用:

- 居民态度预测
- 政策接受度评估
- 反对意见预测


### 7.23.1 深度补充:政策仿真的前沿应用

LLM 在政策仿真的前沿应用。

前沿一:实时政策反馈
- 政策实施时,实时仿真居民反应
- 适用:政策微调

前沿二:跨地区政策对比
- 同一政策在不同地区的反应对比
- 适用:政策移植

前沿三:多政策组合效应
- 多政策的相互抵消或增强
- 适用:政策组合

前沿四:长期政策演化
- 政策的长期演化(5-10 年)
- 适用:长期政策规划
### 7.23.2　市场仿真

LLM 在市场仿真的应用:

- 消费者行为预测
- 营销活动效果
- 品牌偏好


### 7.23.2 深度补充:市场仿真的前沿应用

LLM 在市场仿真的前沿应用。

前沿一:消费者行为预测
- 预测消费者对产品的反应
- 适用:产品决策

**前沿二:竞争对3　舆情仿真

LLM 在舆情仿真的应用:

- 舆论传播预测
- 群体情绪分析
- 谣言识别


### 7.23.3 深度补充:舆情仿真的前沿应用

LLM 在舆情仿真的前沿应用。

前沿一:危机舆情演化
- 危机事件下的舆情演化
- 适用:危机管理

前沿二:虚假信息传播
- 仿真虚假信息如何传播
- 适用:反虚假信息

前沿三:群体极化
- 仿真群体极化的形成
- 适用:社会治理

前沿四:舆论反操控
- 仿真如何干预舆论
- 适用:政策决策
### 7.23.4　教育仿真

LLM 在教育仿真的应用:

- 学生行为预测
- 学习效果评估
- 个性化教学

---


### 7.23.4 深度补充:教育仿真的前沿应用

LLM 在教育仿真的前沿应用。

前沿一:个性化学习路径
- 为每个学生设计学习路径
- 适用:在线教育

前沿二:教师培训
- 仿真课堂情境,培训教师
- 适用:教师教育

前沿三:教育政策评估
- 评估教育改革的效果
- 适用:教育政策

前沿四:学习困难诊断
- 仿真学生困难,辅助教师
- 适用:特殊教育
## 7.24　本章小结(最终扩展版)

- LLM 仿真的工程优化:批处理、缓存、路由、并行。
- LLM 仿真的应用前沿:政策、市场、舆情、教育。
- LLM 仿真在多个领域都有重要应用价值。


---

## 7.25　本章尾声

经过本章,读者应该已经具备:

- LLM 在社会仿真中的角色理解
- 提示词工程的实操能力
- LLM 决策的可靠性保障
- LLM-as-judge 的应用与偏置应对
- 成本控制的工程实践
- 多领域应用的能力
- 未来趋势的把握

最后,祝读者用好 LLM,做出真实感更强的仿真。

