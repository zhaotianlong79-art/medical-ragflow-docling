# 医疗 AI 数据层接入决策

## 第一版范围

院内制度 PDF 通过 Docling Serve 解析，由 RAGFlow 完成切分、索引、检索和带出处的问答。检验报告走单独的业务处理流程，保留 Docling JSON，后续按项目、结果、单位、参考范围映射到 PostgreSQL。此次联调以公开或自编制度样例为输入。

## 部署

RAGFlow 固定在 v1.0.0，使用官方 ARM64 镜像和 Compose。Docling 通过官方 Docling Serve HTTP 接口接入，使用同一个 Compose 网络。上游源码分别保留，集成配置放在工作区根目录。开发机采用本地容器运行时，模型优先使用本地服务，避免依赖账户密钥。

## 验收

1. 容器启动，RAGFlow 内部可访问 Docling Serve。
2. 上传样例 PDF，选择 Docling，确认解析状态和文档片段。
3. 执行检索，确认召回样例中的目标条款。
4. 执行问答，确认答案可回溯到样例原文。

## 固定版本与边界

- RAGFlow v1.0.0，提交 `db1cd5929a7885a3074547791f5ecc4d2f891739`。
- Docling Serve v1.40.0，提交 `5c101b6c67cd57e662e9abfebee7d2a6fc2b0cb4`，运行官方 CPU 镜像。单独拉取的 Docling 核心源码提交 `4335cd36b13d927a3d3bc71d6b08e351251e6ff4` 用于阅读和调试，容器内依赖由 Serve 镜像锁定。
- RAGFlow 使用上游 Elasticsearch 搜索后端。Ollama 运行 `nomic-embed-text:v1.5` 和 `qwen2.5:0.5b` 做链路验证。验收样例为英文单页文本 PDF，中文、扫描件和复杂表格需要独立评测。
- 宿主机端口仅绑定回环地址，解析器和模型之间通过 Compose 网络通信。
- RAGFlow v1.0.0 的 Docling 客户端默认拒绝私网地址。这个单机联调环境通过上游的 `ALLOW_ANY_HOST` 配置允许容器访问私网解析服务。该开关也影响其他外连功能，因此这份配置仅用于本地受信用户和合成数据。
