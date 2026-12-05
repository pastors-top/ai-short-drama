> 2026-11-13 目录迁移说明：后端已改为 `backend/pom.xml` 标准单工程，前端按 `src/app`、`src/features`、`src/shared` 组织。本文原目录草案作为历史保留，当前入口和依赖规则见 `backend/readme.md` 与 `frontend/readme.md`。

> 2026-11-11 用户决定：全部模型本地部署，取消云模型 API、云算力、厂商 SDK、外部平台 SDK / Webhook；恢复本地平台 OpenAPI 规范；保留前端、控制面和 Worker 的内部 REST 与鉴权。本决定取代下文旧规划。

# AI 短剧制作团队平台：开发实施计划与工程规范

**版本：V1.0（讨论基线）**\
**日期：2026-11-09**\
**上位约束：《总体架构设计》**

> 开发采用完整架构先行、分阶段实现。每阶段必须有交付物、测试证据和验收门槛。未通过阶段验收，不得仅凭"代码已写"推进下一阶段。

## 1. 开发目标与范围

### 1.1 首期完成定义

-   用户可以创建项目，并管理小说、剧本、人物、场景、分镜和媒体资产。
-   用户可提交 AI 任务，全部在本地模型和 Worker 执行。
-   至少打通一个本地模型执行路径和一个第三方模型/算力执行路径。
-   任务状态、模型版本、提示词、参数、结果文件和费用可追踪。
-   图片、视频、配音和字幕可组织为时间线，并导出完整视频。
-   前端通过内部接口提交任务、查询状态。
-   本项目不使用云端模型或云算力。

### 1.2 首期不做

-   多租户隔离和租户账单。
-   复杂多人实时协同编辑。
-   自研基础模型训练框架。
-   专业级非线性剪辑软件的全部功能；先做可追溯时间线和 FFmpeg 渲染。
-   动态第三方插件市场；先做稳定接口和独立 Adapter。

## 2. 开发治理与变更控制

  ----------------------------------------------------------------------------------------------------
  规则                                要求
  ----------------------------------- ----------------------------------------------------------------
  主线约束                            每项任务映射到 M0--M9 路线图；不得自行增加长期偏题子项目

  需求变更                            说明业务价值、影响模块、数据迁移、成本和验收标准

  架构变更                            改变服务边界、Provider 契约、状态机、核心实体或存储，必须形成
                                      ADR

  阶段门禁                            每阶段有功能、测试、文档、运行证据和已知问题清单

  代码合并                            构建、静态检查、单元测试和相关集成测试通过；高风险改动独立审查

  模型选型                            必须提供环境、输入输出、耗时、显存、许可证和质量证据

  本地模型接入                        必须通过本地 Adapter Contract Test，不得在业务代码写模型分支

  完成定义                            代码、测试、文档、部署/运行证据和验收记录齐备后才算完成
  ----------------------------------------------------------------------------------------------------

### 2.1 每项任务必须包含

-   任务 ID、所属阶段、目标、范围和非目标。
-   输入依赖、涉及模块、数据库和 API 变更。
-   实现方案、异常处理、幂等和重试策略。
-   测试用例、验收标准和可复现命令。
-   交付文件、日志、证据、已知问题和回滚方案。

## 3. 分阶段开发路线（M0--M9）

