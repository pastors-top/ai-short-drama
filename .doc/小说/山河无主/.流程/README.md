# 生产流程

本目录：`D:\_code\_pastors\ai-short-drama\.doc\小说\山河无主\.流程\`

本目录规定《山河无主》的阶段交接、判据和落盘。主控从这里取正式流程，具体派单见 [shanhe-main §3](../../../../.codebuddy/skills/shanhe-main/SKILL.md#3-十条执行线)。

本目录只写判据与规则：不记当前状态、进度、历史版本、过渡方案，也不留「已改／待补／尚未」这类痕迹。单镜与素材状态进该章的资产与图片清单，已选章集方案和正式交付位置进章集交接索引，执行过程记入会话台账。

| 文件 | 管什么 |
| --- | --- |
| `D:\_code\_pastors\ai-short-drama\.doc\小说\山河无主\.流程\00-小说创作流程.md` | 从大纲到正文，一章从开写到自检、交正文审计的全过程 |
| `D:\_code\_pastors\ai-short-drama\.doc\小说\山河无主\.流程\01-剧本生成流程.md` | 过审正文到导演分镜，分集、逐段组接、剧本审计与正式下游放行 |
| `D:\_code\_pastors\ai-short-drama\.doc\小说\山河无主\.流程\02-资产生成流程.md` | 角色、场景、道具参考图与首帧的生成和落盘 |
| `D:\_code\_pastors\ai-short-drama\.doc\小说\山河无主\.流程\03-视频生成流程.md` | 条件图到镜头 MP4、H3 参数及剪辑交接 |
| `D:\_code\_pastors\ai-short-drama\.doc\小说\山河无主\.流程\04-音频与字幕流程.md` | 配音、音效、混音、字幕断句与烧录 |
| `D:\_code\_pastors\ai-short-drama\.doc\小说\山河无主\.流程\05-验收与返工流程.md` | 每一类产物的验收判据与返工规则 |
| `D:\_code\_pastors\ai-short-drama\.doc\小说\山河无主\.流程\06-命名落盘与版本.md` | 目录结构、命名、版本递增 |
| `D:\_code\_pastors\ai-short-drama\.doc\小说\山河无主\.流程\07-正文审计流程.md` | 正文写完之后、进剧本之前的只读审计：八项判据、三档结论、闸口 |
| `WP-10-S04白幡动作控制专项验证.md` | S04 白幡风动、扫过石狮嘴、回摆的 ComfyUI 条件控制与动作兑现专项验证；实验方案，不替代正式 03 流程 |
| `WP-11-Qwen-Image本地生图与资产编辑验证包.md` | Qwen-Image-2512 文生图、Qwen-Image-Edit-2511 资产编辑、ModelScope 下载、8GB 显存运行与《山河无主》图片验收专项验证；实验方案，不替代正式 02 流程 |
| [小云雀工作流](小云雀工作流.md) | 按章试写、按集改编、分镜图交本地 H3 和 CLI 取件 |

写法规定在 `D:\_code\_pastors\ai-short-drama\.doc\小说\山河无主\15-提示词写作规定.md`，画面规格在 `D:\_code\_pastors\ai-short-drama\.doc\小说\山河无主\09-视觉风格设计.md`。

上游批次与逐章输入查 [章纲索引](../章纲/README.md)，所选分集及前后集交接查 [章集交接索引](../剧本/README.md)。跨章设定冲突按 [00 小说创作流程](00-小说创作流程.md#一两层约束) 处理。

## 执行角色

| 流程 | 角色定义 |
| --- | --- |
| 00 小说 | `D:\_code\_pastors\ai-short-drama\.codebuddy\agents\SH-小说.md` |
| 01 剧本 | `D:\_code\_pastors\ai-short-drama\.codebuddy\agents\SH-剧本.md` |
| 02 资产 | `D:\_code\_pastors\ai-short-drama\.codebuddy\agents\SH-图片.md` |
| 03 视频 | `D:\_code\_pastors\ai-short-drama\.codebuddy\agents\SH-视频.md` |
| 04 音频 | `D:\_code\_pastors\ai-short-drama\.codebuddy\agents\SH-音频.md` |
| 03 §五、04 §四至五 剪辑后期 | [SH-剪辑后期](../../../../.codebuddy/agents/SH-剪辑后期.md) |
| 01 §六 剧本审计 | [SH-剧本审计](../../../../.codebuddy/agents/SH-剧本审计.md) |
| 05 验收 | `D:\_code\_pastors\ai-short-drama\.codebuddy\agents\SH-验收.md` |
| 文档审计（跨文档事实、引用、报警） | [SH-文档审计](../../../../.codebuddy/agents/SH-文档审计.md) |
| 07 正文审计 | `D:\_code\_pastors\ai-short-drama\.codebuddy\agents\SH-正文审计.md` |
| 主控（只做总调度） | `D:\_code\_pastors\ai-short-drama\.codebuddy\skills\shanhe-main\SKILL.md` |

主控的职责、禁止项与写权见 `D:\_code\_pastors\ai-short-drama\.codebuddy\skills\shanhe-main\SKILL.md`；本目录只规定每一步的判据。

## 任务类型速查

平台的任务类型、参数与注册情况以代码为准（`D:\_code\_pastors\ai-short-drama\workers\pipeline-worker\media.py` 的 `JOBS` 与各任务实现、`D:\_code\_pastors\ai-short-drama\workers\pipeline-worker\image.py`），本节不复制参数表：

| 任务类型 | 角色 | 产物 |
| --- | --- | --- |
| `IMAGE_GENERATE` | `image`（执行技能 `D:\_code\_pastors\ai-short-drama\.codebuddy\skills\xyq-canvas-image\SKILL.md`：按章建项目、按集划框、画布线程出图） | PNG |
| `VIDEO` | `video` | MP4 |
| `FRAME_EXTRACT` | `render` | PNG |
| `AUDIO_TTS` | `audio` | WAV |
| `AUDIO_SFX` | `audio` | WAV |
| `CANVAS_RENDER` | `render` | MP4 |

`ASR` 未注册成 pipeline 任务，不能当可用任务派（依据与影响见 `D:\_code\_pastors\ai-short-drama\.doc\小说\山河无主\.流程\04-音频与字幕流程.md` §五）。

## 审查与放行

- **审正文**派 `shanhe-novel-audit`。按 [07](07-正文审计流程.md) 审原文与其一致性证据，当前正文审计 PASS 方可新编或改写分镜。既有下游的文字同步按 [01 §七](01-剧本生成流程.md#七停点)。
- **审剧本、审分镜或导演审查**派 `shanhe-script-audit`。按 [01 §六](01-剧本生成流程.md#六开拍前校核与交付) 审分集、人物行动、拍法与组接。当前剧本和选定分集获 PASS 后，才可用于正式下游生产。
- **查跨文档事实、引用和规则对账**派 `shanhe-doc-audit`，提交出处与差异；审查结论服务于对应任务。
- **审实际图片、镜头、WAV 或成片**派 `shanhe-verify`。按 [05](05-验收与返工流程.md) 验收产物，成片通过后由剪辑后期线落盘同一版本。

缺前置时挂起依赖该前置的工作。返工按问题发生的阶段退回，复用有效结论与产物。

## 七步生产流程

全书按卷、章、集滚动执行，通用工作流见 [长篇小说转短剧](../../../../.codebuddy/skills/novel-to-short-drama/SKILL.md)。主控开批先确认章纲与承接，剧本线提交分集方案，主控在章集交接索引登记所选版，审计通过后派正式下游。各批复用现行设定、已验素材和有效验收证据。

| 步骤 | 执行角色 | 交接物与前置 |
| --- | --- | --- |
| 1. 正文与审计 | `shanhe-novel`、`shanhe-novel-audit` | 正文、自检记录、与当前正文对应的审计 PASS |
| 2. 分集、分镜与剧本审计 | `shanhe-script` 交付，`shanhe-script-audit` 独立审计 | 已选投放切分、导演分镜、逐段动作及组接、条件素材和提示词；同版审计 PASS 后派正式下游 |
| 3. 条件图与首帧 | `shanhe-image`，素材由 `shanhe-verify` 验收 | 按镜号登记的角色、场景、道具参考图或所需首帧 |
| 4. H3 逐段生成 | `shanhe-video`，镜头由 `shanhe-verify` 验收 | 逐镜段 MP4、素材版本、帧数、时长和跨段末帧记录 |
| 5. 配音与音效 | `shanhe-audio`，WAV 由 `shanhe-verify` 验收 | 按镜号与句序或事件交 WAV。纯文本生成可与视频并行，画面同步声等对应镜头 |
| 6. 剪辑与混音 | `shanhe-post-production` | 首批先交[带声试剪](../../../../.codebuddy/skills/shanhe-post-production/SKILL.md#连续场次试剪)核对衔接，再按验收结论扩批；接已验镜头及 WAV 交定剪时间线与混音 |
| 7. 字幕、整集验收与导出 | `shanhe-post-production` 送验与落盘，`shanhe-verify` 独立验收 | 按所选分集交字幕和候选片；候选通过验收后，按 06 落盘同一版本 |

前置按交接物判断。第 4 步等第 3 步对应条件图，第 6 步接第 4、5 步已验版本，第 7 步接定剪。后期执行见 [shanhe-post-production](../../../../.codebuddy/skills/shanhe-post-production/SKILL.md)。
