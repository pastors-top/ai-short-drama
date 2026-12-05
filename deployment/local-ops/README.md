# M9 本地资源与备份恢复

## 资源和费用审计

Flyway V23 建立三个只读视图：`ops_task_resource_audit` 按任务显示尝试次数、已结束尝试的墙钟秒数、未结束尝试数及 `media_assets` 中登记的产物字节数；`ops_project_resource_audit` 汇总项目任务、尝试和登记的产物字节；`ops_project_cost_audit` 按项目、任务引用、类别、币种分组现有手工成本台账。示例：`SELECT * FROM ops_task_resource_audit WHERE project_id = '<uuid>';`。项目资源视图包含无任务关联的媒体；媒体表已镜像 slice_assets，不再叠加后者。记录大小不代表磁盘实际使用量，墙钟时间不代表 GPU 秒或能耗；进行中的尝试不计入已结束时间。估算、实际、失败、重试分别列出，不能直接相加推算总成本。没有自动硬件计量、自动账单、监控或预算拦截；预算仅是已有登记记录，不阻止任务。以上视图无新增 API，使用 PostgreSQL 查询。

## 备份及隔离恢复

需要 Python 3、兼容版本的 PostgreSQL 客户端 `pg_dump`, `createdb`, `pg_restore` 在 PATH。通过标准 `PGHOST`, `PGPORT`, `PGUSER`, `PGPASSFILE` 配置连接；数据库参数仅接受普通名称，避免在命令行传入口令。使用专用受限账号和仅本机监听，备份目录可能包含全部项目内容和数据库秘密，放在受限访问且加密的存储上；Windows 上还须自行设置 ACL，`chmod` 不能替代 ACL。清单 SHA-256 只能发现意外损坏，不能认证被篡改的备份；请另行保护清单或使用外部签名。数据库、文件分别采集，备份前须停止写入并保持静止直至完成，否则不能保证跨数据库与文件的一致性。仅备份显式指定的目录，配置、模型和目录外数据不会自动包含。

```
python deployment/local-ops/local_ops.py backup --database app_db --storage /path/to/storage --output /path/to/new-backup
python deployment/local-ops/local_ops.py verify --backup /path/to/new-backup
python deployment/local-ops/local_ops.py restore --backup /path/to/new-backup --maintenance-db postgres --target-db m9_restore_drill01 --storage /path/to/new-restore-storage
```

输出目录及恢复目录必须不存在且与源目录不重叠，父目录须存在。恢复数据库必须是不存在的 `m9_restore_` 前缀名称，`createdb` 不覆盖现有库；所有 PostgreSQL 命令都使用同一套 PG 环境。校验清单、两个文件哈希和归档路径后才创建数据库。失败会保留已创建的数据库、目录和不完整备份以便诊断；由操作者确认其身份后手动处理，脚本不会删除任何现有数据。恢复后还需在隔离服务中核对迁移、记录、对象哈希和业务读取；脚本成功不等于生产验收。恢复所需角色、扩展及客户端版本应事先检查。定期在隔离环境演练，另行安排加密、保留策略和异地副本。

## 验证状态

`tests/test_m9_local_ops.py` 仅在 `.temp` 创建临时数据，并以替身模拟 PostgreSQL 命令，覆盖文件往返、哈希损坏、冲突和路径重叠；这不是 PostgreSQL 端到端恢复验证。`tests/test_m9_postgres_drill.py` 使用 `.temp/20261111-control-plane-test/pgsql/bin` 启动并停止独立临时 PostgreSQL，针对最小测试表应用 V23，验证数据库与文件备份恢复、视图结果、现有数据库冲突和损坏检测。该演练不代表对完整应用迁移链或生产数据的验收。

