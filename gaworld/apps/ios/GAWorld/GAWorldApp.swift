import SwiftUI

@main
struct GAWorldApp: App {
    @State private var store = TwinStore()
    @Environment(\.scenePhase) private var phase

    var body: some Scene {
        WindowGroup {
            RootView()
                .environment(store)
                .tint(.pine)
                .task { await store.restore() }
                .overlay {
                    if phase != .active {
                        Color.paper.ignoresSafeArea().overlay { Wordmark() }
                    }
                }
        }
    }
}

struct RootView: View {
    @Environment(TwinStore.self) private var store

    var body: some View {
        Group {
            if !store.initialized {
                ProgressView("正在连接…")
            } else if store.connected && (store.onboarding != nil || store.resident == nil) {
                NavigationStack {
                    if store.onboarding == .create {
                        InterviewView()
                    } else {
                        RosterView()
                    }
                }.id(store.onboarding)
            } else if let resident = store.resident {
                TabView {
                    NavigationStack { TodayView(resident: resident) }
                        .tabItem { Label("今日", systemImage: "sun.max") }
                    NavigationStack { HistoryView() }
                        .tabItem { Label("记录", systemImage: "clock.arrow.circlepath") }
                    NavigationStack { SettingsView(resident: resident) }
                        .tabItem { Label("我的", systemImage: "person.crop.circle") }
                }
                .id(resident.id)
            } else {
                NavigationStack { StartView() }
            }
        }
        .overlay(alignment: .top) {
            if store.busy && store.initialized {
                ProgressView().padding(12).background(.regularMaterial, in: Circle())
            }
        }
        .alert("暂时无法完成", isPresented: Binding(
            get: { store.problem != nil }, set: { if !$0 { store.problem = nil } }
        )) { Button("知道了") { store.problem = nil } } message: { Text(store.problem ?? "") }
    }
}

extension Color {
    static let pine = Color(uiColor: UIColor { traits in
        traits.userInterfaceStyle == .dark
            ? UIColor(red: 0.68, green: 0.88, blue: 0.61, alpha: 1)
            : UIColor(red: 0.05, green: 0.26, blue: 0.20, alpha: 1)
    })
    static let paper = Color(uiColor: UIColor { traits in
        traits.userInterfaceStyle == .dark
            ? UIColor(red: 0.055, green: 0.095, blue: 0.085, alpha: 1)
            : UIColor(red: 0.969, green: 0.969, blue: 0.940, alpha: 1)
    })
    static let card = Color(uiColor: .secondarySystemGroupedBackground)
    static let leaf = Color(red: 0.75, green: 0.95, blue: 0.5)
    static let ink = Color(red: 0.05, green: 0.23, blue: 0.18)
}

struct Wordmark: View {
    var body: some View {
        HStack(spacing: 8) {
            Image("Mark").resizable().frame(width: 36, height: 36).clipShape(Circle())
            Text("GAWorld").font(.title2.bold()).tracking(-0.7)
        }
        .accessibilityElement(children: .combine)
    }
}

struct PrimaryLabel: View {
    let title: String
    var icon = "arrow.right"

    var body: some View {
        HStack {
            Text(title)
            Spacer()
            Image(systemName: icon)
        }
        .font(.headline).padding(.horizontal, 22).frame(minHeight: 56)
        .background(Color.pine, in: Capsule()).foregroundStyle(Color.paper)
        .contentShape(Capsule())
    }
}

struct CityScene: View {
    var body: some View {
        GeometryReader { proxy in
            Image("City").resizable().scaledToFill()
                .frame(width: proxy.size.width, height: proxy.size.height)
                .clipped()
        }
        .accessibilityHidden(true)
    }
}

enum StartPath {
    case create, existing
    var title: String { self == .create ? "创建我的分身" : "运行已有智能体" }
}

