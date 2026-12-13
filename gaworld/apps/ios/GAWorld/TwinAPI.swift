import Foundation

enum Activity: String, CaseIterable, Codable, Identifiable {
    case work, study, commute, meal, rest, exercise, social, shopping, errand, other

    var id: String { rawValue }
    var display: (name: String, icon: String) {
        switch self {
        case .work: ("工作", "briefcase")
        case .study: ("学习", "book")
        case .commute: ("通勤", "tram")
        case .meal: ("用餐", "fork.knife")
        case .rest: ("休息", "cup.and.saucer")
        case .exercise: ("运动", "figure.run")
        case .social: ("社交", "person.2")
        case .shopping: ("购物", "bag")
        case .errand: ("办事", "checklist")
        case .other: ("其他", "ellipsis.circle")
        }
    }
}

struct Resident: Codable, Identifiable, Equatable {
    let id: Int
    let name, age, job: String
    let simulated, taken: Bool

    var badge: String { id < 0 ? "私人分身" : "#\(id)" }
    var detail: String {
        [job, age.isEmpty ? "" : "\(age) 岁", badge].filter { !$0.isEmpty }.joined(separator: " · ")
    }
}

struct Report: Codable, Identifiable, Equatable {
    let reportId: String
    let boundAgent: Int?
    let ts: Double
    let tzOffset: Int
    let actionTag: String
    let note: String

    var id: String { reportId }
    var activity: Activity { Activity(rawValue: actionTag) ?? .other }
    var date: Date { Date(timeIntervalSince1970: ts) }

    init(to agent: Int, activity: Activity, note: String, date: Date = .now) {
        reportId = UUID().uuidString
        boundAgent = agent
        ts = date.timeIntervalSince1970
        tzOffset = TimeZone.current.secondsFromGMT(for: date) / 60
        actionTag = activity.rawValue
        self.note = note.trimmingCharacters(in: .whitespacesAndNewlines)
    }
}

struct Life: Decodable {
    struct Diary: Decodable {
        let day: Int?
        let text: String
    }
    struct Goal: Decodable {
        let title: String?
        let description: String?
    }
    let agentId: Int
    let diary: Diary
    let goals: [String: [Goal]]
    let state: [String: Double]
    var personalDay: PersonalDay? = nil
}

struct PersonalDay: Decodable {
    let day: Int
    let text: String
    let fallback: Bool
    let state: [String: Double]
    let memory: [String]
}

struct Portrait: Codable, Equatable {
    var name = "", job = "", summary = "", routine = ""
    var thinking = "", voice = "", values = "", boundaries = ""

    var valid: Bool {
        let parts = [name, job, summary, routine, thinking, voice, values, boundaries]
        let limits = [40, 100, 600, 600, 1200, 600, 600, 600]
        return !name.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            && parts.dropFirst(2).contains { !$0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }
            && zip(parts, limits).allSatisfy { $0.unicodeScalars.count <= $1 }
    }
}

struct Distillation: Decodable {
    let portrait: Portrait
    let incomplete: Bool
}
struct Creation: Encodable {
    let portrait: Portrait
    let requestId: UUID
}
struct DayRequest: Encodable {
    let boundAgent: Int
    let day: Int
}
struct DayReply: Decodable {
    let agentId: Int
    let personalDay: PersonalDay
}

struct Roster: Decodable {
    let agents: [Resident]
    let current: Int?
}

struct History: Decodable {
    let agentId: Int
    let reports: [Report]
}

struct Identity: Decodable {
    let agentId: Int
    let label: String
}

struct Receipt: Decodable {
    let accepted, duplicates: Int
}

struct Device: Decodable, Identifiable {
    let id: String
    let current: Bool
    let connectedAt: Double?
}

struct Devices: Decodable { let devices: [Device] }
struct Pairing: Decodable { let code: String }
struct Confirmation: Decodable { let ok: Bool }
struct Authorization: Decodable { let token: String }
struct BindingReply: Decodable { let agentId: Int }

