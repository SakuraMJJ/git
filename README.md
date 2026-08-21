# 项目说明

## website

`website` 是项目的网站与接口部分，主要负责 GEE 到 OGE 转换流程的前后端功能。

其中包括 Flask 应用入口、页面模板、数据模型、DAO 层、Service 层和静态资源。它负责用户注册登录、算子数据查询、GEE 代码输入、LLM 语义拆分、步骤级转换、最终 OGE 代码生成以及用户历史记录展示。

本地运行时配置、虚拟环境、缓存、日志和用户运行数据不会上传到 GitHub，例如 `website/.env`、`website/.venv/`、`website/instance/`。

## DataBase

`DataBase` 是项目的数据库与算子数据部分，主要负责保存和构建 GEE/OGE 算子数据库。

其中 `schemas/` 保存建表 SQL，`tools/` 保存数据库构建与导入脚本，`operators/` 保存算子数据处理相关代码，`raw/` 保存原始算子数据，`reports/` 保存生成的统计或导入报告，`db/Operator_DB.db` 是网站查询和转换时使用的基础算子数据库。

用户账号、转换历史和运行过程数据使用本地 `DataBase/db/member.db`，该文件属于运行时数据，不上传到 GitHub。
