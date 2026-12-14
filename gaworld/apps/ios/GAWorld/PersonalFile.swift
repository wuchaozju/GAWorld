import Foundation
import PDFKit
import UniformTypeIdentifiers

enum PersonalFile {
    static let types: [UTType] = [.pdf, .plainText, .commaSeparatedText, .json,
                                 UTType(filenameExtension: "md") ?? .plainText]

    enum Failure: LocalizedError {
        case size, unreadable, unsupported
        var errorDescription: String? {
            switch self {
            case .size: "文件过大，请选择 5 MB 以内、最多 60 页的文件。"
            case .unreadable: "没有读到可用文字。请选用 UTF-8 文本或有文字层的未加密 PDF。"
            case .unsupported: "请选择 PDF、TXT、Markdown、CSV 或 JSON 文件。"
            }
        }
    }

    static func load(_ url: URL) async throws -> String {
        let scoped = url.startAccessingSecurityScopedResource()
        defer { if scoped { url.stopAccessingSecurityScopedResource() } }
        let handle = try FileHandle(forReadingFrom: url)
        defer { try? handle.close() }
        let limit = 5 * 1024 * 1024
        guard let bytes = try handle.read(upToCount: limit + 1) else { throw Failure.unreadable }
        guard bytes.count <= limit else { throw Failure.size }
        let content: String
        switch url.pathExtension.lowercased() {
        case "pdf":
            guard let pdf = PDFDocument(data: bytes), !pdf.isLocked else { throw Failure.unreadable }
            guard pdf.pageCount <= 60 else { throw Failure.size }
            var body = ""
            for i in 0..<pdf.pageCount {
                try Task.checkCancellation()
                body += (pdf.page(at: i)?.string ?? "") + "\n"
                guard body.utf8.count <= limit else { throw Failure.size }
            }
            content = body
        case "txt", "md", "markdown", "csv", "json":
            guard let text = String(data: bytes, encoding: .utf8), !text.contains("\0") else {
                throw Failure.unreadable
            }
            content = text
        default: throw Failure.unsupported
        }
        let text = content.trimmingCharacters(in: .whitespacesAndNewlines.union(CharacterSet(charactersIn: "\u{feff}")))
        guard !text.isEmpty else { throw Failure.unreadable }
        return text
    }
}

struct SharedProfile: Decodable, Equatable {
    let agentId: Int
    let revision: Int
    let text: String
}

struct ProfileUpdate: Encodable {
    let boundAgent: Int
    let revision: Int
    let text: String
}
