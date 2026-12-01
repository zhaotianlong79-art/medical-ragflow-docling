# 医疗 AI 数据层联调

这套本地环境用 Docling Serve 解析制度 PDF，RAGFlow 负责切分、索引和问答，Ollama 提供本地向量模型和聊天模型。架构和验收标准见 [决策文档](DECISIONS.md)。

## 启动

克隆后先运行 `git submodule update --init --recursive`，获取固定版本的上游源码。

Apple Silicon 使用 Colima。首次启动会下载上游镜像、解析模型和 Ollama 模型。

```sh
brew install colima docker docker-compose
colima start medical-ai --vm-type vz --cpu 4 --memory 10 --disk 65
colima ssh --profile medical-ai -- sudo sysctl -w vm.max_map_count=262144
./compose-local up -d
./compose-local ps
./compose-local exec -T ollama ollama pull nomic-embed-text:v1.5
./compose-local exec -T ollama ollama pull qwen2.5:0.5b
```

打开 http://127.0.0.1:8080 注册本地账户。在模型供应商中添加 Ollama 实例，地址填 `http://ollama:11434`。添加 `nomic-embed-text:v1.5` 作为 Embedding 模型，添加 `qwen2.5:0.5b` 作为 Chat 模型，分别设为默认模型。在 API 管理中创建 API Token。

## 验收

```sh
python3 scripts/smoke.py
```

脚本首先用一页合成制度 PDF 核对 Docling 返回的文本和原文位置。将 API Token 通过环境变量 `RAGFLOW_API_TOKEN` 传入后，脚本还会创建独立的测试知识库并验证上传、解析、检索和带出处的问答。测试知识库会保留，便于在页面查看。

停止项目可用 `./compose-local stop`。已有数据保存在 Compose 卷中。

如果容器拉模型时报告 `redirect target not allowed`，从工作区根目录运行 `python3 scripts/import-models.py`。脚本通过宿主机下载官方模型，逐层核对 SHA-256 后导入 Ollama 数据卷。

## 本机实测结果

2026-12-01 在 Apple Silicon 的 Colima 环境中验证通过。

| 验收项 | 结果 |
| --- | --- |
| RAGFlow 服务及依赖 | API 健康检查通过，Web 返回 HTTP 200 |
| Docling 解析 | 返回合成制度条款及原文位置 |
| RAGFlow 调用 Docling | 容器间 `POST /v1/convert/source` 返回 HTTP 200 |
| 索引和检索 | 成功写入 Elasticsearch，检索命中对应条款 |
| 问答引用 | 返回 “The report collection desk closes at 16:45 on Friday. [ID:0]”，引用内容与原条款一致 |
