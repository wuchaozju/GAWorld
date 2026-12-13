import XCTest
import UIKit
@testable import GAWorld

private final class FixtureTransport: URLProtocol {
    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func stopLoading() {}

    override func startLoading() {
        let url = request.url!
        let json: String
        var status = 200
        guard request.value(forHTTPHeaderField: "Authorization") == "Bearer test-only" else {
            client?.urlProtocol(self, didFailWithError: TwinError.status(401))
            return
        }
        switch url.path {
        case "/api/twin/distill":
            if request.timeoutInterval < 120 { status = 400 }
            json = #"{"ok":true,"portrait":{"name":"明","job":"","summary":"","routine":"骑车","thinking":"权衡成本","voice":"","values":"","boundaries":""},"incomplete":false}"#
        case "/api/twin/create":
            json = #"{"ok":true,"agent_id":-8}"#
        case "/api/twin/advance":
            json = #"{"ok":true,"agent_id":-8,"personal_day":{"day":1,"text":"出门骑行","fallback":false,"state":{"stress":0.6},"memory":["骑车"]}}"#
        case "/api/twin/report":
            var body = request.httpBody ?? Data()
            if let input = request.httpBodyStream {
                input.open()
                defer { input.close() }
                var bytes = [UInt8](repeating: 0, count: 1024)
                while true {
                    let count = input.read(&bytes, maxLength: bytes.count)
                    if count <= 0 { break }
                    body.append(contentsOf: bytes.prefix(count))
                }
            }
            let rows = (try? JSONSerialization.jsonObject(with: body)) as? [[String: Any]]
            let packet = rows?.first
            if rows?.count != 1 || packet?["bound_agent"] as? Int != 7 || packet?["loc"] != nil
                || packet?["report_id"] == nil || packet?["action_tag"] as? String != "study"
                || packet?["note"] as? String != "日程" || packet?["tz_offset"] == nil {
                status = 400
            }
            json = #"{"ok":true,"accepted":0,"duplicates":1}"#
        case "/api/twin/agents":
            json = #"{"ok":true,"agents":[{"id":7,"name":"林","age":"27","job":"教师","taken":false,"simulated":true}],"current":null}"#
        case "/api/twin/reports":
            json = #"{"ok":true,"agent_id":7,"reports":[{"report_id":"one","ts":1000.2,"tz_offset":480,"action_tag":"study","note":"日程"}]}"#
        case "/api/twin/shared-profile":
            status = request.httpMethod == "GET" ? 200 : 409
            json = #"{"ok":true,"agent_id":7,"revision":2,"text":"每天散步"}"#
        default:
            status = 401
            json = #"{"ok":false}"#
        }
        let response = HTTPURLResponse(url: url, statusCode: status, httpVersion: nil, headerFields: nil)!
        client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
        client?.urlProtocol(self, didLoad: Data(json.utf8))
        client?.urlProtocolDidFinishLoading(self)
    }
}

final class TwinTests: XCTestCase {
    private var api: TwinAPI {
        let config = URLSessionConfiguration.ephemeral
        config.protocolClasses = [FixtureTransport.self]
        return TwinAPI(base: URL(string: "https://twin.example.org")!, token: "test-only",
                       session: URLSession(configuration: config))
    }

    func testOnlyTrustedTransport() throws {
        for value in ["ftp://example.com", "https://user:pass@domain", "http://192.168.1.1",
                      "https://example.com/?token=x", "https://example.com/#x", ""] {
            XCTAssertThrowsError(try TwinAPI.endpoint(value))
        }
        XCTAssertEqual(try TwinAPI.endpoint(" https://example.org/test ").path, "/test")
    }

    func testBoundReportAndReplay() async throws {
        let report = Report(to: 7, activity: .study, note: " 日程 ")
        let copy = try JSONDecoder().decode(Report.self, from: JSONEncoder().encode(report))
        XCTAssertEqual(copy, report)
        try await api.send(copy, to: 7)
        do {
            try await api.send(copy, to: 8)
            XCTFail("Wrong recipient")
        } catch { XCTAssertEqual(error as? TwinError, .changed) }
    }

    func testDecodeAndRevisionConflict() async throws {
        let agents: Roster = try await api.get("agents")
        XCTAssertNil(agents.current)
        XCTAssertEqual(agents.agents.first?.id, 7)
        let history: History = try await api.get("reports")
        XCTAssertEqual(history.reports.first?.activity, .study)
        let shared: SharedProfile = try await api.get("shared-profile")
        XCTAssertEqual(shared.text, "每天散步")
        do {
            let _: SharedProfile = try await api.post("shared-profile", ProfileUpdate(boundAgent: 7, revision: 1, text: "旧版本"))
            XCTFail("Conflict must require review")
        } catch { XCTAssertEqual(error as? TwinError, .status(409)) }
    }