阶段顺序是先打底座，再建立模型/算力执行闭环，再完成内容生产，最后完成后期和开放接入。REST
内部接口从 M0 建立；不建设外部 SDK 或开放集成。

  --------------------------------------------------------------------------------------------------------------------------------------------------------------------------
  阶段                    目标与主要交付                                                          验收门槛
  ----------------------- ----------------------------------------------------------------------- --------------------------------------------------------------------------
  M0 基础底座             仓库、Java API、单用户认证、项目                                        Ubuntu 可部署；登录并创建项目；数据库迁移可重复；API
                          CRUD、PostgreSQL、Redis、消息队列、对象存储抽象、内部接口说明、Compose、CI   文档可用；基础监控可见

  M1 模型与算力底座       Model Registry、Model Repository、Worker 注册/心跳、任务状态机、Local   RTX 5060 Worker
                          Worker、Provider 契约、Experiment Lab、中文评测集                       可注册；至少一个本地模型端到端推理；任务/日志/资产可追踪；全部任务本地执行

  M2 小说创作中心         大纲、章节、故事圣经、人物档案、人物关系、版本管理、LLM Provider        可按章节生成/修改；人物设定可引用；中文评测和模型版本可追踪

  M3 剧本与分镜中心       分集、场次、对白、动作、场景、镜头卡、分镜结构和提示词版本              小说可转分集剧本；镜头关联角色/场景/道具；结构化导出可用

  M4 视觉资产与图片生成   角色/场景/服装/道具资产、Image Provider、参考图控制和图片实验           本地图片模型完成预览；提示词/种子/参数可比较；资产版本可追溯

  M5 视频生成中心         本地视频模型适配、任务排队、结果回传和质量审核     至少一个本地视频路径；耗时、失败率和资源用量有记录

  M6 音频与字幕           Voice Profile、TTS、ASR、音频资产、字幕段落和对白对齐                   中文配音试听可用；角色音色可绑定；识别文本和时间戳可修订

  M7 时间线与成片导出     Timeline、视频/音频/字幕轨、FFmpeg Renderer、导出配置                   完成至少一集从镜头素材到成片的自动导出；音画同步和字幕验收通过

  M8 外部开放集成         已取消，不建设对外开放平台                                              不列为待办

  M9 生产化与优化         备份恢复、监控告警、预算、成本报表、故障隔离、性能优化和权限扩展预留    端到端验收；故障恢复演练；本地模型替换测试；成本对账和安全检查
  --------------------------------------------------------------------------------------------------------------------------------------------------------------------------

### 3.1 阶段依赖

``` text
M0 → M1 → M2 → M3 → M4 → M5 → M6 → M7 → M8 → M9
```

-   M1 的 Worker/任务协议可与 M2
    需求梳理并行，但业务不能绕过统一协议直接调用模型。
-   M4/M5/M6 可在接口稳定后并行实现。
-   M7 依赖镜头、视频、音频和字幕数据结构稳定。

### 3.2 并行开发规则

-   M0 未验收前，不开展大规模业务模块开发。
-   多个执行小组共享 Model Registry、Asset、Task 和 Provider 契约。
-   M7 不允许用临时文件名拼接成片；必须引用时间线版本和资产 ID。
-   内部接口保持文档与实现一致。

## 4. 技术栈与工程基线

  --------------------------------------------------------------------------------------------------
  层次                    推荐基线                        工程要求
  ----------------------- ------------------------------- ------------------------------------------
  Java                    Java 21 LTS + Spring Boot       分层架构、DTO/领域对象分离、统一异常处理

  前端                    Vue 3 + TypeScript（建议）      组件化、API Client、任务状态展示

  数据库                  PostgreSQL                      Flyway/Liquibase；索引、外键和 JSONB
                                                          使用规范

  缓存/队列               Redis + RabbitMQ（建议）        缓存与异步消息；任务真相保存在数据库

  Python                  3.11/3.12，以模型依赖验证为准   Worker 与模型环境隔离，依赖锁定

  推理                    PyTorch / Diffusers /           按模型选择；封装统一 Worker Runtime
                          Transformers / 官方推理代码     

  媒体                    FFmpeg                          固定版本，记录参数和失败日志

  存储                    S3 API / OSS / MinIO            Storage Adapter；分片上传和哈希校验

  部署                    Docker Compose                  健康检查、资源限制、配置与密钥分离

  接口                    OpenAPI + 内部 REST            定义并维护本地接口契约
  --------------------------------------------------------------------------------------------------

具体框架、CUDA、PyTorch 和 FFmpeg 版本在 M0/M1
兼容性验证后写入版本清单，不使用未记录的浮动依赖。

