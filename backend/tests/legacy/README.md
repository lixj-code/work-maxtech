# legacy：暂未迁移的老项目测试

这些测试从老项目 `D:\lixingjun\maxtexh自动化\tests\` 原样拷入，**未做任何修改**，
当前**不参与 pytest 收集**（`pyproject.toml` 里 `addopts = "--ignore=tests/legacy"`）。

原因：它们依赖本波（W1-A）未迁移的模块：

- `web.*`：老 web 层（旧 API、泳道配置 `web.config`、worker 的 `_LogPipe`）
- `lingxing_download.*`：仓库根的领星 Playwright 下载器（不在 `tools/` 下，本波不拷）

老测试里依赖 `web.apps.<app>.APP` + `web.execution.RunContext` 的那 4 个
（`test_fba_inventory_health_report`、`test_inventory_summary`、
`test_outlet_recommendation`、`test_outlet_split`）已迁移到 `tests/` 顶层，
改为从 `maxtech_backend` 导入，用例本身未改。

`test_lane_isolation` 只依赖配置层，也已迁回 `tests/` 顶层（仅把 `web.config` 改为
`maxtech_backend.config`）。`test_log` 有 2 条用例依赖 `web.worker._LogPipe`，仍在 legacy。

后续接入 W2（runs/uploads）与领星下载时，再把这些文件迁回 `tests/` 并改写 import。
