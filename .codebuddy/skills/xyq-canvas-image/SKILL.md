---
name: xyq-canvas-image
description: >-
  小云雀画布出图执行技能：按章建项目、项目内按集划框、画布节点写提示词与声纹、交画布线程生成、轮询下载落盘。
  配套判据见 D:\_code\_pastors\ai-short-drama\.doc\小说\山河无主\.流程\02-资产生成流程.md 与 D:\_code\_pastors\ai-short-drama\.codebuddy\agents\SH-图片.md。
---

# xyq-canvas-image

> **现行规程**：小云雀出图走本技能。一章一个项目（§1），项目内按集划框（§1.5）。执行前跑 `D:\_code\_pastors\ai-short-drama\.codebuddy\xyq-gate.py`，判 `BLOCKED` / `GATE_MODIFIED` 一律停手。与 `D:\_code\_pastors\ai-short-drama\.doc\小说\山河无主\.流程\02-资产生成流程.md`、`D:\_code\_pastors\ai-short-drama\.codebuddy\agents\SH-图片.md` 配套使用，判据冲突时以 02 为准。

在小云雀项目画布里生成图片并落盘。按 §1 到 §5 顺序执行，参数一律照抄，不要自创。

**默认生图模型：AnyCook标准版。** 遵循全局 `C:\Users\Administrator\.codebuddy\rules\image-model-default.md`。会话生成请求须明确指定，先核对服务模型目录中的实际名称，记录最终实际模型；不可用时报告，不自动换模型。下文影视版观察仅为历史记录，不是当前默认。

## 0.0 服从官方工作流程（最高优先，先于本技能一切步骤）

