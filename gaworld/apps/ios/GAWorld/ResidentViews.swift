import SwiftUI

struct HistoryView: View {
    @Environment(TwinStore.self) private var store
    @State private var target: Report?

    var body: some View {
        List {
            if store.pending != nil { PendingRow() }
            Section {
                ForEach(store.history) { report in
                    HStack(alignment: .top, spacing: 14) {
                        Image(systemName: report.activity.display.icon)
                            .foregroundStyle(Color.pine).frame(width: 42, height: 42)
                            .background(Color.paper, in: Circle())
                        VStack(alignment: .leading, spacing: 7) {
                            Text(report.activity.display.name).font(.headline)
                            Text(report.date.formatted(date: .abbreviated, time: .shortened))
                                .font(.caption).foregroundStyle(.secondary)
                            if !report.note.isEmpty { Text(report.note).font(.subheadline) }
                        }
                        Spacer()
                        Button("撤回", systemImage: "ellipsis.circle") { target = report }
                            .labelStyle(.iconOnly).buttonStyle(.borderless)
                            .disabled(store.busy || report.id == store.pending?.id)
                    }.padding(.vertical, 6)
                }
            } header: { Text(store.demo ? "演示记录" : "智能体收到的活动") }
        }
        .navigationTitle("同步记录")
        .overlay {
            if store.history.isEmpty && store.pending == nil {
                ContentUnavailableView("还没有活动", systemImage: "clock", description: Text("从“今日”发送第一条近况。"))
            }
        }
        .refreshable { await store.refresh() }
        .confirmationDialog("撤回这条同步记录？", isPresented: Binding(
            get: { target != nil }, set: { if !$0 { target = nil } }
        ), titleVisibility: .visible, presenting: target) { item in
            Button("撤回记录", role: .destructive) { Task { await store.withdraw(item) } }
        } message: { _ in Text("撤回后将不再出现在有效记录中。原始日志和已形成的记忆仍会保留。") }
    }
}

struct LifeView: View {
    let resident: Resident
    @Environment(TwinStore.self) private var store
    private let metrics = ["emotion": "情绪", "econ_security": "经济安全感", "energy": "精力", "stress": "压力", "mood": "心情", "health": "健康", "happiness": "幸福感",
                           "fatigue": "疲劳", "anxiety": "焦虑", "trust": "信任", "satisfaction": "满意度"]

    var body: some View {
        List {
            Section {
                VStack(alignment: .leading, spacing: 6) {
                    Text(resident.name).font(.title.bold())
                    Text(resident.detail).font(.subheadline)
                }.foregroundStyle(Color.pine)
            } footer: { Text(store.demo ? "演示世界 · 以下为示例数据" : "以下内容来自最近一次仿真。") }
            if let life = store.life {
                if let day = life.personalDay {
                    Section("个人模拟 · 第 \(day.day) 天") {
                        Text(day.text).lineSpacing(5).textSelection(.enabled)
                        if day.fallback { Text("模型未返回有效结果，以上为规则简报。").font(.footnote).foregroundStyle(.secondary) }
                        if !day.state.isEmpty {
                            ForEach(["emotion", "stress", "econ_security"], id: \.self) { key in
                                if let value = day.state[key] {
                                    LabeledContent(metrics[key] ?? key,
                                                   value: value.formatted(.percent.precision(.fractionLength(0))))
                                }
                            }
                        }
                        if !day.memory.isEmpty {
                            Text("最近记忆").font(.subheadline.bold()).foregroundStyle(Color.pine)
                            ForEach(day.memory.indices, id: \.self) { i in Text(day.memory[i]) }
                        }
                    }
                }
                if resident.id >= 0 && (!life.diary.text.isEmpty || life.personalDay == nil) {
                    Section(life.diary.day.map { "城市日记 · 第 \($0) 天" } ?? "日记") {
                        if life.diary.text.isEmpty {
                            Text("还没有日记").foregroundStyle(.secondary)
                        } else {
                            Text(life.diary.text).lineSpacing(6).textSelection(.enabled)
                        }
                    }
                }
                if !life.state.isEmpty {
                    Section("城市仿真状态") {
                        ForEach(life.state.keys.sorted(), id: \.self) { key in
                            LabeledContent(metrics[key] ?? key,
                                           value: (life.state[key] ?? 0).formatted(.number.precision(.fractionLength(0...2))))
                        }
                    }
                }
                ForEach(["short_term_goals", "long_term_goals", "life_goals"], id: \.self) { key in
                    if let goals = life.goals[key], !goals.isEmpty {
                        Section(key == "short_term_goals" ? "近期目标" : key == "long_term_goals" ? "长期目标" : "人生目标") {
                            ForEach(goals.indices, id: \.self) { i in
                                Text([goals[i].title, goals[i].description].compactMap { $0 }.filter { !$0.isEmpty }.joined(separator: "\n"))
                            }
                        }
                    }
                }
            } else { Text("暂无仿真数据，下拉可重试。") }
        }
        .navigationTitle("智能体的一天").navigationBarTitleDisplayMode(.inline)
        .refreshable { await store.refresh() }
    }
}

