# RAGFlow + Docling

一个用于文档解析、知识库检索和带引用问答的本地项目。Docling Serve 解析 PDF，RAGFlow 负责切片、索引和检索，Elasticsearch 存储索引，Ollama 提供 Embedding 和聊天模型。部署配置和版本选择见 [DECISIONS.md](DECISIONS.md)。

## 合并镜像部署

`ragflow-docling-combined:0.2.0` 在一个容器中运行 RAGFlow 和轻量 Docling。RAGFlow 通过容器内的 `127.0.0.1:5001` 调用 Docling 解析 PDF，再切片、索引和检索。Compose 启动 RAGFlow 所需的数据库、搜索、对象存储和消息队列。模型可以连接已有服务，或用下方的 Ollama 配置。

```sh
export COMPOSE_PROFILES=elasticsearch,cpu,metadata-mysql
docker compose -f compose.lite.yml up -d --build --wait
```

打开 [RAGFlow](http://127.0.0.1:8080)，配置可用的 Embedding 和聊天模型。在 General 知识库中把 PDF 解析器设为 Docling，上传 `lite/example.pdf`，检索 `When does the report collection desk close on Friday?`。预期命中第 1 页的 `16:45` 条款。

如果需要 Compose 同时启动 Ollama，运行前把 `COMPOSE_PROFILES` 设置为 `elasticsearch,cpu,metadata-mysql,local-model`，再按完整部署中的模型步骤下载和配置模型。模型下载命令使用 `docker compose -f compose.lite.yml exec ollama`。

导出与导入镜像：

```sh
docker save ragflow-docling-combined:0.2.0 | gzip > ragflow-docling-combined.tar.gz
docker load -i ragflow-docling-combined.tar.gz
docker compose -f compose.lite.yml up -d --no-build --wait
```

轻量解析器支持带文本层的 PDF，并返回文本、页码和区域坐标。扫描件 OCR 和表格结构识别使用完整部署。合并版与完整部署共享服务名和端口，在同一台机器上切换时，可先用原先的 Compose 文件执行 `stop`，保留数据卷。只需要原生 PDF 提取和 SQLite 检索时，可使用 `compose.extract.yml`。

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
