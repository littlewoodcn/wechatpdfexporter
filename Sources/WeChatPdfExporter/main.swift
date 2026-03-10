import AppKit
import Foundation
import SwiftUI

enum ExportMode: String, CaseIterable, Identifiable {
    case clean
    case safari

    var id: String { rawValue }

    var title: String {
        switch self {
        case .clean:
            return "纯净排版"
        case .safari:
            return "Safari 原网页"
        }
    }

    var helpText: String {
        switch self {
        case .clean:
            return "提取公众号正文并重新排版成更适合阅读的 PDF。"
        case .safari:
            return "按 Safari 当前网页样式导出。使用前请先在 Safari 的 Develop 菜单中开启 Allow Remote Automation。"
        }
    }
}

struct AlertState: Identifiable {
    let id = UUID()
    let title: String
    let message: String
}

@MainActor
final class ExportViewModel: ObservableObject {
    @Published var urlsText: String = ""
    @Published var outputFolder: String
    @Published var mode: ExportMode = .clean
    @Published var logText: String = "准备就绪\n"
    @Published var statusText: String = "准备就绪"
    @Published var completedCount: Int = 0
    @Published var totalCount: Int = 0
    @Published var isRunning: Bool = false
    @Published var alertState: AlertState?

    private var process: Process?
    private var outputHandle: FileHandle?
    private var lineBuffer: String = ""
    private var tempInputURL: URL?

