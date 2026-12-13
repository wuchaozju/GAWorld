import SwiftUI
import EventKit

struct TodayView: View {
    let resident: Resident
    @Environment(TwinStore.self) private var store
    @State private var activity: Activity?
    @State private var note = ""
    @State private var source: Source?
    @State private var review: Report?
    @FocusState private var writing: Bool
    @Environment(\.dynamicTypeSize) private var size

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 20) {
                HStack {
                    Wordmark().foregroundStyle(Color.pine)
                    Spacer()
                    NavigationLink { ProfileView(resident: resident) } label: {
                        Label("个人资料", systemImage: "doc.badge.plus")
                            .font(.subheadline.weight(.medium))
                            .padding(.horizontal, 14).frame(minHeight: 42)
                            .background(Color.card, in: Capsule())
                    }
                    .accessibilityHint("导入文件或编写个人资料")
                }
                residentCard
                dayCard
                if let notice = store.notice {
                    Label(notice, systemImage: "checkmark.circle.fill").font(.subheadline).foregroundStyle(Color.pine)
                }
                if store.pending != nil { PendingRow() }
                HStack {
                    Text("此刻在做什么？").font(.title3.bold())
                    Spacer()
                    if let activity {
                        Text(activity.display.name).foregroundStyle(Color.pine).font(.subheadline)
                    }
                }
                LazyVGrid(columns: Array(repeating: GridItem(.flexible()), count: size.isAccessibilitySize ? 3 : 5), spacing: 16) {
                    ForEach(Activity.allCases) { item in
                        let selected = activity == item
                        Button {
                            activity = item
                            store.notice = nil
                        } label: {
                            VStack(spacing: 7) {
                                Image(systemName: item.display.icon).font(.title3)
                                    .frame(width: 48, height: 48)
                                    .background(selected ? Color.pine : Color.card, in: Circle())
                                    .foregroundStyle(selected ? Color.paper : Color.pine)
                                Text(item.display.name).font(.subheadline.weight(selected ? .bold : .regular))
                            }.frame(maxWidth: .infinity)
                        }
                        .buttonStyle(.plain)
                        .accessibilityAddTraits(selected ? .isSelected : [])
                    }
                }
                VStack(alignment: .leading, spacing: 14) {
                    TextField("记下此刻的心情或近况…", text: $note, axis: .vertical)
                        .lineLimit(2...8).focused($writing)
                    Divider()
                    HStack(spacing: 18) {
                        ForEach(Source.allCases) { item in
                            Button {
                                writing = false
                                source = item
                            } label: {
                                Label(item.title, systemImage: item.icon).font(.subheadline.weight(.medium))
                                    .frame(minHeight: 32)
                            }
                        }
                        Spacer()
                        Text("\(note.count)/1000").font(.caption2.monospacedDigit())
                            .foregroundStyle(note.count > 1000 ? .red : .secondary)
                    }
                }.padding(16).background(Color.card, in: .rect(cornerRadius: 20))
                Button {
                    writing = false
                    review = Report(to: resident.id, activity: activity ?? .other, note: note)
                } label: { PrimaryLabel(title: "预览并同步", icon: "arrow.up.circle") }
                    .buttonStyle(.plain)
                    .disabled(store.busy || store.pending != nil || !ready)
                if store.demo {
                    Text("演示世界使用示例数据。所有修改只在本次体验中有效。").font(.footnote).foregroundStyle(.secondary)
                }
            }.padding(20).frame(maxWidth: 600).frame(maxWidth: .infinity)
        }
        .background(Color.paper.ignoresSafeArea())
        .toolbar(.hidden, for: .navigationBar)
        .scrollDismissesKeyboard(.interactively)
        .refreshable { await store.refresh() }
        .sheet(item: $source) { selection in
            SourcePicker(source: selection, note: $note, demo: store.demo)
        }
        .sheet(item: $review) { report in
            ReviewView(resident: resident, report: report) {
                note = ""
                activity = nil
            }
        }
    }

    private var dayCard: some View {
        let day = store.life?.personalDay
        return VStack(alignment: .leading, spacing: 12) {
            HStack {
                Label(day.map { (store.demo ? "演示" : "个人模拟") + " · 第 \($0.day) 天" } ?? "个人模拟", systemImage: "sun.horizon")
                    .font(.subheadline.bold()).foregroundStyle(Color.pine)
                Spacer(minLength: 4)
                Button {
                    Task { await store.advance() }
                } label: {
                    Label(day == nil ? "运行一天" : "再运行一天", systemImage: "play.fill")
                        .font(.footnote.bold()).foregroundStyle(Color.ink)
                        .padding(.horizontal, 12).padding(.vertical, 10)
                        .background(Color.leaf, in: Capsule())
                }.disabled(store.busy)
            }
            if let day {
                NavigationLink { LifeView(resident: resident) } label: {
                    Text(day.text).lineSpacing(4).font(.subheadline).lineLimit(4)
                        .multilineTextAlignment(.leading).frame(maxWidth: .infinity, alignment: .leading)
                }.buttonStyle(.plain)
                if day.fallback {
                    Text("模型未返回有效结果，本次使用规则简报。").font(.caption).foregroundStyle(.secondary)
                }
            } else {
                Text("根据档案和已同步的近况模拟一天，单独保存结果。").font(.footnote).foregroundStyle(.secondary)
            }
        }.padding(16).background(Color.card, in: .rect(cornerRadius: 22))
    }

    private var ready: Bool {
        (activity != nil || !note.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty) && note.count <= 1000
    }

    private var residentCard: some View {
        NavigationLink { LifeView(resident: resident) } label: {
            VStack(alignment: .leading, spacing: 6) {
                HStack {
                    Label(store.demo ? "演示智能体" : resident.id < 0 ? "私人分身" : resident.simulated ? "城市仿真" : "个人模拟",
                          systemImage: "circle.fill").font(.caption.weight(.medium))
                        .padding(.horizontal, 11).padding(.vertical, 7)
                        .foregroundStyle(Color.ink).background(Color.leaf, in: Capsule())
                    Spacer()
                    Image(systemName: "arrow.up.right").font(.headline)
                        .frame(width: 36, height: 36).background(.ultraThinMaterial, in: Circle())
                }
                Spacer(minLength: 32)
                Text(resident.name).font(.largeTitle.bold())
                Text(resident.detail).font(.subheadline)
                if let latest = store.history.first {
                    HStack(spacing: 5) {
                        Image(systemName: latest.activity.display.icon)
                        Text("最近同步 · \(latest.activity.display.name)")
                        Text(latest.date.formatted(.relative(presentation: .named).locale(Locale(identifier: "zh_CN"))))
                    }.font(.caption).foregroundStyle(.white.opacity(0.9))
                }
            }
            .padding(20).frame(minHeight: 185)
            .foregroundStyle(.white)
            .background {
                CityScene().overlay(LinearGradient(colors: [.black.opacity(0.1), .ink.opacity(0.05), .black.opacity(0.76)],
                                                    startPoint: .top, endPoint: .bottom))
            }.clipShape(.rect(cornerRadius: 26))
        }
        .buttonStyle(.plain).accessibilityHint("查看智能体的日记、目标和状态")
    }
}