## 5. 代码仓库结构

``` text
ai-short-drama-platform/
  docs/
    architecture/
    development/
    adr/
    api/
    runbooks/
  frontend/
    web-console/
  backend/
    platform-api/
    modules/
      identity/
      project/
      novel/
      script/
      storyboard/
      asset/
      model-registry/
      experiment/
      ai-orchestrator/
      provider-hub/
      media-production/
      timeline/
      integration/
      cost/
      audit/
  workers/
    worker-protocol/
    local-worker/
    model-runtimes/
      llm/
      image/
      video/
      tts/
      asr/
    media-worker/
  providers/
    model-api/
    compute/
      local/
      gpu-instance/
      gpu-job/
    storage/
    billing/
  deployment/
    docker-compose/
    ubuntu/
    windows/
    cloud/
  tests/
    contract/
    integration/
    e2e/
```

### 5.1 模块依赖规则

-   业务模块依赖领域接口，不直接依赖具体云厂商 SDK。
-   Provider Hub 实现本地 Adapter；AI Orchestrator 调用统一 Provider
    Port。
-   Model Registry 管元数据；Model Repository 管文件和哈希。
-   Asset 模块管理元数据和对象引用，大文件由 Storage Adapter 处理。
-   Timeline 只引用 Asset ID 和时间线参数，不直接调用模型供应商。

### 5.2 Python Worker 结构建议

``` text
local-worker/
  app/
    registration.py
    heartbeat.py
    capability_report.py
    task_consumer.py
    task_executor.py
    result_uploader.py
    telemetry.py
  runtimes/
    llm_runtime.py
    image_runtime.py
    video_runtime.py
    tts_runtime.py
    asr_runtime.py
  models/
    model_loader.py
    model_cache.py
    dependency_check.py
  media/
    ffmpeg_runner.py
  config/
    worker.yaml
```

## 6. 数据库与迁移规范

  ------------------------------------------------------------------------------------------------------------------------------------------------------------
  领域                    首批建议表                                                                                        约束
  ----------------------- ------------------------------------------------------------------------------------------------- ----------------------------------
  身份                    `users`、`api_clients`；后续 roles、permissions                                                   单用户先行；API Client
                                                                                                                            与人工用户分离

  项目                    `projects`、`project_settings`                                                                    `project_id`
                                                                                                                            为内容、任务和成本根关联

  内容                    `novels`、`novel_chapters`、`story_bibles`、`characters`、`character_relationships`               内容版本可追踪；人物关系明确

  剧本                    `scripts`、`episodes`、`scenes`、`dialogues`、`shots`、`storyboards`                              镜头关联剧本版本、场景和角色

  资产                    `assets`、`asset_versions`、`asset_references`                                                    保存 object_key、hash 和媒体元数据

  模型                    `models`、`model_versions`、`model_files`、`model_licenses`                                       模型版本不可变；文件 hash 校验

  供应商                  本地模型能力与 Worker 信息                                  密钥只存引用或加密密文

  Worker                  `workers`、`worker_capabilities`、`worker_heartbeats`                                             心跳过期标记离线

  任务                    `generation_tasks`、`task_attempts`、`task_events`                                                状态持久化；每次执行 attempt
                                                                                                                            单独记录

  实验                    `experiments`、`prompt_versions`、`experiment_results`                                            保存输入、参数、种子、模型和输出

  后期                    `voice_profiles`、`subtitle_tracks`、`subtitle_cues`、`timelines`、`timeline_tracks`、`exports`   时间单位统一；时间线版本不可覆盖

  运营                    `cost_ledger`、`audit_logs`                        成本和事件可审计
  ------------------------------------------------------------------------------------------------------------------------------------------------------------

### 6.1 数据设计规则