本技能只是项目补充。凡与 CLI 自带 `skills\short-drama\SKILL.md`、`skills\xyq-nest-skill\` 冲突，**以官方为准**。

1. **业务内容一律走会话，不走 `canvas command` 手工改**：角色、场景、外观、画布节点、分镜、设定、数量、资产状态 —— 用
   `short-drama +submit-run --thread-id <THREAD> --source codebuddy --message "<用户原话>"`，再 `get-thread` 取服务端回答（`workflows/creation.md` §业务内容查询）。
2. **不得从内部 JSON 推断业务结论**：`get_snapshot` / 下载文件 / 目录清单只能证明「CLI 有什么命令、节点有什么字段」，不能据此断言「服务端支持或不支持某能力」（`creation.md` 第 10 条）。
3. **独立素材生成前置**：先确认该会话已完成剧本解析/分析；未完成不得直接出图（`creation.md` §独立素材创作边界）。
4. **`canvas command` 的合法用途**：只读读取（`get_snapshot` / `get_asset`）、以及用户明确要求的手工节点维护。服务端能做的业务动作，不自行用 `apply_mutations` / `updateAppearance` 代做。
5. 消耗 credits 前，本轮没有明确授权就先征求确认。

## 0. 前置

```powershell
$exe="$env:APPDATA\npm\node_modules\@pippit-dev\cli\bin\pippit-tool-cli.exe"
& $exe status          # 必须 logged_in:true，否则先 & $exe login
& $exe space list      # team_id，通常为 0（个人空间）
```

- 只用 `$exe`（原生二进制）。**不要**用 `%APPDATA%\npm\pippit-tool-cli.cmd` 传中文参数。
- 中文长文本一律写进 UTF-8 无 BOM 的 json 文件，用 `--file` 传入。
- 所有业务命令显式带 `--team-id <space 查到的 id>`。

## 0.5 资产定位（硬门禁，先于一切）

1. **开工第一件事是跑门禁**：`py D:\_code\_pastors\ai-short-drama\.codebuddy\xyq-gate.py`。输出 `BLOCKED`（exit 1）就**停手**，先向用户要既有 `canvas_asset_id` / 节点 id，补齐登记表后再跑一次直到全 PASS。门禁同时读 `D:\_code\_pastors\ai-short-drama\.doc\工作纪要\小云雀资产登记.md`，表里有 id 就复用。
2. 登记表里没有目标剧的项目 id（或写「待补」）→ **停下来向用户要项目链接或 `canvas_asset_id`**。禁止用「没查到就是没有」作为新建理由。
3. `canvas create` 只在一部剧确实没有项目、且用户确认后才执行。建完**立刻**把 `project_id` / `canvas_asset_id` / `thread_id` 写进登记表。
4. 角色/场景节点同理：先 `get_snapshot` 读画布，找同名 `biz/role`、`biz/scene` 节点；有就复用其 `nodeId`，没有才建。建完立刻登记 `node id`。
5. **报错即停，不许绕道**：出现 `_X_SANDBOXGW_REQ_SIGN` 为空、网关票据、权限类、`SUBMIT_REJECTED` 时，停止并把原文报给用户；**禁止**改走 `generate-image`、网页手工或其他旁路 —— 旁路会脱离画布、重复消耗积分、产物不回写节点。
6. **门禁判 `BLOCKED` / `GATE_MODIFIED` = 一切生成停止**：不许 `canvas create`、不许 `create_biz_node`、**也不许用 `generate-image` 直出**。缺 id 只做一件事：向用户要主项目链接 / `canvas_asset_id` / 角色节点 id。
7. **禁止改门禁来自救**：判据脚本带 sha256 自校验，改动会判 `GATE_MODIFIED`；确需改判据，先声明原因、等用户确认、再 `py D:\_code\_pastors\ai-short-drama\.codebuddy\gate-sign.py` 重签，不得边改边执行。

## 1. 建项目（一章一个）

```powershell
& $exe canvas create --title '山河无主-<章号>-<章名>' --wait
```

- 命名固定 `山河无主-<章号>-<章名>`（例：`山河无主-01-一场丧事`），**一章一个项目**。
- **禁止跨章共用项目**，也不许在上一章项目里追加下一章节点：集号与分集框都按章独立算。
- 从返回记下 `canvas_asset_id`（不是 `project_id`）、`thread_id`、`web_url`，写进登记表与当次 `.temp\<日期>-<任务>\` 台账。
- 该章已有项目就跳过本步，从登记表取 `canvas_asset_id`，不重复建。

## 1.5 按集划框（分集）

CLI 没有建框 / 分组的命令（§2 的 `nodeKind` 列表里没有 group），框在画布页面上手工画，规则固定：

| 项 | 规则 |
| --- | --- |
| 框名 | `第<集号>集`，集号与该章剧本投放切分（`D:\_code\_pastors\ai-short-drama\.doc\小说\山河无主\剧本\<章>-<名>-剧本.md` §1.3）一致 |
| 入框 | 该集的全部节点与资源（角色引用、场景、道具、双人、分镜首帧）都放进对应框，不散在框外 |
| 集号字段 | 节点 `initialData.episodes` 填 `["E01"]` 这类值，与框名一一对应 |
| 全章共用 | 共用角色节点放「第 1 集」框，`useContext` 注「全章共用」，不逐集复制 |
| 剧本未定集数 | 不得开工建框，先回剧本线补 §1.3 |
| 台账 | 建了哪些框、每框几个节点，写进当次 `.temp\<日期>-<任务>\` 台账，供下一章复用判断 |

## 2. 建角色节点

载荷写进 `.jimeng/role-<角色>.json`：

```json
{"intent":"创建角色节点","dryRun":true,
 "mutations":[{"kind":"create_biz_node","nodeKind":"role","initialData":{
   "nodeName":"<角色名>","order":1,"createType":"user_created",
   "useContext":"<剧名> <卷/章>","episodes":["E01"],
   "basicInfo":{"name":"<角色名>","appearanceName":"基础形象·<造型>","stageTag":"<卷>",
     "label":"主角","isMainCharacter":true,"isMainImage":true,
     "referName":"<角色名>","unpromptable":false,"alias":["<别名>"],
     "description":"<人物表视觉锚点全文>","biography":"<身世一段>"}}}]}
```

```powershell
& $exe canvas command run apply_mutations --canvas-id <canvas_asset_id> --file ".jimeng\role-<角色>.json"
```

`ok:true` 且返回 `allocated_asset_ids` 后，把 `dryRun` 改 `false` 再跑一次，记下返回的节点 id（下称 `NODE`）。
`nodeKind` 可选：`text / image / video / audio / role / scene / scene3d / timeline-composition / interactive-episode / interactive-episode-video`。

## 3. 写提示词与声纹

载荷写进 `.jimeng/role-<角色>-appearance.json`：

```json
{"nodeId":"<NODE>","assetId":"<NODE>",
 "patch":{
   "characterName":"<角色名>",
   "appearanceName":"基础形象·<造型>",
   "appearanceDescription":"<外观描述>",
   "generationPrompt":"<风格句>。<构图句>。<逐件细节句>",
   "generation":{"count":1,"mode":"text_to_image","modelKey":"anycook_1_standard",
     "ratio":"16:9","resolution":"3K","parameterValues":{},"references":[],
     "prompt":"<与 generationPrompt 完全相同>"},
   "voice":{"voiceType":1,"description":"<声纹描述>"}}}