    func testImportTextAndLimits() async throws {
        for ext in ["txt", "md", "csv", "json"] {
            let file = URL.temporaryDirectory.appending(path: UUID().uuidString + "." + ext)
            defer { try? FileManager.default.removeItem(at: file) }
            try Data("\u{feff}喜欢阅读\n".utf8).write(to: file)
            let text = try await PersonalFile.load(file)
            XCTAssertEqual(text, "喜欢阅读")
            try Data(count: 5 * 1024 * 1024 + 1).write(to: file)
            do {
                _ = try await PersonalFile.load(file)
                XCTFail("Oversized file")
            } catch { XCTAssertTrue(error is PersonalFile.Failure) }
        }
    }

    @MainActor
    func testReadPDF() async throws {
        let url = URL.temporaryDirectory.appending(path: UUID().uuidString + ".pdf")
        defer { try? FileManager.default.removeItem(at: url) }
        let pdf = UIGraphicsPDFRenderer(bounds: CGRect(x: 0, y: 0, width: 400, height: 500))
        try pdf.writePDF(to: url) { page in
            page.beginPage()
            ("Daily habits" as NSString).draw(at: CGPoint(x: 32, y: 32), withAttributes: nil)
        }
        let text = try await PersonalFile.load(url)
        XCTAssertTrue(text.contains("Daily habits"))
    }

    @MainActor
    func testDemoNeverPersists() async {
        let state = TwinStore()
        state.startDemo(.existing)
        await state.bind(state.roster[0])
        XCTAssertNil(state.api)
        let report = Report(to: 31, activity: .work, note: "测试")
        await state.transmit(report)
        await state.transmit(report)
        XCTAssertEqual(state.history.filter { $0.id == report.id }.count, 1)
        await state.withdraw(report)
        XCTAssertFalse(state.history.contains(report))
        state.endDemo()
        XCTAssertFalse(state.connected)
        XCTAssertTrue(state.history.isEmpty)
    }

    func testDistillCreateAndAdvanceContracts() async throws {
        let preview: Distillation = try await api.post("distill", ["name":"明", "text":"爱骑车"])
        XCTAssertTrue(preview.portrait.valid)
        XCTAssertFalse(preview.incomplete)
        var portrait = preview.portrait
        portrait.routine = "骑车上班"
        let creation = Creation(portrait: portrait, requestId: UUID())
        let reply: BindingReply = try await api.post("create", creation)
        XCTAssertEqual(reply.agentId, -8)
        let request = DayRequest(boundAgent: reply.agentId, day: 1)
        let encoder = JSONEncoder()
        encoder.keyEncodingStrategy = .convertToSnakeCase
        let body = try JSONSerialization.jsonObject(with: encoder.encode(creation)) as? [String: Any]
        XCTAssertNotNil(body?["request_id"])
        XCTAssertEqual((body?["portrait"] as? [String: String])?["routine"], "骑车上班")
        let day: DayReply = try await api.post("advance", request)
        XCTAssertEqual(day.personalDay.day, 1)
        XCTAssertEqual(day.personalDay.memory, ["骑车"])
        XCTAssertFalse(day.personalDay.fallback)
    }

    @MainActor
    func testFirstRunAndSwitchingKeepPrivateDataSeparate() async throws {
        let store = TwinStore()
        store.startDemo(.create)
        XCTAssertNil(store.resident)
        XCTAssertFalse(Portrait(name: "林", job: "店主").valid)
        XCTAssertFalse(Portrait(name: "林", summary: String(repeating: "字", count: 601)).valid)
        let profile = Portrait(name: "林", routine: "早跑", thinking: "量力而行")
        await store.createAndRun(profile, requestId: UUID())
        let twin = try XCTUnwrap(store.resident)
        XCTAssertLessThan(twin.id, 0)
        XCTAssertNil(store.onboarding)
        XCTAssertEqual(store.life?.personalDay?.day, 1)
        await store.transmit(Report(to: twin.id, activity: .study, note: "仅分身"))
        let city = try XCTUnwrap(store.roster.first { $0.id == 31 })
        await store.bind(city)
        XCTAssertTrue(store.history.isEmpty)
        XCTAssertEqual(store.life?.personalDay?.day, 1)
        await store.advance()
        XCTAssertEqual(store.life?.personalDay?.day, 2)
        await store.bind(twin)
        XCTAssertEqual(store.life?.personalDay?.day, 2)
        XCTAssertEqual(store.history.first?.note, "仅分身")
        store.endDemo()
        XCTAssertTrue(store.roster.isEmpty)
        XCTAssertNil(store.life)
    }
}
