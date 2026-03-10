# 微信公众号 PDF 导出器

A local macOS app for exporting WeChat Official Account articles to PDF.

这个项目现在包含一个本地 mac 桌面应用，可以把一个或多个微信公众号文章链接保存成 PDF。

## 功能

- 支持一次粘贴一个或多个公众号文章链接
- 支持选择 PDF 保存目录
- 支持两种导出模式
  - `纯净排版`：提取正文并重新排版成更干净的 PDF
  - `Safari 原网页`：使用 Safari 直接打印当前网页样式

## 本地运行

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

如果你只想直接体验打包后的应用：

```bash
./build_mac_app.sh --arch x64
open dist/WeChatPdfExporter.app
```

## 打包成 mac App

构建 Intel Mac 版本：

```bash
./build_mac_app.sh --arch x64
```

构建 Apple Silicon 版本：

```bash
./build_mac_app.sh --arch arm64
```

输出位置：

```text
dist/WeChatPdfExporter.app
dist/WeChatPdfExporter-mac-<intel|apple-silicon>.zip
```

说明：

- 这是一个本地 `.app` bundle，界面保持原生 SwiftUI，导出逻辑仍复用 Python 脚本。
- App 内已打包导出运行时，目标机器不需要额外安装 Python。
- 如果在 Apple Silicon 机器上构建 Intel 版，需要先安装 Rosetta 2。
- `Safari 原网页` 模式需要先在 Safari 的 `Develop -> Allow Remote Automation` 打开远程自动化。

## 开源协作

- 许可证：[`MIT`](./LICENSE)
- 贡献说明：[`CONTRIBUTING.md`](./CONTRIBUTING.md)
- 行为准则：[`CODE_OF_CONDUCT.md`](./CODE_OF_CONDUCT.md)
- 安全问题：[`SECURITY.md`](./SECURITY.md)

问题分类建议：

- `Issues`：可复现的 bug、明确的功能请求
- `Discussions`：使用问题、配置帮助、尚未成型的想法

## 合规使用

请仅导出你有权访问、保存和处理的内容，并自行遵守适用的版权、隐私和平台规则。
这个项目用于个人归档、研究和合法的内容处理场景，不承诺适用于任何违反平台条款或版权限制的用途。
