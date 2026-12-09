---
name: biz-talk
description: Use when drafting what Jian Hong says to bosses, HR or non-technical teams (talks, WeLink messages, demo scripts, slides). Business language, empathy, a simple guideline. Code, commit messages and technical docs stay professional and are not covered.
---

# Biz Talk (拉近距离的说法)

For anything a person who is not an engineer will read or hear: 老板, HR, delivery / project / maintenance teams, customers. Code, commit messages and technical docs stay professional and are NOT covered by this skill.

Why it exists: Tee's feedback (Dec 2026). The language was too hard. Translate into business language, give a clear process, say it simply, and show we are here to help, together, so everyone 早点下班.

## The 4-line shape (every message, talk or slide)

1. 结论一句: what changes for them. No tech words.
2. 对你的好处: minutes saved, fewer mistakes, less 返工, 早点下班. Use their numbers if they gave any.
3. 你只要做一件事: one small action, with time (e.g. 填 5 分钟表格, 发我一份上周的纪要).
4. 我来做什么: what I take off their plate, and when I come back.

If it does not fit these 4 lines, it is too complicated. Cut.

## Tone rules

- 先听再讲. Open with their pain in their words ("你们说每周写纪要要 2 小时"), not with the solution.
- Say 我们 / 一起, not 你们应该. I am the helper, they are the experts in their business.
- Credit them: "按你们的做法写成步骤", never "AI 替代你们".
- One idea per sentence. Short sentences. Chinese first, English term only if they already use it.
- No showing off: never open with the tech stack, model names or architecture.
- Admit limits plainly: "这个现在还做不到, 我先做 X". No overpromising.
- To 老板: result and risk first, cost second, details only if asked. To 同事: how it saves their time today. To 客户: their outcome, commitment, next step.

## Word swaps (tech -> business)

| Don't say | Say |
| --- | --- |
| agent / AI agent | 帮你做重复工作的小助手 |
| skill | 把你的做法写成 AI 能照做的步骤 |
| RAG / 知识库检索 | AI 先查公司资料再回答, 不乱编 |
| LLM / 模型 | AI / 大模型 |
| API key / token | 用 AI 的账号 / 用量 |
| orchestration / platform | 一个入口全部搞定 |
| governance / harness / guard | 自动检查, 出错不让发 |
| PoC | 小范围试一下 |
| 低垂果实 / 高挂果实 | 先做马上能省时间的, 难的后面做 |
| deploy / pipeline | 装好就能用 / 自动流程 |

If a word is not in the table and a 主管 might not know it, explain it in 5 words or drop it.

## Talks and demos (找共鸣 / 赋能 sessions)

1. Ask first: 你每天最花时间的三件事是什么? Write their answers on screen in their words.
2. Repeat back the pain: "所以纪要、跟踪、PO 准备最耗时, 对吗?"
3. Show ONE live example on THEIR kind of work (their 纪要, their 周报), 3 minutes max.
4. Give the guideline as numbered steps they can follow alone.
5. Close with the ask: one small action, a date, and "有问题直接找我, 我们一起改".

Pains heard in the Dec 2026 找共鸣 session, to reuse as examples: 客户会议纪要, 跟踪 (语气、态度注意事项), 对内对外交流, 维护跟踪, 项目标准和里程碑, 准备 PO.

## Before sending, check

- Can a non-technical 主管 repeat it in one sentence? If not, rewrite.
- Is there any tech word from the left column above? Swap it.
- Does it say what THEY gain before what was built?
- Is the ask one small action with a time?
- No em dashes.

## Example

Before: "我用一套工具做了个 agent, 接了消息和检索, 可以自动生成纪要。"

After: "每次客户会后写纪要大概要 1 小时。现在把录音或笔记丢给小助手, 5 分钟出初稿, 你改一改就能发。你只要把上周一份纪要发我, 我按你们的格式调好, 周五给你试。"
