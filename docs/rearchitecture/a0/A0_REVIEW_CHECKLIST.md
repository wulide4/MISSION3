# A0 Review Checklist

- [x] 未修改源码
- [x] 未修改数据库
- [x] 未修改配置
- [x] 未新增迁移
- [x] 未安装/卸载依赖
- [x] 未修改算法
- [x] 未修改风险规则
- [x] 未修改区域融合规则
- [x] 未修改任务执行逻辑
- [x] 未修改报告服务
- [x] 未修改 PySide UI
- [x] 未修改 Web 前端
- [x] 未生成新的分析结果
- [x] 未启动耗时分析任务
- [x] 未删除任何文件
- [x] 未自动进入下一阶段
- [x] 只新增 `docs/rearchitecture/a0/` 下审计文档

## 取证范围

- [x] 根目录、依赖、启动脚本、spec
- [x] `src/isd/domain`
- [x] `src/isd/application`
- [x] `src/isd/infrastructure`
- [x] `src/isd/algorithms`
- [x] `src/isd/workers`
- [x] `src/isd/ui`
- [x] `src/isd/knowledge`
- [x] `tests`
- [x] `workspace/isd.sqlite3` 只读 schema 和少量样例
- [x] 检查 `frontend` 和 `src/isd/api` 是否存在

## 待产品负责人确认

1. 程序最核心的三个用户任务是什么。
2. 首页只应该显示项目、任务，还是当前最新态势。
3. 哪些功能属于低频功能。
4. 是否保留 Web；若保留，Web 目录在哪个分支。
5. 是否试验 QML。
6. 是否采用开源 PySide 组件。
7. Copilot 应常驻还是按需打开。
8. 报告、数据导入、分析启动分别放在哪里。
9. 一个演示流程应该控制在几步。
10. 竞赛版和长期产品版是否分开。

