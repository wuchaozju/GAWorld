import SwiftUI

struct InterviewView: View {
    @Environment(TwinStore.self) private var store
    @State private var answers = Portrait()
    @State private var draft = Portrait()
    @State private var isReviewing = false
    @State private var incomplete = false
    @State private var choosing = false
    @State private var importing = false
    @State private var exit = false
    @State private var manual = false
    @State private var started = false
    @State private var requestId = UUID()

    private var name: String { answers.name.trimmingCharacters(in: .whitespacesAndNewlines) }

    private var source: String {
        let pairs = [("职业", answers.job), ("个人资料", answers.summary), ("日常", answers.routine),
                     ("决策", answers.thinking), ("表达", answers.voice), ("看重的事", answers.values)]
        return pairs.compactMap { label, value -> String? in
            let text = value.trimmingCharacters(in: .whitespacesAndNewlines)
            return text.isEmpty ? nil : "\(label)：\(text)"
        }.joined(separator: "\n")
    }

    private var ready: Bool {
        let evidence = [answers.summary, answers.routine, answers.thinking, answers.voice, answers.values]
        return !name.isEmpty && name.unicodeScalars.count <= 40 && source.unicodeScalars.count <= 6000
            && evidence.contains { !$0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }
    }

    var body: some View {
        Form {
            Section {
                TextField("怎么称呼你？", text: $answers.name)
                TextField("职业或身份（选填）", text: $answers.job)
            } header: { Text(store.demo ? "示例人物 · 可自由修改" : "先介绍一下自己") }
            Section {
                Button("从文件导入个人资料", systemImage: "doc.badge.plus") { choosing = true }
                TextField("个人简介、经历或文章片段…", text: $answers.summary, axis: .vertical)
                    .lineLimit(2...7)
            } footer: { Text("支持 PDF、TXT、Markdown、CSV 和 JSON。仅提取文字，可编辑或删除。") }
            Section {
                interview("平时怎么度过一天？", "作息、习惯、常去的地方", $answers.routine)
                interview("最近做过什么艰难的选择？", "当时有哪些选项？为什么这样选？", $answers.thinking)
                interview("你最看重什么？", "原则、偏好或坚持的事", $answers.values)
                interview("你平时怎么说话？", "写一两句你常说的话", $answers.voice)
            } header: { Text("自我访谈 · 挑感兴趣的问题回答") }
            Section {
                HStack {
                    Text(source.unicodeScalars.count > 6000 ? "请缩短材料" : "材料字数")
                    Spacer()
                    Text("\(source.unicodeScalars.count) / 6000").monospacedDigit()
                }.foregroundStyle(source.unicodeScalars.count > 6000 ? .red : .secondary)
                Text(store.demo ? "演示按你的回答填入画像，不上传内容，也不调用模型。" :
                        "蒸馏会把称呼和上方文字发送到所连接的 GAWorld 服务，由本地模型分析。请先删去敏感信息。核对后才会创建分身。")
                    .font(.footnote).foregroundStyle(.secondary)
            }
        }
        .scrollDismissesKeyboard(.interactively)
        .safeAreaInset(edge: .bottom) {
            VStack(spacing: 6) {
                Button { Task { await preview(manually: false) } } label: {
                    PrimaryLabel(title: store.busy ? "正在整理画像…" : store.demo ? "预览示例画像" : "开始蒸馏",
                                 icon: "sparkles")
                }.buttonStyle(.plain)
                if !store.demo {
                    Button("手动整理画像") { Task { await preview(manually: true) } }
                        .font(.subheadline).frame(minHeight: 32)
                }
            }.padding(.horizontal, 20).padding(.vertical, 10).background(.bar).disabled(!ready)
        }
        .disabled(store.busy || importing)
        .overlay { if importing { ProgressView("读取文件…").padding().background(.regularMaterial, in: .rect(cornerRadius: 16)) } }
        .navigationTitle("创建我的分身")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .cancellationAction) {
                Button("取消") {
                    if store.resident != nil { store.onboarding = nil }
                    else if store.demo { store.endDemo() }
                    else { exit = true }
                }.disabled(store.busy || importing)
            }
            ToolbarItem(placement: .primaryAction) {
                Button("选已有智能体") { store.onboarding = .existing }.disabled(store.busy || importing)
            }
        }
        .modifier(ExitDialog(show: $exit))
        .navigationDestination(isPresented: $isReviewing) {
            ReviewPortraitView(portrait: $draft, incomplete: incomplete, manual: manual, requestId: requestId)
        }
        .fileImporter(isPresented: $choosing, allowedContentTypes: PersonalFile.types) { result in
            Task {
                importing = true
                defer { importing = false }
                do {
                    let text = try await PersonalFile.load(result.get())
                    answers.summary += (answers.summary.isEmpty ? "" : "\n") + text
                    if source.unicodeScalars.count > 6000 { store.problem = "请节选至 6000 字以内，文件内容尚未发送。" }
                } catch { store.problem = error.localizedDescription }
            }
        }
        .onAppear {
            guard !started, store.demo else { return }
            started = true
            answers = Portrait(name: "安然", job: "设计师", summary: "喜欢在城市里步行，用速写记录街角的变化。",
                               routine: "早上骑车上班，午休时到河边画一张速写。", thinking: "换工作时，我选择了离家近的小团队，因为想多陪家人。",
                               voice: "先画出来看看。", values: "家人、好奇心、自由时间")
        }
    }

    private func interview(_ question: String, _ prompt: String, _ text: Binding<String>) -> some View {
        VStack(alignment: .leading, spacing: 7) {
            Text(question).font(.subheadline.weight(.medium)).foregroundStyle(Color.pine)
            TextField(prompt, text: text, axis: .vertical).lineLimit(1...6)
        }.padding(.vertical, 3)
    }

    private func preview(manually: Bool) async {
        guard ready else { return }
        manual = manually
        incomplete = false
        if store.demo || manually {
            draft = answers
        } else {
            guard let preview = await store.distill(name: name, text: source) else { return }
            draft = preview.portrait
            if !answers.job.isEmpty { draft.job = answers.job }
            incomplete = preview.incomplete
        }
        requestId = UUID()
        isReviewing = true
    }
}

