import SwiftUI

struct ProfileView: View {
    let resident: Resident
    @Environment(TwinStore.self) private var store
    @State private var draft = ""
    @State private var original: SharedProfile?
    @State private var remote: SharedProfile?
    @State private var choosing = false
    @State private var review = false
    @State private var busy = false
    @State private var info: String?
    @State private var imported: Imported?
    @FocusState private var writing: Bool
    private struct Imported: Identifiable {
        let id = UUID()
        let text: String
    }

    private var count: Int { draft.unicodeScalars.count }
    private var clean: String { draft.trimmingCharacters(in: .whitespacesAndNewlines) }

    var body: some View {
        Form {
            Section {
                Label("\(resident.name) · \(resident.badge)", systemImage: "person.crop.circle.fill")
                Button("从文件导入", systemImage: "doc.badge.plus") {
                    writing = false
                    choosing = true
                }.accessibilityIdentifier("importFile")
            } footer: {
                Text("支持 PDF、TXT、Markdown、CSV 和 JSON。仅在本机提取文字，原文件和文件名不会上传。")
            }
            Section {
                TextEditor(text: $draft).frame(minHeight: 180).focused($writing)
                    .accessibilityLabel("分享给智能体的个人资料")
                HStack {
                    Text("\(count) / 4000").monospacedDigit()
                        .foregroundStyle(count > 4000 ? .red : .secondary)
                    Spacer()
                    Button("清空草稿") { draft = "" }.disabled(draft.isEmpty)
                }.font(.footnote)
            } header: { Text("背景资料") } footer: {
                Text("可以写下作息、兴趣或目标。请删去不想分享的姓名、证件号和联系方式。")
            }
            if let info {
                Section {
                    Text(info).font(.subheadline)
                    if original == nil { Button("重试读取") { Task { await load() } } }
                }
            }
            Section {
                Button {
                    writing = false
                    review = true
                } label: {
                    PrimaryLabel(title: clean.isEmpty && original?.text.isEmpty == false ? "预览移除资料" : "预览资料")
                }
                .buttonStyle(.plain).listRowInsets(EdgeInsets()).listRowBackground(Color.clear)
                .disabled(original == nil || count > 4000 || clean == original?.text)
            } footer: {
                Text(store.demo ? "演示模式只在本机保留资料，退出后清空。" : "同步后，开启孪生感知的仿真可持续读取此背景。清空并同步可停止后续读取，已经形成的记忆与日志仍会保留。")
            }
        }
        .navigationTitle("个人资料").navigationBarTitleDisplayMode(.inline)
        .scrollDismissesKeyboard(.interactively)
        .disabled(busy)
        .overlay { if busy { ProgressView() } }
        .task { if original == nil { await load() } }
        .fileImporter(isPresented: $choosing, allowedContentTypes: PersonalFile.types) { result in
            Task {
                busy = true
                defer { busy = false }
                do {
                    let text = try await PersonalFile.load(result.get())
                    if draft.isEmpty { draft = text } else { imported = Imported(text: text) }
                    info = text.unicodeScalars.count > 4000 ? "请节选至 4000 字以内，没有自动截断。" : "已导入草稿，尚未发送。"
                } catch { info = error.localizedDescription }
            }
        }
        .alert("如何加入文件内容？", isPresented: Binding(
            get: { imported != nil }, set: { if !$0 { imported = nil } }
        ), presenting: imported) { item in
            Button("替换草稿") { draft = item.text }
            Button("追加到末尾") { draft += "\n" + item.text }
            Button("取消", role: .cancel) { info = nil }
        }
        .alert("其他设备已更新资料", isPresented: Binding(
            get: { remote != nil }, set: { if !$0 { remote = nil } }
        ), presenting: remote) { updated in
            Button("采用服务器版本") { original = updated; draft = updated.text }
            Button("保留草稿，重新预览") { original = updated }
        } message: { latest in Text("服务器内容\n\(latest.text)") }
        .sheet(isPresented: $review) {
            NavigationStack {
                List {
                    Section("接收智能体") {
                        Text("\(resident.name) · \(resident.badge)")
                        Text(store.session?.server.absoluteString ?? "本机演示").font(.footnote)
                    }
                    Section(clean.isEmpty ? "将移除已共享的背景资料" : "将用以下文字替换原资料") {
                        Text(clean.isEmpty ? "智能体将停止读取原资料。" : clean)
                    }
                    Section {
                        Button {
                            Task { await save() }
                        } label: { PrimaryLabel(title: clean.isEmpty ? "确认移除" : store.demo ? "确认演示" : "确认同步") }
                            .buttonStyle(.plain).listRowInsets(EdgeInsets()).listRowBackground(Color.clear)
                    } footer: { Text("资料可能进入仿真的模型输入和日志，请确认内容及接收方。") }
                }
                .navigationTitle("资料预览").navigationBarTitleDisplayMode(.inline)
                .toolbar { Button("返回修改") { review = false } }
                .disabled(busy).interactiveDismissDisabled(busy)
            }
        }
    }

    private func current() async throws -> SharedProfile {
        if store.demo { return store.demoProfile }
        guard let api = store.api else { throw TwinError.changed }
        let data: SharedProfile = try await api.get("shared-profile")
        guard data.agentId == resident.id else { throw TwinError.changed }
        return data
    }

    private func load() async {
        busy = true
        defer { busy = false }
        do {
            let data = try await current()
            original = data
            if draft.isEmpty { draft = data.text }
            info = nil
        } catch { info = error.localizedDescription }
    }

    private func save() async {
        guard let original, !busy else { return }
        busy = true
        defer { busy = false; review = false }
        do {
            let updated: SharedProfile
            if store.demo {
                updated = SharedProfile(agentId: resident.id, revision: original.revision + 1, text: clean)
                store.demoProfile = updated
            } else {
                guard let api = store.api else { throw TwinError.changed }
                let packet = ProfileUpdate(boundAgent: resident.id, revision: original.revision, text: clean)
                updated = try await api.post("shared-profile", packet)
                guard updated.agentId == resident.id, updated.text == clean else { throw TwinError.invalidResponse }
            }
            self.original = updated
            draft = updated.text
            info = store.demo ? "已更新演示资料。" : clean.isEmpty ? "已移除资料。" : "已同步给 \(resident.name)。"
        } catch TwinError.status(409) {
            info = "同步未完成。请核对绑定和资料版本，同一居民只能由一个个人空间共享资料。"
            if let latest = try? await current(), latest.revision != original.revision {
                remote = latest
            }
        } catch { info = error.localizedDescription }
    }
}