struct StartView: View {
    var body: some View {
        GeometryReader { geo in
            ScrollView {
                VStack(spacing: 0) {
                    CityScene()
                        .frame(height: max(260, geo.size.height * 0.48))
                        .overlay(LinearGradient(colors: [.clear, .clear, .black.opacity(0.58)],
                                                startPoint: .top, endPoint: .bottom))
                        .overlay(alignment: .bottomLeading) {
                            Wordmark().foregroundStyle(.white).padding(.leading, 26).padding(.bottom, 52)
                        }
                    VStack(alignment: .leading, spacing: 16) {
                        Text("从谁的一天开始？").font(.largeTitle.bold()).foregroundStyle(Color.pine)
                            .padding(.bottom, 6)
                        option(.create, icon: "person.crop.circle.badge.plus", subtitle: "导入资料或回答几个问题，提炼你的思考方式和生活习惯。")
                        option(.existing, icon: "person.2", subtitle: "选择一位居民，看看他在城市里如何度过一天。")
                        Label("随时可以在“我的”中切换", systemImage: "arrow.triangle.2.circlepath")
                            .font(.footnote).foregroundStyle(.secondary).frame(maxWidth: .infinity)
                            .padding(.top, 8)
                    }
                    .padding(24).frame(maxWidth: 560).frame(maxWidth: .infinity)
                    .background(Color.paper, in: .rect(topLeadingRadius: 30, topTrailingRadius: 30))
                    .padding(.top, -28)
                }
            }
            .ignoresSafeArea(edges: .top)
        }
        .background(Color.paper.ignoresSafeArea())
        .toolbar(.hidden, for: .navigationBar)
    }

    private func option(_ mode: StartPath, icon: String, subtitle: String) -> some View {
        NavigationLink { WelcomeView(mode: mode) } label: {
            HStack(spacing: 14) {
                Image(systemName: icon).font(.title2).foregroundStyle(Color.ink)
                    .frame(width: 48, height: 48).background(mode == .create ? Color.leaf : Color.leaf.opacity(0.65), in: Circle())
                VStack(alignment: .leading, spacing: 7) {
                    Text(mode.title).font(.title3.bold())
                    Text(subtitle).font(.subheadline).lineSpacing(2)
                        .opacity(0.82).fixedSize(horizontal: false, vertical: true)
                }
                Spacer(minLength: 0)
                Image(systemName: "chevron.right").font(.subheadline.bold())
            }
            .padding(18).frame(minHeight: 118)
            .foregroundStyle(mode == .create ? Color.paper : Color.pine)
            .background(mode == .create ? Color.pine : Color.card, in: .rect(cornerRadius: 24))
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier(mode == .create ? "startCreate" : "startExisting")
    }
}

struct WelcomeView: View {
    let mode: StartPath
    @Environment(TwinStore.self) private var store
    @State private var server = ""
    @State private var code = ""
    @State private var help = false
    @FocusState private var input: Field?
    enum Field { case url, code }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 24) {
                Wordmark().foregroundStyle(Color.pine).padding(.top, 10)
                VStack(alignment: .leading, spacing: 10) {
                    Text(mode.title).font(.largeTitle.bold()).foregroundStyle(Color.pine)
                    Text(mode == .create ? "连接后，用自己的经历生成画像。你可以修改每一项，再决定是否创建分身。" : "连接后，从你的私人分身和城市居民中选择一位，运行一天个人模拟。")
                        .font(.subheadline).foregroundStyle(.secondary).lineSpacing(4)
                }
                VStack(spacing: 0) {
                    HStack {
                        Image(systemName: "globe").frame(width: 26)
                        TextField("孪生服务地址", text: $server, prompt: Text("https://  孪生服务地址"))
                            .keyboardType(.URL).focused($input, equals: .url)
                            .submitLabel(.next).onSubmit { input = .code }
                            .accessibilityIdentifier("server")
                    }.frame(minHeight: 58)
                    Divider().padding(.leading, 34)
                    HStack {
                        Image(systemName: "key").frame(width: 26)
                        SecureField("邀请码或配对码", text: $code)
                            .focused($input, equals: .code)
                            .submitLabel(.go).onSubmit(connect)
                            .accessibilityIdentifier("invite")
                        Button { help = true } label: {
                            Image(systemName: "questionmark.circle").frame(width: 38, height: 44)
                        }.accessibilityLabel("获取邀请码的方法")
                    }.frame(minHeight: 58)
                }
                .textInputAutocapitalization(.never).autocorrectionDisabled()
                .padding(.horizontal, 16).background(Color.card, in: .rect(cornerRadius: 20))
                Button(action: connect) { PrimaryLabel(title: "连接 GAWorld", icon: "arrow.up.right") }
                    .buttonStyle(.plain).disabled(store.busy)
                Button { input = nil; store.startDemo(mode) } label: {
                    Label(mode == .create ? "用示例资料体验创建" : "体验示例居民", systemImage: "play.circle")
                        .font(.headline).frame(maxWidth: .infinity, minHeight: 44)
                }.disabled(store.busy).accessibilityIdentifier("demo")
                Label("演示无需连接，仅在本机展示示例结果。", systemImage: "lock")
                    .font(.footnote).foregroundStyle(.secondary).frame(maxWidth: .infinity)
            }
            .padding(24).frame(maxWidth: 560).frame(maxWidth: .infinity)
        }
        .scrollDismissesKeyboard(.interactively)
        .navigationBarTitleDisplayMode(.inline)
        .navigationBarBackButtonHidden(store.busy)
        .background(Color.paper.ignoresSafeArea())
        .alert("如何连接", isPresented: $help) {
            Button("知道了") {}
        } message: {
            Text("向 GAWorld 管理员索取数字孪生服务的 HTTPS 地址和邀请码。已有设备可以在配对页面生成一次性配对码。控制台账号无法用于此处。")
        }
    }

    private func connect() {
        guard !store.busy else { return }
        input = nil
        guard !server.isEmpty, !code.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
            help = true
            return
        }
        Task { await store.connect(server: server, code: code, mode: mode) }
    }
}

