# M3 本地剧本生成与审核

控制面接入统一任务 `SCRIPT_GENERATION`，Worker 只调用本机 Ollama；生成成功进入 `PENDING_REVIEW`，不自动创建剧本。审核批准才在同一事务内创建剧本、集、场、对白和镜头，并记录场次对应的章节 ID、版本和原文摘录。拒绝不创建剧本。人工审核负责语义、艺术质量及输出内容的最终判断。

## 接口

所有用户接口使用平台用户令牌；Worker 注册、租约、报告使用既有独立 Worker 令牌。模型名由控制面 `app.ollama.model` 配置，Worker 的 `OLLAMA_URL` 仅允许本机 HTTP 地址。

- `POST /api/v1/projects/{projectId}/script-generation/tasks`，必须提供 `Idempotency-Key`，请求体示例：`{"novelId":"<uuid>","chapters":[{"chapterId":"<uuid>","version":1}]}`。只接受章节 ID 和明确版本；小说、章节正文及角色由控制面读取，不能由前端提供。返回 `taskId`、`snapshotSha256`。
- `GET /api/v1/slice/tasks/{taskId}` 查询执行状态；`POST /api/v1/slice/tasks/{taskId}/cancel` 请求取消。
- `GET /api/v1/projects/{projectId}/script-generation/tasks/{taskId}/attempts` 查看每次执行状态及失败证据。
- `GET /api/v1/projects/{projectId}/script-generation/reviews/{taskId}` 读取待审核结果。
- `POST /api/v1/projects/{projectId}/script-generation/reviews/{taskId}/decision`，请求体 `{"decision":"APPROVE","note":"审核意见"}` 或 `REJECT`。同一决定和意见可安全重放；不同决定或意见返回冲突。

快照包含项目和小说 ID、各章节稳定 `chapter_id` / `version` / 标题 / 正文以及该小说的角色 ID / 名称。`snapshot_sha256` 是快照修订标识，并非不存在的小说版本字段。摘要覆盖除该摘要字段以外的整个快照：JSON 对象键排序、无空白、UTF-8、保留非 ASCII，数组维持请求选章顺序与角色 UUID 排序。执行器和控制面分别复算。跨语言固定向量见 `tests/m3/snapshot-vector.json` 和 `tests/m3/M3Vector.java`。

执行器将输入限制在最多 20 章、30000 字符和 100 个角色，模型响应上限 2 MiB，超时上限 600 秒。校验章节原文引用、角色 ID、结构和镜头时长；模型输出及失败证据包含原文，部署时应按项目权限和数据保留策略保护。错误的结构或引用不会形成审核结果；失败证据按租约尝试保存。租约超时重领和取消沿用统一任务状态机，过期 Worker 的报告不能覆盖新尝试。

测试：`python -m unittest discover -s workers/script-worker -p 'test_*.py' -v`。`tests/m3/test_generation_e2e.py` 是隔离 PostgreSQL 和真实本机模型测试，需先在 `.temp/20261111-m3-task-test` 构建隔离源码及提供其中指定 PostgreSQL/JDK 路径；它启动并停止自己的数据库和应用，不管理 Ollama 进程。
