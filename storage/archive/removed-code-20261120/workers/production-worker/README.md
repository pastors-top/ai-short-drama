# Production worker

由 `workers/local-worker/worker.py` 加载，复用统一任务队列，不是额外的服务。

`screenplay()` 将选定小说范围交给本地 Ollama，分段汇总后生成结构化剧情与分镜；不会触发视频推理，控制面等待用户确认。

`render()` 使用经过控制面关联的镜头视频、可选配音、字幕生成 MP4，校验项目路径、SHA-256、时长和轨道；不接受用户提供的执行文件或本地绝对路径。

部署配置、流程、边界和测试见 `docs/contracts/production-workflow.md`。
