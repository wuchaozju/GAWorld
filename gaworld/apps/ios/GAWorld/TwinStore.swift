import Foundation
import Observation

@Observable @MainActor
final class TwinStore {
    private(set) var session: Session?
    private(set) var resident: Resident?
    private(set) var roster: [Resident] = []
    private(set) var history: [Report] = []
    private(set) var life: Life?
    private(set) var busy = false
    private(set) var demo = false
    private(set) var initialized = false
    var onboarding: StartPath?
    private var samples: [Int: Portrait] = [:]
    private var sampleDays: [Int: PersonalDay] = [:]
    private var sampleProfiles: [Int: SharedProfile] = [:]
    private var sampleReports: [Int: [Report]] = [:]
    var problem: String?
    var notice: String?
    var demoProfile = SharedProfile(agentId: 31, revision: 0, text: "")

    var connected: Bool { session != nil || demo }
    var pending: Report? { session?.pending }
    var api: TwinAPI? { session.map { TwinAPI(base: $0.server, token: $0.token) } }

    func perform(_ operation: () async throws -> Void) async {
        guard !busy else { return }
        busy = true
        problem = nil
        notice = nil
        defer { busy = false }
        do {
            try await operation()
        } catch {
            if !Task.isCancelled { problem = error.localizedDescription }
        }
    }

    func restore() async {
        guard !initialized else { return }
        await perform {
            defer { initialized = true }
            session = try SessionVault.read()
            if let session {
                _ = try TwinAPI.endpoint(session.server.absoluteString)
                try await load()
            }
        }
    }

    func connect(server: String, code: String, mode: StartPath) async {
        await perform {
            let base = try TwinAPI.endpoint(server)
            let client = TwinAPI(base: base, token: nil)
            let auth: Authorization = try await client.post("auth", ["code": code.trimmingCharacters(in: .whitespacesAndNewlines)])
            guard !auth.token.isEmpty else { throw TwinError.invalidResponse }
            try persist(Session(server: base, token: auth.token))
            onboarding = mode
            try await load()
        }
    }

    private func persist(_ value: Session?) throws {
        try SessionVault.save(value)
        session = value
    }

    func forgetLocally() {
        guard !busy else { return }
        do {
            try persist(nil)
            onboarding = nil
            roster = []
            select(nil)
            problem = nil
        } catch { problem = error.localizedDescription }
    }

    func disconnect() async {
        guard let api else { return }
        await perform {
            do {
                let _: Confirmation = try await api.post("logout", [String: String]())
            } catch TwinError.status(401) {
                // A revoked credential can safely be discarded locally.
            }
            try persist(nil)
            onboarding = nil
            roster = []
            select(nil)
        }
    }

    func endDemo() {
        guard demo, !busy else { return }
        onboarding = nil
        samples = [:]
        sampleDays = [:]
        sampleProfiles = [:]
        sampleReports = [:]
        roster = []
        demo = false
        demoProfile = SharedProfile(agentId: 31, revision: 0, text: "")
        select(nil)
        problem = nil
    }

    private func select(_ agent: Resident?) {
        if resident?.id != agent?.id {
            if demo, let agent {
                if let previous = resident {
                    sampleProfiles[previous.id] = demoProfile
                    sampleReports[previous.id] = history
                }
                demoProfile = sampleProfiles[agent.id] ?? SharedProfile(agentId: agent.id, revision: 0, text: "")
                history = sampleReports[agent.id] ?? []
            } else {
                history = []
            }
            life = nil
            notice = nil
        }
        resident = agent
    }

    func refresh() async {
        guard !demo else { return }
        await perform { try await load() }
    }

    private func load() async throws {
        guard let api else { return }
        let result: Roster = try await api.get("agents")
        roster = result.agents
        guard let current = result.current else {
            select(nil)
            return
        }
        if let chosen = roster.first(where: { $0.id == current }) {
            select(chosen)
        } else {
            select(nil)
            let profile: Identity = try await api.get("profile")
            guard profile.agentId == current else { throw TwinError.changed }
            select(Resident(id: current, name: profile.label, age: "", job: "", simulated: false, taken: false))
        }
        try await loadDetails(api, current)
    }

    private func loadDetails(_ api: TwinAPI, _ id: Int) async throws {
        let response: History = try await api.get("reports")
        guard response.agentId == id else { throw TwinError.changed }
        history = response.reports
        let result: Life = try await api.get("life")
        guard result.agentId == id else { throw TwinError.changed }
        life = result
    }

    func startDemo(_ mode: StartPath) {
        guard !busy && session == nil else { return }
        demo = true
        initialized = true
        roster = [
            Resident(id: 31, name: "林知夏", age: "29", job: "城市规划师", simulated: true, taken: false),
            Resident(id: 12, name: "陈远", age: "35", job: "中学教师", simulated: true, taken: false),
            Resident(id: 26, name: "叶青", age: "32", job: "咖啡店主", simulated: true, taken: false)
        ]
        onboarding = mode
    }