enum TwinError: LocalizedError, Equatable {
    case badAddress, invalidResponse, changed, keychain, denied, empty
    case status(Int)

    var errorDescription: String? {
        switch self {
        case .badAddress: "请填写完整的 HTTPS 孪生服务地址，不要附带账号、参数或片段。"
        case .invalidResponse: "孪生服务返回了无法识别的数据，请核对服务地址和版本。"
        case .changed: "绑定已变更。本次未向新智能体转发，请刷新后确认。"
        case .keychain: "无法访问本机钥匙串，请解锁后重试。"
        case .denied: "没有读取权限。你可以在系统设置中授权，也可以直接手写。"
        case .empty: "暂无可导入的内容。"
        case .status(401): "设备授权已失效。请退出并重新连接。"
        case .status(403): "邀请码或配对码无效，请核对后重试。"
        case .status(409): "绑定、版本或模拟天数发生变化，请刷新后重试。"
        case .status(429): "模型正忙，请稍后重试。"
        case .status(422): "材料不足，请补充具体事例或手动整理画像。"
        case .status(404): "未找到对应内容，请检查孪生服务地址并刷新。"
        case .status(let code): "服务器暂时无法处理请求（\(code)）。"
        }
    }
}

// Redirects must never forward a pairing code or personal data to another endpoint.
private final class NoRedirect: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest,
                    completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

struct TwinAPI {
    let base: URL
    let token: String?
    var session: URLSession = TwinAPI.transport

    private static let transport: URLSession = {
        let config = URLSessionConfiguration.ephemeral
        config.httpShouldSetCookies = false
        config.urlCache = nil
        config.timeoutIntervalForRequest = 15
        return URLSession(configuration: config, delegate: NoRedirect(), delegateQueue: nil)
    }()

    static func endpoint(_ text: String) throws -> URL {
        let address = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let parts = URLComponents(string: address), let host = parts.host, !host.isEmpty,
              parts.user == nil, parts.password == nil, parts.query == nil, parts.fragment == nil,
              let url = parts.url else { throw TwinError.badAddress }
        if parts.scheme?.lowercased() == "https" { return url }
        #if DEBUG && targetEnvironment(simulator)
        if parts.scheme == "http", ["127.0.0.1", "localhost", "[::1]"].contains(host.lowercased()) {
            return url
        }
        #endif
        throw TwinError.badAddress
    }

    func get<T: Decodable>(_ path: String) async throws -> T {
        try await request(path, body: nil)
    }

    func post<T: Decodable>(_ path: String, _ payload: some Encodable) async throws -> T {
        let encoder = JSONEncoder()
        encoder.keyEncodingStrategy = .convertToSnakeCase
        return try await request(path, body: encoder.encode(payload))
    }

    func send(_ report: Report, to resident: Int) async throws {
        guard report.boundAgent == resident else { throw TwinError.changed }
        let receipt: Receipt = try await post("report", [report])
        guard (receipt.accepted == 1 && receipt.duplicates == 0)
                || (receipt.duplicates == 1 && receipt.accepted == 0) else {
            throw TwinError.invalidResponse
        }
    }

    private func request<T: Decodable>(_ route: String, body: Data?) async throws -> T {
        var request = URLRequest(url: base.appending(path: "api/twin").appending(path: route))
        if route == "distill" { request.timeoutInterval = 480 }
        if route == "advance" { request.timeoutInterval = 120 }
        request.httpMethod = body == nil ? "GET" : "POST"
        request.httpBody = body
        if body != nil { request.setValue("application/json", forHTTPHeaderField: "Content-Type") }
        if let token { request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization") }
        let (data, response) = try await session.data(for: request)
        guard let http = response as? HTTPURLResponse else { throw TwinError.invalidResponse }
        guard http.statusCode == 200 else { throw TwinError.status(http.statusCode) }
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        guard let result = try? decoder.decode(T.self, from: data),
              (try? decoder.decode(Confirmation.self, from: data))?.ok == true else {
            throw TwinError.invalidResponse
        }
        return result
    }
}