```

```powershell
& $exe canvas command run xyq.role.updateAppearance --canvas-id <canvas_asset_id> --file ".jimeng\role-<角色>-appearance.json"
```

- `generationPrompt` 与 `generation.prompt` 必须写同一段文本。
- `voiceType`：`1` 按描述生成，`2` 用 voiceId。
- 要清掉已绑定的主图（不走上传来图时）：

```json
{"assetId":"<NODE>","contentPatch":{"appearanceInfo":{"description":""},"sourceInfos":{}}}
```

```powershell
& $exe canvas command run update_asset --canvas-id <canvas_asset_id> --file <该json>
```

- 要挂官方风格：从画布里任一选过风格的节点读 `generation.styleSnapshot`（含 `styleId` / `stylePeBefore` / `stylePosition` / `modelKey`）原样复制进 `generation`。**风格句仍必须写在 `generationPrompt` 正文里**，不要依赖 `styleSnapshot`。

## 4. 触发生成

按派单串行操作，每次只允许一个在途 run。提交前核对目标节点和其它待生成节点，确认作用域只含本次目标；无法隔离时停止提交。按派单授权张数运行 `py .codebuddy/credit-budget-gate.py --auth <授权文件> --plan <预计计费张数>`，只有 PASS 才提交。授权文件必须明确单价。单笔付费确认沿用项目与全局规则。

CLI 没有画布生成命令，必须交给项目画布线程的短剧 Agent：

```powershell
& $exe short-drama +submit-run --thread-id '<thread_id>' --source codebuddy `
  --message '为画布里的角色「<角色名>」（节点 <NODE>）生成基础形象图：用节点上已有的提示词、风格、模型、比例、分辨率，只生成这 1 张。不要改动角色描述与声纹，不要推进剧本、分镜、故事板，也不要生成其他角色或场景。'
```

提交消息写明授权张数和目标节点。回执必须核对实际生成节点数量，出现额外节点或超出授权时停止后续提交，按出图角色回报并核账。

## 5. 轮询与落盘

```powershell
& $exe get-thread --thread-id '<thread_id>' --run-id '<run_id>'   # 文本输出，等出现「状态: 已完成」
& $exe list-thread-file --thread-id '<thread_id>'                 # 取 download_url
& $exe download-result --url '<download_url>' --output-path 'D:\_code\_pastors\ai-short-drama\.doc\小说\山河无主\assets\cast\<角色>\<装>_16x9[_vN].png'
```

`download-result` 覆盖同名文件，多版本先改文件名再下。

```powershell
& $exe canvas command run get_snapshot --canvas-id <canvas_asset_id>   # 回读 appearanceInfo.pippitAssetId
```

完成单张下载、验收前自检、落盘、清单和余额登记后，再开始下一个 run。产物会同时回写节点：`appearanceInfo.pippitAssetId`、`imageSource:0`、`sourceInfos` 置 `isMain`。

## 6. 提示词写法（决定成败）

0. **来源锁定**：定妆提示词只有一个出处 —— `D:\_code\_pastors\ai-short-drama\.doc\小说\山河无主\cast\<角色>.md` 的「提示词（单段粘贴版）」。**逐字复制**进 `generationPrompt` 与 `generation.prompt`，不重写、不增删、不翻译、不自己拼接。要改内容先改 `D:\_code\_pastors\ai-short-drama\.doc\小说\山河无主\cast\<角色>.md`，再从那里复制。
0.1 **语言固定中文**（《山河无主》口径）。不得以「英文更写实」为由改写语种；第 7 条只是对模型行为的观察记录，不是改写许可。中文稿出图偏卡通时，先出图留证，再把问题报给用户决定，不擅自换语言。
1. **第一句就是风格句**，中文写全：风格名 + 骨相 + 质感 + 光位 + 材质做旧。缺了它模型会退回自带卡通脸。
2. 第二句是构图句：`水平正视的单人全身立绘，头顶至双足完整可见，双脚平踏地面，双手自然下垂`。
3. 之后逐件写：脸 → 皮肤（毛孔/绒毛/皮脂/肤色不均）→ 眉（断痕）→ 眼 → 鼻嘴 → 发 → 上衣 → 腰饰 → 裤 → 鞋 → 手（指长/甲短/疤/浆糊痕/冻疮）→ 标志物（黑绳，坠子塞进衣领，只留凸起）。
4. 结尾写背景与禁止项：`纯色/渐变无缝背景，地面只有极淡的接触影，人物身后不投影子。无文字，无 logo，无水印，无光晕，无飘发，无饰品，无纯白。`
5. **不给投影**。投影会让 i2v 继承一个说不清光源的影子，镜头一动就出现影子平移/变形，后期抠像也会留灰边。
6. 分工固定：`D:\_code\_pastors\ai-short-drama\.doc\小说\山河无主\09-视觉风格设计.md` §9.1 是**全局风格模板**（自包含，任何角色都套它的句式）；`D:\_code\_pastors\ai-short-drama\.doc\小说\山河无主\cast\<角色>.md` 的 `## <造型>` 是该角色实际出图用的定妆稿。出图照 cast 逐字复制；两份内容应一致，不一致时先改 cast 再同步 §9.1 —— **不许把 §9.1 改成指向 cast 的引用**，全局文档必须能独立使用。
7. **观察记录（不是改写指令）**：`Anycook影视版` 收英文倾向写实皮肤与硬光，收中文倾向国产卡通（大头短身、皮克斯感）。这条只用来解释出图结果、判断是否要上报，**不能**当作擅自改语种的依据。