-   主键使用 UUID/ULID；对外 ID 不暴露数据库自增序列。
-   时间统一 UTC 存储；媒体时间线使用整数毫秒或明确帧基准。
-   JSONB 用于模型参数和本地模型扩展，不替代稳定字段。
-   文件元数据记录
    `object_key`、`storage_provider`、`mime_type`、`size_bytes`、`sha256`
    和媒体属性。
-   数据库迁移向前兼容；正式资产删除前检查引用。

## 7. 内部 REST 接口

### 7.1 API 约定

-   统一 `/api/v1`；资源使用复数名词；统一分页、错误码和时间格式。
-   生成任务创建支持 `Idempotency-Key`。
-   长任务返回 `task_id`，后续通过内部接口查询。
-   OpenAPI 规范与实现同步，发布入口使用用户鉴权。
-   大文件走预签名 URL，不通过业务 API 代理。

### 7.2 统一 AI 任务请求示例

``` http
POST /api/v1/ai/tasks
Idempotency-Key: 5c...
Content-Type: application/json
```

``` json
{
  "project_id": "prj_xxx",
  "task_type": "video_generation",
  "capability": "image_to_video",
  "model_requirement": {
    "model_family": "minimax-h3",
    "resolution": "480p",
    "duration_seconds": 5
  },
  "input_assets": [
    {"asset_id": "ast_xxx", "role": "first_frame"}
  ],
  "prompt": {
    "language": "zh-CN",
    "text": "中文镜头描述……",
    "version_id": "prompt_xxx"
  },
  "execution_policy": {
    "mode": "local_only",
    "max_cost": 0
  }
}
```

这是平台统一任务外壳示例，不是模型完整参数。模型专属参数必须由
capability schema 校验，不能把模型原始请求体直接暴露给内部调用方。

### 7.3 首批 API 资源

  资源       接口示例
  ---------- ----------------------------------------------------------
  项目       `GET/POST /api/v1/projects`
  小说       `/api/v1/projects/{projectId}/novels`
  剧本       `/api/v1/projects/{projectId}/episodes`
  资产       `/api/v1/projects/{projectId}/assets`
  模型       `/api/v1/models`
  生成任务   `POST /api/v1/ai/tasks`；`GET /api/v1/ai/tasks/{taskId}`
  实验       `/api/v1/experiments`
  导出       `/api/v1/projects/{projectId}/exports`

### 7.4 内部接口边界

不提供外部 SDK、Webhook 或开放平台；用户界面与 Worker 通过独立认证的内部接口通信。

## 8. AI 任务状态机与 Worker 协议

### 8.1 任务状态机

  ---------------------------------------------------------------------------------------------
  状态                    含义                               后续状态
  ----------------------- ---------------------------------- ----------------------------------
  `CREATED`               请求已接收                         VALIDATING / FAILED

  `VALIDATING`            校验模型、参数、预算、权限和输入   QUEUED / FAILED

  `QUEUED`                等待资源或 Worker                  PROVISIONING / RUNNING / CANCELLED
                                                             / FAILED

  `PROVISIONING`          创建资源、准备容器或下载模型       RUNNING / RETRY_WAIT / FAILED /
                                                             CANCELLED

  `RUNNING`               推理或媒体处理                     UPLOADING / RETRY_WAIT /
                                                             CANCEL_REQUESTED / FAILED

  `UPLOADING`             结果上传和校验                     SUCCEEDED / RETRY_WAIT / FAILED

  `RETRY_WAIT`            等待重试                           QUEUED / FAILED / CANCELLED

  `CANCEL_REQUESTED`      已请求取消                         CANCELLED / SUCCEEDED / FAILED

  `SUCCEEDED` / `FAILED`  终态                               终态不可直接改写；重新执行产生新
  / `CANCELLED`                                              attempt 或新任务
  ---------------------------------------------------------------------------------------------

### 8.2 Worker 生命周期