struct RosterView: View {
    @Environment(TwinStore.self) private var store
    @State private var query = ""
    @State private var exit = false
    @State private var choice: Resident?

    private var results: [Resident] {
        store.roster.filter { query.isEmpty || "\($0.name) \($0.detail)".localizedCaseInsensitiveContains(query) }
    }

    private func row(_ person: Resident) -> some View {
        let status = person.taken ? "已占用" : person.id == store.resident?.id ? "当前" : person.id < 0 ? "私人" : "运行"
        return HStack(spacing: 14) {
            Text(String(person.name.prefix(1))).font(.title3.bold()).foregroundStyle(Color.ink)
                .frame(width: 46, height: 46).background(Color.leaf, in: Circle())
            VStack(alignment: .leading, spacing: 5) {
                Text(person.name).font(.headline)
                Text(person.detail).font(.caption).foregroundStyle(.secondary)
            }
            Spacer()
            Text(status).font(.caption)
        }
    }

    private var list: some View {
        List {
            if store.pending != nil {
                PendingRow()
            }
            if store.pending == nil {
                Button("创建我的分身", systemImage: "person.crop.circle.badge.plus") {
                    store.onboarding = .create
                }.disabled(store.busy)
            }
            Section(store.demo ? "示例世界 · 不调用模型" : "选择一位智能体，运行一天个人模拟") {
                ForEach(results) { person in
                    Button { choice = person } label: { row(person) }
                        .disabled(person.taken || store.busy || store.pending != nil)
                }
            }
            if results.isEmpty && !store.busy {
                Text("没有匹配的智能体，请刷新名单或联系管理员。").foregroundStyle(.secondary)
            }
        }
    }

    var body: some View {
        list.searchable(text: $query, prompt: "搜索姓名、职业或编号")
        .navigationTitle("选择智能体")
        .modifier(ExitDialog(show: $exit))
        .refreshable { await store.refresh() }
        .toolbar {
            ToolbarItem(placement: .cancellationAction) {
                Button(store.resident == nil ? "退出" : "取消") {
                    if store.resident != nil { store.onboarding = nil }
                    else if store.demo { store.endDemo() }
                    else { exit = true }
                }.disabled(store.busy)
            }
            if !store.demo {
                ToolbarItem(placement: .primaryAction) {
                    Button("刷新", systemImage: "arrow.clockwise") { Task { await store.refresh() } }
                }
            }
        }
        .alert("运行 \(choice?.name ?? "")？", isPresented: Binding(
            get: { choice != nil }, set: { if !$0 { choice = nil } }
        ), presenting: choice) { person in
            Button("运行一天") { Task { await store.bind(person) } }
            Button("取消", role: .cancel) {}
        } message: { person in
            Text(store.demo ? "演示将显示示例简报。" : "将绑定这位智能体并推进个人模拟一天。个人模拟与城市仿真分开保存，已有档案不会被改写。")
        }
    }
}

#Preview("连接") { StartView().environment(TwinStore()) }
