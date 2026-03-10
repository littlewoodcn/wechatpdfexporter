# 微信公众号 PDF 导出器

这个项目现在包含一个本地 mac 桌面应用，可以把一个或多个微信公众号文章链接保存成 PDF。

## 功能

- 支持一次粘贴一个或多个公众号文章链接
- 支持选择 PDF 保存目录
- 支持两种导出模式
  - `纯净排版`：提取正文并重新排版成更干净的 PDF
  - `Safari 原网页`：使用 Safari 直接打印当前网页样式

## 本地运行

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
