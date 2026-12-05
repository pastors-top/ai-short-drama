# 后端

本目录是标准 Maven 单工程，源码在 `src/main/java`，运行资源和数据库迁移在 `src/main/resources`。在仓库根目录执行 `mvn -f backend/pom.xml package` 构建。

## 本地启动与远端数据库

数据库位于 `192.168.95.100:15433/postgres`，本机无需 PostgreSQL 服务。启动前提供 `POSTGRES_PASSWORD` 环境变量，或按 `.env.properties.example` 创建本目录下的 `.env.properties`。该私有文件不纳入版本控制；从仓库根目录或 `backend` 目录启动时都会自动加载。`SPRING_DATASOURCE_URL` 可覆盖数据库地址。

运行构建产物可使用 `java -jar backend/target/platform-api-0.1.0-SNAPSHOT.jar`。IDE 启动前需要重新构建资源，以加载新的配置。`HikariPool-1 - Starting...` 是连接池启动信息；若停留于此，应检查后续异常、数据库端口监听及凭据。远端端口发布方式见 `deployment/docker-compose/readme.md`。

本机测试用便携版 PostgreSQL 程序已移除，原数据目录保留。下述历史隔离数据库集成脚本仍需要单独提供测试用 PostgreSQL 工具，不要改为在业务数据库上执行清库测试。

生产流程集成测试位于仓库根目录的 `tests/production/integration.py`；导演工作台集成测试位于 `backend/tests/test_director_integration.py`。运行前请查看脚本的环境要求。

历史迁移保留数据库演进记录；未参与旧构建的 integration Webhook 代码不会因迁移到单工程而自动恢复。

## 视频执行约束

H3 视频执行器必须是项目内独立实现，不依赖 ComfyUI 服务、HTTP 接口或 Python 模块；本地权重文件可以存放在现有模型目录。当前独立执行器每个镜头最多 30 帧，受时间维度约束目前接受 5 或 22 帧，不得通过向上对齐突破上限。生产流程默认 22 帧、8 步；应如实记录实际权重和采样配置，不将旧的原生 FL2VA 四步结果称为新执行链的验证。