``` text
Worker 启动
 → 使用 Worker Token 注册
 → 上报 OS/CPU/RAM/GPU/VRAM/Runtime/Capabilities
 → 定期 Heartbeat
 → 获取任务租约
 → 校验模型和输入
 → 执行并上报进度
 → 结果直传对象存储
 → 回报结果元数据/哈希
 → 释放显存和临时文件
 → READY；主动下线或心跳超时标记 OFFLINE
```

### 8.3 Worker 最低要求

-   注册：Worker 版本、OS、CPU、RAM、GPU、VRAM、驱动、运行时和能力。
-   心跳：在线状态、负载、显存、当前任务、磁盘余量。
-   租约：`task_id`、attempt、`lease_expiry`、执行策略和取消令牌。
-   进度：阶段、百分比、日志引用和可选 ETA。
-   结果：对象键、哈希、大小、媒体属性、模型版本、参数和实际成本。
-   同一 `task_id + attempt`
    不得产生多个正式结果；上传先临时对象后登记。
-   Worker 只能读取被分配任务和输入资产，不持有平台数据库凭证。

## 9. 本地模型适配规范

业务只依赖内部模型与 Worker 契约；本地适配器须明确能力、模型版本、超时、取消、错误及文件存储语义，通过本地契约测试后才可调度。不接入云模型 API、云 GPU 或第三方厂商 SDK。

## 10. 模型仓库与实验室

### 10.1 模型入库流程

``` text
发现模型
 → 登记来源/上游地址
 → 核验许可证
 → 收集完整组件
 → 上传权重/配置/依赖
 → 计算 SHA256
 → 记录量化和硬件要求
 → 本地 Smoke Test
 → 中文质量与性能评测
 → 标记 EXPERIMENTAL / APPROVED / RESTRICTED
```

### 10.2 实验记录字段

  -----------------------------------------------------------------------------
  字段                                要求
  ----------------------------------- -----------------------------------------
  `experiment_id` / `project_id`      实验标识和所属项目

  `task_type` / `model_version`       任务类型和精确模型版本

  `prompt_version` / `prompt_text`    提示词版本和原文，保留中文原文

  `parameters` / `random_seed`        分辨率、步数、CFG、采样器、时长、种子等

  `inputs` / `outputs`                输入/输出资产 ID 和文件哈希

  `provider` / `worker`               本地 GPU 和 Worker

  `duration` / `vram_peak` /          执行时间、显存峰值、系统内存峰值
  `ram_peak`                          

  `cost` / `evaluation`               实际成本、人工评分、失败原因和结论
  -----------------------------------------------------------------------------

### 10.3 当前模型首轮验证顺序

1.  两套现有 MiniMax H3
    权重：完整依赖、来源、许可、低分辨率短视频端到端测试。
2.  中文 LLM：Qwen 系列 4B
    量化候选，测试小说摘要、人物设定、剧本对白、长文本和 JSON 输出。
3.  图片模型：Z-Image Turbo / SDXL
    候选，测试角色概念图、场景图、中文提示词和 8GB 显存。
4.  ControlNet / IP-Adapter 等，测试姿态、参考图控制和角色一致性。
5.  中文 TTS / ASR 候选，测试普通话、方言、情绪、角色音色和字幕时间戳。

模型逐个验证，不默认常驻显存。报告记录空闲显存、峰值显存、系统
RAM、Offload、耗时和稳定性。

## 11. 中文模型评测与质量门禁

-   小说：情节完整、人物动机、节奏、文风和章节衔接。
-   剧本：对白自然、冲突、可拍摄性、每集钩子和时长控制。
-   人物：身份、年龄、关系、称谓和时间线一致。
-   提示词：中文描述转镜头语言、景别、机位、动作、构图和光线。
-   语音：普通话、方言、情绪、停顿、角色音色稳定。
-   识别：多人对白、背景音乐、噪声、标点和时间戳。

  评分项       要求
  ------------ ----------------------------------------------
  中文理解     用固定样本集和人工 1--5 分基线评估
  人物一致性   关键身份/关系/时间线错误属于阻断问题
  结构化输出   必须通过 JSON Schema 校验或进入修复流程
  创作质量     团队按情节、对白、节奏和可拍摄性评审
  视觉/语音    按任务类型制定通过/返工标准，保留失败样例
  性能成本     同时统计耗时、显存、失败率和单位有效产出成本

