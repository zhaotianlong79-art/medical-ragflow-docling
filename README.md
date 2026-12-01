# RAGFlow + Docling

一个用于文档解析、知识库检索和带引用问答的本地项目。Docling Serve 解析 PDF，RAGFlow 负责切片、索引和检索，Elasticsearch 存储索引，Ollama 提供 Embedding 和聊天模型。部署配置和版本选择见 [DECISIONS.md](DECISIONS.md)。

## 轻量 Docker 部署

轻量版是一个独立的文档检索 API。它使用 Docling 的原生 PDF 文本提取和 SQLite 全文索引，单容器运行。支持上传带文本层的 PDF、按页切片、检索原文并返回页码。扫描件 OCR、表格结构识别、向量检索和生成式问答使用下文的完整部署。

```sh
docker compose -f compose.lite.yml up -d --build
curl -fsS http://127.0.0.1:8090/health
curl -fsS -X POST http://127.0.0.1:8090/documents \
  -H 'Content-Type: application/pdf' --data-binary @lite/example.pdf
curl -fsSG http://127.0.0.1:8090/search --data-urlencode 'q=report collection'
```

启动后可在 [API 文档](http://127.0.0.1:8090/docs) 试用接口。默认监听本机 8090 端口，索引保存在 Docker 命名卷中。镜像可用 `docker save ragflow-docling-lite:0.1.0 -o ragflow-docling-lite.tar` 导出，接收方用 `docker load -i ragflow-docling-lite.tar` 导入，并用 `docker compose -f compose.lite.yml up -d --no-build` 启动。

预构建镜像目前已在 Apple Silicon 的 `linux/arm64` 环境验证。其他架构可以用上方命令在目标机器上构建。

## 完整部署

克隆仓库即可获得集成配置和源码。

- [RAGFlow 源码](upstream/ragflow)
- [Docling 源码](upstream/docling)
- [Docling Serve 源码](upstream/docling-serve)

```sh
git clone https://github.com/zhaotianlong79-art/medical-ragflow-docling.git
cd medical-ragflow-docling
```

在 Apple Silicon 上，可以使用 Colima 启动 Docker 环境。首次启动需要下载容器镜像和模型。

```sh
brew install colima docker docker-compose
colima start medical-ai --vm-type vz --cpu 4 --memory 10 --disk 65
colima ssh --profile medical-ai -- sudo sysctl -w vm.max_map_count=262144
./compose-local up -d
./compose-local ps
./compose-local exec -T ollama ollama pull nomic-embed-text:v1.5
./compose-local exec -T ollama ollama pull qwen2.5:0.5b
```

打开 [RAGFlow](http://127.0.0.1:8080) 并注册本地账户。在模型供应商设置里添加 Ollama 实例，地址填 `http://ollama:11434`。将 `nomic-embed-text:v1.5` 设为默认 Embedding 模型，将 `qwen2.5:0.5b` 设为默认聊天模型。

如果容器下载模型时报告 `redirect target not allowed`，在项目根目录运行 `python3 scripts/import-models.py`，通过宿主机下载并校验模型，再导入 Ollama。

## 验证

```sh
python3 scripts/smoke.py
```

脚本使用一份示例 PDF 检查 Docling 返回的文本和原文位置。在 RAGFlow 的 API 管理中创建令牌，并通过环境变量 `RAGFLOW_API_TOKEN` 传给脚本，即可继续验证上传、索引、检索和带引用的问答。脚本会保留测试知识库，方便在网页中查看。

用 `./compose-local stop` 停止服务。数据保存在 Compose 卷中。