    init() {
        let downloadsURL = FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask).first
        let fallbackURL = URL(fileURLWithPath: NSHomeDirectory()).appendingPathComponent("Downloads")
        let baseURL = downloadsURL ?? fallbackURL
        outputFolder = baseURL.appendingPathComponent("WeChatPDFs").path
    }

    var progressValue: Double {
        guard totalCount > 0 else { return 0 }
        return Double(completedCount) / Double(totalCount)
    }

    func chooseFolder() {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.canCreateDirectories = true
        panel.allowsMultipleSelection = false
        panel.prompt = "选择"
        panel.message = "选择 PDF 保存目录"
        panel.directoryURL = URL(fileURLWithPath: outputFolder)

        if panel.runModal() == .OK, let url = panel.url {
            outputFolder = url.path
        }
    }

    func openOutputFolder() {
        let folderURL = URL(fileURLWithPath: outputFolder)
        NSWorkspace.shared.activateFileViewerSelecting([folderURL])
    }

    func startExport() {
        guard !isRunning else { return }

        let urls = extractURLs(from: urlsText)
        guard !urls.isEmpty else {
            alertState = AlertState(title: "缺少链接", message: "请先输入至少一个微信公众号文章链接。")
            return
        }

        let outputURL = URL(fileURLWithPath: outputFolder).standardizedFileURL
        do {
            try FileManager.default.createDirectory(
                at: outputURL,
                withIntermediateDirectories: true,
                attributes: nil
            )
        } catch {
            alertState = AlertState(title: "目录不可用", message: "无法创建输出目录：\(error.localizedDescription)")
            return
        }

        guard let resourceURL = Bundle.main.resourceURL else {
            alertState = AlertState(title: "启动失败", message: "未找到应用资源目录。")
            return
        }

        let runtimeExecutableURL = resourceURL
            .appendingPathComponent("runtime", isDirectory: true)
            .appendingPathComponent("WeChatPdfRuntime", isDirectory: true)
            .appendingPathComponent("WeChatPdfRuntime")

        if !FileManager.default.isExecutableFile(atPath: runtimeExecutableURL.path) {
            alertState = AlertState(title: "启动失败", message: "应用内置导出运行时缺失。")
            return
        }

        let tempFileURL = FileManager.default.temporaryDirectory
            .appendingPathComponent("wechat-pdf-input-\(UUID().uuidString).txt")

        do {
            try urls.joined(separator: "\n").write(to: tempFileURL, atomically: true, encoding: .utf8)
        } catch {
            alertState = AlertState(title: "启动失败", message: "无法创建临时输入文件：\(error.localizedDescription)")
            return
        }

        let pipe = Pipe()
        let process = Process()
        process.executableURL = runtimeExecutableURL
        process.currentDirectoryURL = runtimeExecutableURL.deletingLastPathComponent()
        process.arguments = [
            "--input-file", tempFileURL.path,
            "--output-dir", outputURL.path,
            "--mode", mode.rawValue,
        ]
        process.standardOutput = pipe
        process.standardError = pipe

        lineBuffer = ""
        tempInputURL = tempFileURL
        outputHandle = pipe.fileHandleForReading
        outputHandle?.readabilityHandler = { [weak self] handle in
            let data = handle.availableData
            guard !data.isEmpty else { return }
            let chunk = String(decoding: data, as: UTF8.self)
            Task { @MainActor in
                self?.consumeOutput(chunk)
            }
        }

        process.terminationHandler = { [weak self] task in
            Task { @MainActor in
                self?.handleTermination(task)
            }
        }

        resetRunState(total: urls.count)
        appendLog("开始导出，共 \(urls.count) 篇，输出目录：\(outputURL.path)")

        do {
            try process.run()
            self.process = process
            isRunning = true
            statusText = "正在启动"
        } catch {
            cleanupAfterRun()
            alertState = AlertState(title: "启动失败", message: "无法启动导出进程：\(error.localizedDescription)")
        }
    }

    private func resetRunState(total: Int) {
        totalCount = total
        completedCount = 0
        isRunning = false
        statusText = "准备处理中"
    }

    private func handleTermination(_ task: Process) {
        outputHandle?.readabilityHandler = nil
        outputHandle = nil
        consumeOutput("\n")
        process = nil
        cleanupAfterRun()
        isRunning = false

        if task.terminationStatus != 0 {
            statusText = "导出失败"
            appendLog("导出进程异常退出，状态码：\(task.terminationStatus)")
            alertState = AlertState(
                title: "导出失败",
                message: "应用内部导出进程异常退出，状态码：\(task.terminationStatus)。"
            )
        }
    }

    private func cleanupAfterRun() {
        if let tempInputURL {
            try? FileManager.default.removeItem(at: tempInputURL)
        }
        tempInputURL = nil
    }

    private func consumeOutput(_ chunk: String) {
        lineBuffer += chunk
        let lines = lineBuffer.split(separator: "\n", omittingEmptySubsequences: false)
        guard let last = lines.last else { return }

        for line in lines.dropLast() {
            handleLine(String(line))
        }
        lineBuffer = String(last)
    }

    private func handleLine(_ line: String) {
        guard !line.isEmpty else { return }
        let parts = line.split(separator: "|", omittingEmptySubsequences: false).map(String.init)
        guard let kind = parts.first else {
            appendLog(line)
            return
        }

        switch kind {
        case "START":
            if let totalText = parts[safe: 1], let total = Int(totalText) {
                totalCount = total
                statusText = "准备导出 \(total) 篇"
            }
        case "INFO":
            if let message = parts[safe: 1] {
                appendLog(message)
            }
        case "ITEM":
            if let currentText = parts[safe: 1],
               let current = Int(currentText),
               let totalText = parts[safe: 2],
               let total = Int(totalText) {
                totalCount = total
                completedCount = max(0, current - 1)
                isRunning = true
                let url = parts[safe: 3] ?? ""
                statusText = "处理中 \(current)/\(total)"
                appendLog("[\(current)/\(total)] 正在处理：\(url)")
            }
        case "SUCCESS":
            completedCount = min(totalCount, completedCount + 1)
            if let path = parts[safe: 1] {
                appendLog("完成：\(path)")
            }
        case "ERROR":
            completedCount = min(totalCount, completedCount + 1)
            let url = parts[safe: 1] ?? ""
            let message = parts[safe: 2] ?? "未知错误"
            appendLog("失败：\(url)")
            appendLog("原因：\(message)")
        case "DONE":
            isRunning = false
            let successCount = Int(parts[safe: 1] ?? "") ?? 0
            let failureCount = Int(parts[safe: 2] ?? "") ?? 0
            let outputDir = parts[safe: 3] ?? outputFolder
            completedCount = totalCount
            statusText = "完成，成功 \(successCount) 篇，失败 \(failureCount) 篇"
            appendLog(failureCount == 0 ? "导出结束，全部完成。" : "导出结束，存在失败项目。")
            alertState = AlertState(
                title: "导出完成",
                message: "成功 \(successCount) 篇，失败 \(failureCount) 篇。\n输出目录：\(outputDir)"
            )
        case "FATAL":
            isRunning = false
            let message = parts[safe: 1] ?? "未知错误"
            statusText = "导出失败"
            appendLog(message)
            alertState = AlertState(title: "导出失败", message: message)
        default:
            appendLog(line)
        }
    }

    private func appendLog(_ message: String) {
        logText += message + "\n"
    }

    private func extractURLs(from text: String) -> [String] {
        let pattern = #"https?://\S+"#
        guard let regex = try? NSRegularExpression(pattern: pattern) else {
            return []
        }

        let nsText = text as NSString
        let matches = regex.matches(in: text, range: NSRange(location: 0, length: nsText.length))
        var result: [String] = []
        var seen = Set<String>()
        let punctuation = CharacterSet(charactersIn: "，。,；;）)]")

        for match in matches {
            var value = nsText.substring(with: match.range).trimmingCharacters(in: .whitespacesAndNewlines)
            while let scalar = value.unicodeScalars.last, punctuation.contains(scalar) {
                value.removeLast()
            }
            if !value.isEmpty && !seen.contains(value) {
                seen.insert(value)
                result.append(value)
            }
        }
        return result
    }
}