## 12. 媒体生产与成片导出

-   Timeline 采用不可变版本；每次编辑产生新版本或修订记录。
-   Track 至少有 `VIDEO`、`AUDIO`、`SUBTITLE`，可扩展
    `MUSIC`、`SFX`、`OVERLAY`。
-   Clip 记录
    `asset_id`、`source_in_ms`、`source_out_ms`、`timeline_start_ms`、`duration_ms`、`transform`、`volume`、`transition`。
-   时间线明确帧率、分辨率、采样率、色彩空间和导出编码。
-   Subtitle cue 记录 `start_ms`、`end_ms`、`text`、`speaker_id` 和
    `style_id`。
-   渲染任务引用固定 `timeline_version`，不读取变化中的草稿。

### 12.1 FFmpeg 规范

-   记录 FFmpeg 版本、编码器、命令参数、码率、帧率和音频参数。
-   中间文件放临时目录；成片写对象存储并登记 AssetVersion。
-   失败保留日志、输入资产清单和命令参数。
-   支持字幕烧录、音量归一化、音轨混合、片头片尾和静音检测。
-   首期至少验收 MP4/H.264 + AAC。

## 13. 测试、验收与证据

  -------------------------------------------------------------------------------------------------
  测试层级                测试内容                                   必须证据
  ----------------------- ------------------------------------------ ------------------------------
  单元测试                领域规则、状态机、权限、成本和参数校验     测试报告、覆盖率摘要

  集成测试                Java + PostgreSQL/Redis/RabbitMQ/对象存储  可重复脚本和日志

  Provider Contract       认证、提交、查询、取消、错误映射和账单     每个 Provider 独立报告

  Worker E2E              注册、心跳、领取、执行、上传、回报、取消   任务 ID、日志和结果文件

  模型 Smoke Test         依赖、加载、最小输入、输出、资源峰值       模型环境清单和运行报告

  中文质量评测            固定测试集和人工评分                       模型对比表、失败样例和结论

  媒体 E2E                镜头、配音、字幕、时间线、导出             成片样本、媒体探测和验收记录

  故障测试                Provider 超时、Worker                      故障注入与恢复报告
                          掉线、重复任务、上传失败                   

  安全测试                密钥、权限和文件访问校验              安全检查清单和问题闭环
  -------------------------------------------------------------------------------------------------

### 13.1 阶段验收模板

``` text
阶段：
目标：
完成范围 / 未完成范围：
代码提交 / PR：
数据库迁移：
内部接口说明：
测试命令与结果：
运行环境：
证据文件：
已知问题：
风险与回滚：
验收结论：PASS / PASS WITH ISSUES / FAIL
验收人 / 日期：
```

### 13.2 Definition of Done

-   功能按范围实现，无未经批准的扩张。
-   构建通过，相关测试通过。
-   数据库迁移、API 文档和运行手册同步。
-   提供可复现命令、日志和结果文件。
-   已知问题、性能限制、许可风险和回滚方式明确。
-   通过独立验收后才标记完成。

## 14. 部署、发布与运维

-   Ubuntu 以 Docker Compose 部署 Java、PostgreSQL、Redis、RabbitMQ
    和监控组件。
-   数据库、日志和对象存储卷分离；定期备份数据库。
-   Windows Worker 独立安装，Worker Token 使用受保护配置。
-   开发、测试、生产配置分离；密钥不提交 Git。
-   每个版本有版本号、变更记录、数据库迁移、镜像标签和回滚说明。
-   Worker Runtime
    与模型依赖锁定；模型升级先建立新版本，不覆盖生产版本。

## 15. 安全和本地资源