## 7. 验收判据

| 项 | 不通过即返工 |
| --- | --- |
| 文件 | 不存在或为 0 字节 |
| 构图 | 头顶或双足出画 |
| 比例 | 16:9 约 3200×1792；9:16 反之 |
| 身份锚点 | 眉心断痕缺失 / 颈绳可见但**坠子外露** / 手指糊成一团或缠白布 / 草鞋变皮凉鞋 |
| 风格 | 出现白底卡通脸、塑料皮肤、纯白背景 |
| 影子 | 背景上出现明显投影 |
| 水印 | 角落「AI生成」属平台合规标识，保留，不抹不裁，不当缺陷 |

## 8. 报错 → 动作

| 报错 | 动作 |
| --- | --- |
| `缺少必填参数 --model` | 换原生 `$exe`，并用 `--file` 传中文 |
| `canvas get returned invalid data: data.assets is missing` | `--canvas-id` 传成 `project_id` 了，改传 `canvas_asset_id` |
| `PROMPT_TARGET_MUST_BE_IMAGE_OR_VIDEO` | 对 role 节点用了 `xyq.generation.update_prompt`，改走 `xyq.role.updateAppearance` |
| `status=canceled` 且 0 张产物 | 服务端任务被中止，不要重试同一 run，重新提交一次新 run |
| `SUBMIT_REJECTED` / 权限类 | 换项目或空间，不要重试同一载荷 |
| 画布 agent 报 `_X_SANDBOXGW_REQ_SIGN` 为空 / 网关票据错误 | **停止并上报**，等环境恢复后重发同一线程请求；禁止改走 `generate-image` 或网页手工，禁止新建项目和节点"重试" |

## 9. 独立图片产物（表情九宫格等）的落点

表情宫格这类"图"**不进角色的 `sourceInfos`**：那是角色素材集，会作为后续生图参考，放进去会污染角色一致性（2026-11-18 因此被判「位置不对」）。正确做法是**单独一个 `biz/image` 节点 + reference 边指向角色**，后续角色一律照此。

四步（ID 全部来自回读，不自己编）：

1. 建空草稿节点
   `apply_mutations` → `{kind:"create_biz_node", nodeKind:"image", initialData:{nodeName:"<角色> - 表情九宫格", order:2, createType:"user_created", episodes:["E01"]}}`
2. 绑图（官方 `canvas-assets.md:33,35`：`biz/image` 的素材挂在**同层** `content.pippitAssetId` / `content.assetId`；`appearanceInfo`、`sourceInfos` 不能用于普通图片）
   `update_asset` → `{assetId:"<IMAGE_NODE>", contentPatch:{pippitAssetId:"<已上传的 pippit_asset_id>"}}`（只传 pippitAssetId，CLI 自动补 assetId）
3. 连边
   `create_edge` → `{edge:{id:"edge-<角色节点>-<图片节点>", type:"reference", source:"<角色节点>", target:"<图片节点>", sourceHandle:"right", targetHandle:"left"}}`
4. 补画布显示名（`update_node_data` 只写进 `content.name`，画布卡片读 `nodes[].data.name`）
   `apply_patches` → `{patches:[{assetId:"<画布>", op:"add", path:"/content/nodes/<图片节点>/data/name", value:"<角色> - 表情九宫格"}]}`

回读判据：`content.pippitAssetId` 与 `assetId` 均已写入、`nodes[].data.name` 有值、`edges` 里存在 `角色 → 图片节点` 的 `reference` 边。
