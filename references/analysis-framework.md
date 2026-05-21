# XHS Image-Note Analysis Framework

Use this reference when judging Xiaohongshu image-notes after evidence is collected.

## Evidence Boundary

**Facts** (recorded as collected, never inferred):
- source workbook metrics: `CTR`, `CPC`, `JD CPUV T7`, `JD UV% T7`, `JD CPUV 累计`, `JD UV% 累计`, `TM CPUV T7`, `TM UV% T7`, `TM CPUV 累计`, `TM UV% 累计`, `消费`, `消费%`
- `note_id`, `xsec_token` extracted from URL
- parsed `title`, `desc`, `image_list[]`, `note_type`, `tag_list[]`, `user.nickname`, `time` from `agent-reach` MCP response
- downloaded image files under `images/<note_id>/<idx>.jpg`
- contact sheet under `contact_sheets/<note_id>.jpg`
- collection status: `ok` / `mcp_offline` / `auth_required` / `not_found` / `parse_error`

**Analysis** (clearly labeled as inference):
- 4-quadrant classification per platform
- 正文结构顺序 tag
- FTE position tag
- CTA position tag
- 证据特征 tags
- reusable formula and brand action

Never present title-only or cover-only guesses as image-note analysis. If MCP collection fails, mark the row with the explicit failure status and continue. Failure rows do not appear in `双优素材` rankings.

## Metric Quadrants (per platform)

Score JD and TM independently. Do not merge unless the user explicitly asks.

| CTR | Backend UV% | Quadrant | Default action |
|---|---|---|---|
| ≥ median | ≥ median | `双优素材` | Extract formulas; record what NOT to change |
| ≥ median | < median | `点击陷阱` | Strengthen body / inner images / evidence |
| < median | ≥ median | `精准潜力` | Strengthen cover / title hook |
| < median | < median | `低效高危` | Rebuild concept or stop loss |

**Thresholds**:
- Default: sample medians within the same `内容分类`. Fall back to overall sample median if a cell has < 5 rows.
- Override: `--benchmarks /path/to/benchmarks.json` with shape `{"CTR": 0.06, "JD_UV%_T7": 0.04, "TM_UV%_T7": 0.04}`.

**Backend priority** for SK-II / FTE: CPUV first, CPC second, stable spend third. This matches `xhs-ad-analyst` Mode B priority.

**Sample-size guard**: When a 内容分类 × 痛点场景 × 封面 cell has fewer than 3 rows, mark its conclusion as `样本不足 待观察` and skip aggressive recommendations.

## Three-Layer Attribution

Every diagnosed row must cover all three layers, even briefly.

### 1) 视觉层 (封面 + 首图 + 标题)
- Is the composition focused (single subject, clear hierarchy)?
- Does the cover压字 state a pain point, result, or benefit directly?
- Does the title contain suspense, contrast, warning, experience, or scene?
- Does the first image feel native to Xiaohongshu rather than a hard ad / brand poster?

### 2) 内容层 (正文 + 内图序列)
- Does the opening hit a pain point or scene immediately?
- Does the structure follow one of the four reusable orders below?
- Does the content provide real usage, detail proof, before/after, ingredient or effect understanding?
- Does the ending have a clear action prompt (CTA)?
- Does the image sequence build use case → comparison → routine → lifestyle proof?

### 3) 用户心理层
Judge the dominant motivation:
- 进一步了解产品
- 收藏待用
- 购买 / 进店
- 节日送礼
- 自我提升 / 自我犒赏 / 身份表达

## Reusable Structure Patterns (used for `正文结构顺序`)

Tag each post with at most one of these structure tags. If none fits, use `其他` and write a free-form note.