    func distill(name: String, text: String) async -> Distillation? {
        var result: Distillation?
        await perform {
            guard let api else { throw TwinError.changed }
            do {
                result = try await api.post("distill", ["name": name, "text": text])
            } catch TwinError.status(503) {
                problem = "蒸馏服务暂不可用，请检查服务器上的 Ollama 模型，或选择手动整理画像。"
            }
        }
        return result
    }

    func createAndRun(_ portrait: Portrait, requestId: UUID) async {
        guard portrait.valid, pending == nil else { return }
        await perform {
            let id: Int
            if demo {
                id = -1 - samples.count
                samples[id] = portrait
            } else if let api {
                let reply: BindingReply = try await api.post("create", Creation(portrait: portrait, requestId: requestId))
                guard reply.agentId < 0 else { throw TwinError.invalidResponse }
                id = reply.agentId
            } else { throw TwinError.changed }
            let agent = Resident(id: id, name: portrait.name, age: "", job: portrait.job, simulated: false, taken: false)
            roster.removeAll { $0.id == id }
            roster.insert(agent, at: 0)
            try await beginRun(agent)
        }
    }

    func bind(_ agent: Resident) async {
        guard !agent.taken, pending == nil else { return }
        await perform {
            if let api {
                let reply: BindingReply = try await api.post("bind", ["agent_id": agent.id])
                guard reply.agentId == agent.id else { throw TwinError.changed }
            } else if !demo { throw TwinError.changed }
            try await beginRun(agent)
        }
    }

    private func beginRun(_ agent: Resident) async throws {
        select(agent)
        // Once binding succeeds, a failed run can be retried from Today.
        defer { onboarding = nil }
        if let api { try await loadDetails(api, agent.id) }
        try await nextDay(agent)
    }

    func advance() async {
        guard let resident else { return }
        await perform {
            if life == nil, let api { try await loadDetails(api, resident.id) }
            try await nextDay(resident)
        }
    }

    private func nextDay(_ agent: Resident) async throws {
        if demo {
            let day = (sampleDays[agent.id]?.day ?? 0) + 1
            let description = sampleSummary(for: agent, day: day)
            let result = PersonalDay(day: day, text: description, fallback: false, state: [:], memory: [])
            sampleDays[agent.id] = result
            life = Life(agentId: agent.id, diary: .init(day: nil, text: ""), goals: [:], state: [:], personalDay: result)
        } else if let api, let current = life, current.agentId == agent.id {
            let target = (current.personalDay?.day ?? 0) + 1
            let reply: DayReply = try await api.post("advance", DayRequest(boundAgent: agent.id, day: target))
            guard reply.agentId == agent.id, reply.personalDay.day == target else { throw TwinError.changed }
            life?.personalDay = reply.personalDay
        } else { throw TwinError.changed }
    }

    func transmit(_ report: Report) async {
        await perform {
            guard let resident, resident.id == report.boundAgent else { throw TwinError.changed }
            if let api, var active = session {
                guard active.pending == nil || active.pending == report else { throw TwinError.changed }
                active.pending = report
                try persist(active)
                try await api.send(report, to: resident.id)
                active.pending = nil
                try persist(active)
            } else if !demo {
                throw TwinError.changed
            }
            if !history.contains(where: { $0.id == report.id }) {
                history.append(report)
                history.sort { $0.ts > $1.ts }
            }
            notice = demo ? "已加入演示记录，仅本机可见" : "已同步给 \(resident.name)"
        }
    }

    func discardPending() {
        guard !busy, var active = session else { return }
        do {
            active.pending = nil
            try persist(active)
        } catch {
            problem = error.localizedDescription
        }
    }

    func withdraw(_ report: Report) async {
        await perform {
            if let api {
                let _: Confirmation = try await api.post("amend", [
                    "target": report.id, "op": "delete", "amend_id": UUID().uuidString
                ])
            }
            history.removeAll { $0.id == report.id }
        }
    }

    private func sampleSummary(for agent: Resident, day: Int) -> String {
        if let sample = samples[agent.id] {
            let fragments = [sample.routine, sample.thinking, sample.values, sample.voice, sample.summary, sample.boundaries]
                .filter { !$0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }
            let detail = fragments[(day - 1) % fragments.count]
            if detail == "早上骑车上班，午休时到河边画一张速写。" {
                return "骑车上班时看到河边的柳树抽了新芽。午休带上速写本，趁阳光还在水面上，画下了那一抹绿。"
            }
            return String(detail.prefix(140))
        }
        let entries: [String]
        switch agent.id {
        case 12: entries = ["上午和学生讨论社区调查，下午把他们关心的问题整理成了下节课的提纲。",
                            "今天带学生走访社区。大家发现，同一条路在老人和孩子眼里完全不同。"]
        case 26: entries = ["今天试了新豆子，常客更喜欢偏酸的口感。我决定周末办一场小型品鉴。",
                            "给周末的品鉴挑了三支豆子。打算先让大家盲品，再聊产地对风味的影响。"]
        default: entries = ["沿河岸走访时，我听到好几位老人想在树荫下歇脚。下午把长椅加进了改造草图。",
                            "拿着昨天的草图去了社区。听过居民的建议，我把长椅往树下移了几步，又留出轮椅通行的位置。"]
        }
        return entries[(day - 1) % entries.count]
    }
}