struct PendingRow: View {
    @Environment(TwinStore.self) private var store
    @State private var discard = false

    var body: some View {
        if let item = store.pending {
            VStack(alignment: .leading, spacing: 10) {
                Label("等待确认 · 智能体 #\(item.boundAgent ?? 0)", systemImage: "arrow.triangle.2.circlepath")
                    .font(.headline)
                Text(item.activity.display.name + " " + item.note).font(.subheadline)
                HStack {
                    Button("重试同步") { Task { await store.transmit(item) } }
                        .disabled(item.boundAgent != store.resident?.id)
                    Spacer()
                    Button("丢弃本机副本", role: .destructive) { discard = true }
                }.disabled(store.busy).buttonStyle(.borderless)
            }
            .padding().background(Color.orange.opacity(0.13), in: .rect(cornerRadius: 16))
            .alert("丢弃未确认的记录？", isPresented: $discard) {
                Button("丢弃", role: .destructive) { store.discardPending() }
                Button("取消", role: .cancel) {}
            } message: { Text("服务器可能已经收到这条记录。丢弃后请刷新记录核对。") }
        }
    }
}

struct ReviewView: View {
    let resident: Resident
    let report: Report
    let clear: () -> Void
    @Environment(TwinStore.self) private var store
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            Form {
                Section("接收智能体") {
                    Text("\(resident.name) · #\(resident.id)")
                    Text(store.session?.server.absoluteString ?? "本机演示").font(.footnote).foregroundStyle(.secondary)
                }
                Section("本次内容") {
                    Label(report.activity.display.name, systemImage: report.activity.display.icon)
                    Text(report.date, format: .dateTime.year().month().day().hour().minute())
                    if !report.note.isEmpty { Text(report.note) }
                }
                Section {
                    Button {
                        Task {
                            await store.transmit(report)
                            if store.pending != nil || store.notice != nil { clear() }
                            dismiss()
                        }
                    } label: { PrimaryLabel(title: store.demo ? "确认演示" : "确认同步") }
                        .buttonStyle(.plain).disabled(store.busy)
                        .listRowBackground(Color.clear).listRowInsets(EdgeInsets())
                } footer: {
                    Text(store.demo ? "仅在本机模拟同步。" : "不含定位。记录会保存在孪生服务，开启仿真后可进入智能体的记忆和模型输入。")
                }
            }
            .navigationTitle("同步预览").navigationBarTitleDisplayMode(.inline)
            .toolbar { Button("返回修改") { dismiss() }.disabled(store.busy) }
            .interactiveDismissDisabled(store.busy)
        }
    }
}