| Tag | Sequence | Strong fit |
|---|---|---|
| `问题→方案→证据→产品` | pain point → solution framework → evidence → product as the answer | 科普 / 测评 / 干皮精华怎么选 |
| `场景→痛点→产品→效果` | life scene → skin state risk → product step → before/after | 出差 / 旅行 / 拍照场景 |
| `合集→对比→推荐→种草` | category roundup → cross-product comparison → pick → why | 精华合集 / 30+ 抗老 |
| `故事→转折→产品→记录` | personal story → emotional turn → product as anchor → ongoing journal | KOL 真人长线种草 |
| `教程→步骤→产品→收尾` | tutorial framing → step-by-step → product in step N → conclusion | 早晚护肤步骤 |

Detection rules (v1 keyword-driven):
- `问题→...`: title or first 3 lines contain `怎么选 / 怎么办 / 不知道 / 踩坑 / 选不对 / 别再 / 千万`
- `场景→...`: title or first 3 lines contain `出差 / 旅行 / 通勤 / 拍照 / 早八 / 熬夜 / 度假 / 户外`
- `合集→...`: title or first 3 lines contain `合集 / N 款 / 推荐 / 测评 / 横评 / 一篇看完`
- `故事→...`: 前3行 contains first-person narration markers (`我 / 我的 / 这几年 / 后来 / 直到`) and 正文总行数 ≥ 8
- `教程→...`: 前3行 contains `step / 步骤 / 早上 / 晚上 / 第一步 / 这样做`

## FTE Position (used for `FTE 位置`)

`FTE` = first product mention of an SK-II / FTE family product (神仙水 / PITERA / 大红瓶 / 小灯泡 / 精华 / 神仙水精华 ...).

| Tag | Where the product first appears |
|---|---|
| `开头` | title or 前3行 |
| `中段` | between 25% and 75% of body length |
| `结尾` | last 25% of body length |
| `仅出现于配图` | only in image captions / sticker text, not in body |
| `未出现` | not in title or body or image captions |

`开头` is strongest for `点击陷阱` rescue. `中段` is most native. `结尾` plus high CTR is a classic `点击陷阱` symptom.

## CTA Position (used for `CTA 位置`)

CTA triggers: `点击 / 链接 / 购入 / 拼盘 / 同款 / 见详情 / 戳 / 查 / 蹲 / 入手 / 链接已挂`.

Tags:
- `开头硬CTA` — CTA in 前3行 (anti-pattern for native feel)
- `中段引导` — CTA appears in the middle paragraphs alongside use case
- `结尾收口` — CTA in the last paragraph
- `多次重复` — CTA mentioned in ≥ 3 lines
- `未出现` — no explicit CTA

`结尾收口` is the SK-II native preference. `开头硬CTA` correlates with `点击陷阱`.

## Evidence Features (used for `证据特征`)

Tag each post with all that apply (comma-separated):
- `前后对比` — before/after images or text
- `实拍` — non-studio, in-the-moment photo or selfie
- `数据` — quantified claim (用了 N 天 / N% 改善 / 含 X 浓度 PITERA)
- `真人` — KOL face shown
- `成分` — ingredient mention with rationale (PITERA / 烟酰胺 / 神经酰胺)
- `场景` — strong life-scene framing (旅行 / 拍照 / 通勤)
- `口碑` — repurchase or long-term use claim (回购 / 用了 N 年 / 我的本命)

`双优素材` typically carries ≥ 3 evidence tags. `低效高危` typically carries ≤ 1.

## "Don't Change What's Working"

For every row classified as `双优素材`, the `不要改什么` column must populate at least one of:
- 封面构图与压字
- 标题钩子
- 前3行节奏
- FTE 位置(中段 / 结尾)
- 证据特征组合(列出具体几条)
- KOL 人设语气

This protects the asset from over-optimization.

## Decision Output Order

Every per-post output must follow: **结论 → 数据判断 → 三层归因 → 直接修改建议 → 不要改什么 (if 双优)**.

Action language must be brief-style (`封面压字改成"敏感肌护肤踩坑3次"`), not vague (`提高点击率`).