struct SettingsView: View {
    let resident: Resident
    @Environment(TwinStore.self) private var store
    @State private var exit = false

    var body: some View {
        List {
            Section {
                NavigationLink { LifeView(resident: resident) } label: {
                    Label(resident.name + " · " + resident.badge, systemImage: "person.circle")
                }
                NavigationLink { ProfileView(resident: resident) } label: {
                    Label("个人资料与文件导入", systemImage: "doc.text")
                }
                Button("创建我的分身", systemImage: "person.crop.circle.badge.plus") {
                    store.onboarding = .create
                }.disabled(store.busy || store.pending != nil)
                Button("运行已有智能体", systemImage: "arrow.triangle.2.circlepath") {
                    store.onboarding = .existing
                }.disabled(store.busy || store.pending != nil)
            } footer: {
                Text("更换智能体不会转移原有资料。如需停止原智能体读取，请先在个人资料中清空并同步。")
            }
            if let session = store.session {
                Section("孪生服务") {
                    Text(session.server.absoluteString).font(.footnote)
                    NavigationLink { DevicesView() } label: {
                        Label("配对与设备管理", systemImage: "iphone.gen3")
                    }
                    Button("刷新数据", systemImage: "arrow.clockwise") { Task { await store.refresh() } }
                }
            }
            Section("数据与隐私") {
                Text("日历和提醒事项仅在你点选时读取。发送前可编辑所选内容。App 不采集位置，也不会在后台持续上传。")
                Text("孪生服务会保存确认的内容。开启仿真后，内容可能出现在模型输入、日记和仿真日志中。请只连接可信的服务。")
            }.font(.subheadline)
            Button(store.demo ? "结束演示" : "退出连接", role: .destructive) {
                if store.demo { store.endDemo() } else { exit = true }
            }.disabled(store.busy)
        }
        .navigationTitle("我的")
        .modifier(ExitDialog(show: $exit))
    }
}

struct ExitDialog: ViewModifier {
    @Environment(TwinStore.self) private var store
    @Binding var show: Bool

    func body(content: Content) -> some View {
        content.alert("退出当前设备？", isPresented: $show) {
            Button("退出并解除本机绑定", role: .destructive) { Task { await store.disconnect() } }
            Button("只清除本机凭证", role: .destructive) { store.forgetLocally() }
            Button("取消", role: .cancel) {}
        } message: {
            Text("退出会清除本机凭证和未确认记录。若要保留资料管理权限，请先配对其他设备。已上传内容不会删除。仅清除本机凭证会保留服务器绑定，供离线时使用。")
        }
    }
}

struct DevicesView: View {
    @Environment(TwinStore.self) private var store
    @State private var devices: [Device] = []
    @State private var pairing: String?
    @State private var revoke: Device?

    var body: some View {
        List {
            Section {
                ForEach(devices) { device in
                    VStack(alignment: .leading, spacing: 5) {
                        Text(device.current ? "当前设备" : "设备 · \(device.id.prefix(8))")
                        if let ts = device.connectedAt {
                            Text(Date(timeIntervalSince1970: ts).formatted()).font(.caption).foregroundStyle(.secondary)
                        }
                        if !device.current {
                            Button("断开设备", role: .destructive) { revoke = device }.buttonStyle(.borderless)
                        }
                    }
                }
            }
            Section {
                Button("生成一次性配对码") {
                    Task {
                        guard let api = store.api else { return }
                        await store.perform {
                            let reply: Pairing = try await api.post("pair", [String: String]())
                            pairing = reply.code
                        }
                    }
                }
                if let pairing { Text(pairing).font(.body.monospaced()).textSelection(.enabled) }
            } footer: {
                Text("配对码 10 分钟内有效，重新生成后旧码失效。配对设备可以访问个人空间和已共享资料，请勿转发给他人。")
            }
        }
        .disabled(store.busy)
        .navigationTitle("配对与设备").navigationBarTitleDisplayMode(.inline)
        .task { await load() }
        .refreshable { await load() }
        .alert("断开设备？", isPresented: Binding(
            get: { revoke != nil }, set: { if !$0 { revoke = nil } }
        ), presenting: revoke) { device in
            Button("断开", role: .destructive) { Task { await load(removing: device.id) } }
            Button("取消", role: .cancel) {}
        } message: { _ in Text("这台设备将无法继续使用当前凭证连接。") }
    }

    private func load(removing id: String? = nil) async {
        guard let api = store.api else { return }
        await store.perform {
            if let id { let _: Confirmation = try await api.post("devices/disconnect", ["id": id]) }
            let result: Devices = try await api.get("devices")
            devices = result.devices
        }
    }
}

#Preview("今日") {
    let store = TwinStore()
    RootView().environment(store).task {
        store.startDemo(.existing)
        if let sample = store.roster.first { await store.bind(sample) }
    }
}