struct ContentView: View {
    @ObservedObject var model: ExportViewModel

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            VStack(alignment: .leading, spacing: 6) {
                Text("批量保存微信公众号文章为 PDF")
                    .font(.system(size: 28, weight: .bold))
                Text("粘贴一个或多个公众号文章链接，选择保存目录后开始导出。")
                    .foregroundStyle(.secondary)
            }

            VStack(alignment: .leading, spacing: 8) {
                Text("公众号链接")
                    .font(.headline)
                TextEditor(text: $model.urlsText)
                    .font(.system(.body, design: .monospaced))
                    .padding(10)
                    .frame(minHeight: 190)
                    .overlay(
                        RoundedRectangle(cornerRadius: 10)
                            .stroke(Color(nsColor: .separatorColor), lineWidth: 1)
                    )
            }

            VStack(alignment: .leading, spacing: 12) {
                Text("保存文件夹")
                    .font(.headline)

                HStack(spacing: 12) {
                    TextField("选择 PDF 输出目录", text: $model.outputFolder)
                        .textFieldStyle(.roundedBorder)
                    Button("选择文件夹") {
                        model.chooseFolder()
                    }
                }

                HStack(spacing: 16) {
                    Picker("导出模式", selection: $model.mode) {
                        ForEach(ExportMode.allCases) { mode in
                            Text(mode.title).tag(mode)
                        }
                    }
                    .pickerStyle(.segmented)

                    Text(model.mode.helpText)
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
            }

            VStack(alignment: .leading, spacing: 10) {
                ProgressView(value: model.progressValue)
                Text(model.statusText)
                    .font(.footnote)
                    .foregroundStyle(.secondary)
            }

            VStack(alignment: .leading, spacing: 8) {
                Text("运行日志")
                    .font(.headline)
                ScrollView {
                    Text(model.logText)
                        .font(.system(.body, design: .monospaced))
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .textSelection(.enabled)
                        .padding(12)
                }
                .frame(minHeight: 180)
                .background(Color(nsColor: .textBackgroundColor))
                .overlay(
                    RoundedRectangle(cornerRadius: 10)
                        .stroke(Color(nsColor: .separatorColor), lineWidth: 1)
                )
            }

            HStack {
                Button("打开输出文件夹") {
                    model.openOutputFolder()
                }

                Spacer()

                Button(model.isRunning ? "导出中..." : "开始导出") {
                    model.startExport()
                }
                .keyboardShortcut(.defaultAction)
                .disabled(model.isRunning)
            }
        }
        .padding(20)
        .frame(minWidth: 860, minHeight: 680)
        .alert(item: $model.alertState) { alert in
            Alert(
                title: Text(alert.title),
                message: Text(alert.message),
                dismissButton: .default(Text("确定"))
            )
        }
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate {
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        true
    }
}

@main
struct WeChatPdfExporterApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var appDelegate
    @StateObject private var model = ExportViewModel()

    var body: some Scene {
        WindowGroup {
            ContentView(model: model)
        }
    }
}

private extension Array {
    subscript(safe index: Int) -> Element? {
        indices.contains(index) ? self[index] : nil
    }
}