用户与 Worker 使用独立凭据，密钥不写入源码或日志。任务记录本地模型、资源使用、耗时、失败和资产；资源不足时排队或失败，不转云。

## 16. 任务模板与阶段验收

### 16.1 标准任务模板

``` text
任务 ID：
阶段 / 模块：
任务标题：
业务目标：
范围 / 明确不做：
依赖任务：
涉及接口 / 数据表：
技术方案：
异常、幂等与重试：
安全与权限：
测试用例：
验收标准：
交付物与证据：
风险 / 回滚方案：
```

### 16.2 M0--M9 验收清单

  ---------------------------------------------------------------------------------------------
  阶段                                不可跳过的验收证据
  ----------------------------------- ---------------------------------------------------------
  M0                                  部署记录、登录与项目创建、数据库迁移、OpenAPI 规范、备份验证

  M1                                  本地 Worker 注册、模型 Smoke
                                      Test、任务状态、结果资产、中文评测基线

  M2                                  大纲/章节生成、人工修改、版本追踪、中文质量报告

  M3                                  小说转剧本、分集场次、镜头卡、结构化数据和人工校验

  M4                                  角色/场景资产、图片生成、参考图关联、提示词复现

  M5                                  本地 H3 测试、任务回传和资源记录

  M6                                  角色音色、中文 TTS、ASR、字幕时间戳和人工修订

  M7                                  时间线版本、FFmpeg 渲染、音画同步、字幕和成片文件

  M8                                  外部开放集成已取消，不列为验收

  M9                                  故障演练、恢复报告、本地资源对账、模型替换、安全检查
  ---------------------------------------------------------------------------------------------

### 16.3 首个可交付垂直切片

建议不要先做完所有页面。M0/M1 后尽早完成：

**创建项目 → 输入中文故事 → 本地中文 LLM 生成大纲 → 保存版本 →
本地生成一张概念图 → 任务记录 → 资产入库。**

该切片用于验证业务、模型、Worker、存储和任务协议是否打通。

## 附录 A：当前硬件与模型盘点

  ------------------------------------------------------------------------------------------------------------------------------------------
  资源                    已知情况                                                                 开发影响
  ----------------------- ------------------------------------------------------------------------ -----------------------------------------
  Ubuntu 控制节点         Ubuntu 26.04.1、i7-10710U、22 GiB RAM、未检测到 NVIDIA GPU、162.2 GB     运行 Java 和基础服务；控制内存；不做 GPU
                          可用磁盘                                                                 推理

  Windows 工作站          Windows 11 Pro、i5-10400F、32 GB RAM、RTX 5060 8 GB、约 810 GB 可用磁盘  本地
                                                                                                   Worker；显存/内存受限；注意模型缓存空间

  H3 权重 A               `minimax_h3_fl2va_pruned_int8_convrot.safetensors`                       登记哈希、来源、依赖和许可

  H3 权重 B               `10Eros_Max_h3_TURBO_ref2va_beta2_int8_convrot_skip_edges.safetensors`   登记微调来源、上游许可、依赖和质量
  ------------------------------------------------------------------------------------------------------------------------------------------

## 附录 B：首批建议任务顺序

1.  建立 Git 仓库、目录结构、ADR 和版本清单。
2.  Ubuntu 部署 Docker Compose、Java API、PostgreSQL、Redis、RabbitMQ
    和备份。
3.  建立 Project、Asset、GenerationTask 最小数据模型。
4.  实现 Worker 注册、心跳、能力上报和任务状态机。
5.  Windows RTX 5060 完成本地 Worker 连接和资源监控。
6.  盘点两套 H3 权重配套文件、许可证和实际运行入口。
7.  建立中文 LLM 固定评测集，比较本地 4B 量化候选。
8.  验证一条本地图片生成路径，记录提示词、种子、参数和资源峰值。
9.  验证本地模型适配器与 Worker 契约。
10. 完成首个垂直切片，再推进小说、剧本、分镜和完整生产链路。