enum Source: String, CaseIterable, Identifiable {
    case events, reminders
    var id: String { rawValue }
    var title: String { self == .events ? "日历" : "提醒事项" }
    var icon: String { self == .events ? "calendar" : "checklist" }

    @MainActor
    func fetch() async throws -> [String] {
        let store = EKEventStore()
        let day = Calendar.current.dateInterval(of: .day, for: Date.now)!
        switch self {
        case .events:
            guard try await store.requestFullAccessToEvents() else { throw TwinError.denied }
            let predicate = store.predicateForEvents(withStart: day.start, end: day.end, calendars: nil)
            return store.events(matching: predicate).sorted { $0.startDate < $1.startDate }.compactMap {
                guard let title = $0.title, !title.isEmpty else { return nil }
                let time = $0.isAllDay ? "全天" : $0.startDate.formatted(date: .omitted, time: .shortened)
                return "日程 · \(time) \(title)"
            }
        case .reminders:
            guard try await store.requestFullAccessToReminders() else { throw TwinError.denied }
            let predicate = store.predicateForIncompleteReminders(
                withDueDateStarting: day.start, ending: day.end, calendars: nil)
            return await withCheckedContinuation { continuation in
                store.fetchReminders(matching: predicate) { reminders in
                    let rows = (reminders ?? []).compactMap { item -> String? in
                        guard let title = item.title, !title.isEmpty,
                              let due = item.dueDateComponents?.date, day.contains(due), due < day.end else { return nil }
                        return "待办 · \(title)"
                    }
                    continuation.resume(returning: rows)
                }
            }
        }
    }
}

struct SourcePicker: View {
    let source: Source
    @Binding var note: String
    let demo: Bool
    @State private var rows: [String] = []
    @State private var selection: Set<Int> = []
    @State private var message: String?
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            List {
                Section {
                    ForEach(rows.indices, id: \.self) { i in
                        Button {
                            if !selection.insert(i).inserted { selection.remove(i) }
                        } label: {
                            Label(rows[i], systemImage: selection.contains(i) ? "checkmark.circle.fill" : "circle")
                        }
                    }
                } footer: {
                    Text(demo ? "示例内容，不读取你的设备。" : "仅添加选中的标题和日程时间，随后仍可编辑。")
                }
            }
            .overlay {
                if let message { ContentUnavailableView(message, systemImage: source.icon) }
                else if rows.isEmpty { ProgressView() }
            }
            .navigationTitle("今日\(source.title)").navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("取消") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button("添加 \(selection.count) 项") {
                        note = ([note] + selection.sorted().map { rows[$0] }).filter { !$0.isEmpty }.joined(separator: "\n")
                        dismiss()
                    }.disabled(selection.isEmpty)
                }
            }
            .task {
                do {
                    if demo {
                        rows = source == .events ? ["日程 · 10:00 街区调研", "日程 · 15:00 方案讨论"] : ["待办 · 整理访谈笔记"]
                    } else {
                        rows = try await source.fetch()
                    }
                    if rows.isEmpty { message = "今天没有可添加的\(source.title)" }
                } catch { message = error.localizedDescription }
            }
        }
    }
}