private struct ReviewPortraitView: View {
    @Environment(TwinStore.self) private var store
    @Binding var portrait: Portrait
    let incomplete: Bool
    let manual: Bool
    let requestId: UUID

    var body: some View {
        Form {
            Section {
                Text(store.demo ? "以下是示例回答，未调用模型。" : manual ? "根据回答自行整理。只有确认后的画像会保存到服务端。" :
                        "模型可能理解有误。请逐项核对，删除不符合你的描述。")
                    .font(.subheadline).foregroundStyle(.secondary)
                if incomplete { Label("有些特征缺少依据，请补充或留空。", systemImage: "info.circle") }
                field("称呼", $portrait.name, 40)
                field("职业或身份", $portrait.job, 100)
            }
            Section {
                field("个人简介", $portrait.summary)
                field("生活习惯", $portrait.routine)
                field("思考与决策", $portrait.thinking, 1200)
                field("表达方式", $portrait.voice)
                field("看重的事", $portrait.values)
                field("不做的事与边界", $portrait.boundaries)
            } footer: {
                Text(store.demo ? "示例分身仅在本次体验中有效。" :
                        "创建后，画像会保存在所连接的服务上，配对设备可使用该分身。个人模拟不会改写城市档案。")
            }
        }
        .navigationTitle("核对分身画像").navigationBarTitleDisplayMode(.inline)
        .scrollDismissesKeyboard(.interactively)
        .safeAreaInset(edge: .bottom) {
            Button { Task { await store.createAndRun(portrait, requestId: requestId) } } label: {
                PrimaryLabel(title: store.busy ? "正在创建并运行…" : "确认创建并运行一天", icon: "play.fill")
            }.buttonStyle(.plain).disabled(!portrait.valid)
                .padding(.horizontal, 20).padding(.vertical, 10).background(.bar)
        }
        .disabled(store.busy)
        .navigationBarBackButtonHidden(store.busy)
    }

    private func field(_ title: String, _ value: Binding<String>, _ limit: Int = 600) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(title).font(.subheadline.bold()).foregroundStyle(Color.pine)
            TextField(title == "称呼" ? "必填" : "选填", text: value, axis: .vertical).lineLimit(1...8)
                .accessibilityLabel(title)
            if value.wrappedValue.unicodeScalars.count > limit {
                Text("请精简到 \(limit) 字以内").font(.caption).foregroundStyle(.red)
            }
        }.padding(.vertical, 3)
    }
}
