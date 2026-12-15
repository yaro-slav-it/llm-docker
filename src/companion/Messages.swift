// Messages — project-to-project messages, gated by Yaro. A project's Claude
// asks its own Builder API to message another project; the API appends one
// request line to ~/.llm-docker/messages/requests.jsonl (never mounted into
// a container). Here: a permission for that pair (from→to) delivers at once
// with a small card, otherwise the popup asks (MessagePanel.swift). Delivery
// pastes the message into the target tab as a prompt, so it shows in that
// chat the moment it arrives. The outcome goes
// to messages/results/<id>.json, which the sender's Builder API reports, and
// to messages/history.jsonl (Settings → Messages). A message to "*" goes to
// every project in `fanout` and always asks.
import AppKit

struct MessageRequest: Decodable, Identifiable {
    let id: String
    let thread: String
    let from: String
    /// The sender's own tab (container name): answers go back there.
    let fromSession: String
    let to: String
    let text: String
    let ts: Double
    /// One tab of `to` (its container name), when the sender picked one.
    let session: String?
    /// Every project a message to "*" goes to.
    let fanout: [String]?
    /// Dropbox items, as paths inside the containers.
    let files: [String]?
    let replyTo: String?

    var pair: String { "\(from)→\(to)" }
    var toAll: Bool { to == "*" }
}

/// One finished message, as Settings → Messages lists it.
struct MessageRecord: Codable {
    let id: String
    let thread: String
    let from: String
    let to: String
    let status: String
    let detail: String
    let at: Double
    let preview: String
}

/// How long a "yes" lasts.
enum MessageGrant: Equatable {
    case once
    case minutes(Int)
    case untilQuit
    case always

    static let durations = [15, 30, 60, 240, 480]

    static func label(minutes: Int) -> String { minutes < 60 ? "\(minutes) min" : "\(minutes / 60) h" }
}

final class Messages {
    static let shared = Messages()
    static let dir = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".llm-docker/messages")
    /// No answer by then → "expired" (the Builder API says the same when the app is off).
    static let answerWithin: TimeInterval = 600
    static let history = dir.appendingPathComponent("history.jsonl")
    /// How many finished messages Settings shows.
    static let historyShown = 50

    private var inbox: Inbox?
    private var untilQuit: Set<String> = []
    private var waiting: [MessageRequest] = []
    private var panel: MessagePanel?
    var listeners: [() -> Void] = []

    func start() {
        inbox = Inbox(url: Self.dir.appendingPathComponent("requests.jsonl"), tag: "messages") { [weak self] in
            self?.receive($0)
        }
        inbox?.start()
    }

    private func receive(_ line: Data) {
        let req: MessageRequest
        do {
            let decoder = JSONDecoder()
            decoder.keyDecodingStrategy = .convertFromSnakeCase
            req = try decoder.decode(MessageRequest.self, from: line)
        } catch {
            Log.warning("messages", "unreadable request line: \(error.localizedDescription)")
            return
        }
        guard req.id.range(of: "^[0-9a-f]{16}$", options: .regularExpression) != nil else {
            Log.warning("messages", "request with a bad id ignored")
            return
        }
        Log.info("messages", "\(req.pair) \(req.id) (\(req.text.count) chars)")
        if req.toAll {
            waiting.append(req)  // a message to everyone always asks
            showNext()
            return
        }
        guard let target = defaultTab(req) else {
            finish(req, "no-target", "\(req.to) has no open tab\(req.session.map { " \($0)" } ?? "")")
            return
        }
        if allowed(req.pair) {
            deliver(req, to: target, card: true)
        } else {
            waiting.append(req)
            showNext()
        }
    }

    // MARK: permissions

    func allowed(_ pair: String) -> Bool {
        untilQuit.contains(pair) || Prefs.messageGrants[pair] != nil
    }

    func grant(_ pair: String, _ how: MessageGrant, tab: Session?) {
        if how != .once, let chat = tab?.state?.chat_id {
            Prefs.messageTabs[pair] = chat  // later messages of the pair go to this chat's tab
        }
        switch how {
        case .once: return
        case .untilQuit: untilQuit.insert(pair)
        case .always: Prefs.messageGrants[pair] = 0
        case .minutes(let m): Prefs.messageGrants[pair] = Date().addingTimeInterval(Double(m) * 60).timeIntervalSince1970
        }
        Log.info("messages", "permission \(pair): \(how)")
        listeners.forEach { $0() }
    }

    func revoke(_ pair: String) {
        untilQuit.remove(pair)
        Prefs.messageGrants[pair] = nil
        Prefs.messageTabs[pair] = nil
        Log.info("messages", "permission \(pair) removed")
        listeners.forEach { $0() }
    }

    /// Active permissions for Settings: pair → "always" / "until quit" / "until 14:30".
    var activeGrants: [(pair: String, label: String)] {
        var out: [String: String] = [:]
        for pair in untilQuit { out[pair] = "until the app quits" }
        for (pair, end) in Prefs.messageGrants {
            out[pair] = end == 0 ? "always" : "until \(MenuController.cet("HH:mm", end))"
        }
        return out.sorted { $0.key < $1.key }.map { ($0.key, $0.value) }
    }

    // MARK: target tabs

    /// A tab's chat title (/rename, else Claude's own, else its first prompt); "" for OpenCode.
    static func title(_ s: Session) -> String {
        guard s.tool != "opencode", let path = s.state?.transcript, path.hasPrefix("/root/.claude/") else { return "" }
        let url = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent(".llm-docker/claude/.claude")
            .appendingPathComponent(String(path.dropFirst("/root/.claude/".count)))
        return Chats.title(ofChat: url)
    }

    /// Where a message goes without asking: the tab the sender named, else
    /// the tab remembered for the pair (its chat), else the latest one.
    func defaultTab(_ req: MessageRequest) -> Session? {
        let open = tabs(of: req.to)
        if let name = req.session { return open.first { $0.container == name } }
        if let chat = Prefs.messageTabs[req.pair], let tab = open.first(where: { $0.state?.chat_id == chat }) {
            return tab
        }
        return open.first
    }

    /// The project's Claude/OpenCode tabs, most recently active first.
    func tabs(of project: String) -> [Session] {
        Sessions.shared.sessions
            .filter { $0.project == project && !$0.itermSession.isEmpty }
            .sorted { ($0.chatActivity ?? $0.started ?? .distantPast) > ($1.chatActivity ?? $1.started ?? .distantPast) }
    }

    // MARK: popup queue

    private func showNext() {
        guard panel == nil, !waiting.isEmpty else { return }
        let req = waiting.removeFirst()
        if Date().timeIntervalSince1970 - req.ts > Self.answerWithin {
            finish(req, "expired", "nobody answered in time")
            showNext()
            return
        }
        let open = req.toAll ? [] : tabs(of: req.to)
        let preselect = req.toAll ? nil : defaultTab(req)
        panel = MessagePanel(request: req, tabs: open, preselect: preselect,
                             fanout: (req.fanout ?? []).filter { !tabs(of: $0).isEmpty }) { [weak self] answer in
            self?.answered(req, answer)
        }
        Prefs.play(Prefs.soundUrgent)
    }

    /// nil = declined (or timed out); otherwise the tab picked (none for a
    /// message to everyone) and how long the yes lasts.
    private func answered(_ req: MessageRequest, _ answer: (tab: Session?, grant: MessageGrant)?) {
        panel = nil
        if let answer = answer {
            if req.toAll {
                deliverToAll(req)
            } else if let tab = answer.tab {
                grant(req.pair, answer.grant, tab: tab)
                deliver(req, to: tab, card: false)
            }
        } else {
            finish(req, "declined", "Yaro declined it")
        }
        showNext()
    }

    // MARK: delivery

    /// What lands in the target tab: who sent it, the ids to answer with,
    /// attached files, then the message.
    static func pasteText(_ req: MessageRequest) -> String {
        let senderTab = Sessions.shared.sessions.first { $0.container == req.fromSession }.map(title) ?? ""
        var head = "📨 Message from \(req.from)"
            + (senderTab.isEmpty ? "" : " · tab \"\(senderTab)\"")
            + (req.toAll ? " · sent to every project" : "")
            + " (llm-docker) · id \(req.id) · thread \(req.thread)"
        if let to = req.replyTo { head += " · answers \(to)" }
        head += "\nTo answer it, use /msg reply \(req.id)."
        head += "\nFirst show Yaro this whole message word for word as a quote block, then act on it (Yaro allowed it)."
        if let files = req.files, !files.isEmpty {
            head += "\nAttached: " + files.joined(separator: ", ")
        }
        return head + "\n\n" + clean(req.text)
    }

    /// Same cleaning as the Builder API: no terminal escapes or hidden characters.
    static func clean(_ text: String) -> String {
        String(String.UnicodeScalarView(text.unicodeScalars.filter { s in
            let v = s.value
            if v == 0x0A || v == 0x09 { return true }
            if v < 0x20 || (0x7F...0x9F).contains(v) { return false }
            if (0x200B...0x200F).contains(v) || (0x202A...0x202E).contains(v) { return false }
            if (0x2060...0x2064).contains(v) || (0x2066...0x2069).contains(v) || v == 0xFEFF { return false }
            return true
        }))
    }

    /// A message to everyone: each project's latest tab.
    private func deliverToAll(_ req: MessageRequest) {
        let tally = Tally(left: (req.fanout ?? []).count)
        let report = { [weak self] in
            guard tally.left == 0 else { return }
            let detail = (tally.reached.isEmpty ? "" : "handed to \(tally.reached.joined(separator: ", "))")
                + (tally.missed.isEmpty ? "" : "\(tally.reached.isEmpty ? "" : "; ")not reached: \(tally.missed.joined(separator: ", "))")
            self?.finish(req, tally.reached.isEmpty ? "failed" : "delivered", detail)
        }
        for project in req.fanout ?? [] {
            guard let tab = tabs(of: project).first else {
                tally.missed.append(project)
                tally.left -= 1
                continue
            }
            PasteQueue.shared.paste(Self.pasteText(req), into: tab, from: req.from) { pasted in
                if pasted { tally.reached.append(project) } else { tally.missed.append(project) }
                tally.left -= 1
                report()
            }
        }
        report()
    }

    /// Progress of a message to everyone: pastes can finish later (held tabs).
    private final class Tally {
        var left: Int
        var reached: [String] = []
        var missed: [String] = []
        init(left: Int) { self.left = left }
    }

    private func deliver(_ req: MessageRequest, to tab: Session, card: Bool) {
        PasteQueue.shared.paste(Self.pasteText(req), into: tab, from: req.from) { [weak self] pasted in
            self?.pasted(req, into: tab, ok: pasted, card: card)
        }
    }

    private func pasted(_ req: MessageRequest, into tab: Session, ok: Bool, card: Bool) {
        guard ok else {
            finish(req, "failed", "could not reach \(req.to)'s tab")
            AlertStore.shared.show(AlertItem(kind: "message", project: req.to, tool: tab.shortTool,
                                             title: "Message not delivered",
                                             message: "\(req.from) → \(req.to): the tab could not be reached.",
                                             body: "", session: "", date: Date()))
            return
        }
        finish(req, "delivered", "pasted into \(req.to) (\(tab.shortTool))")
        if card {
            AlertStore.shared.show(AlertItem(kind: "message", project: req.to, tool: tab.shortTool,
                                             title: "\(req.from) → \(req.to)",
                                             message: "Message allowed (\(req.text.count) characters).",
                                             body: Self.clean(req.text), session: tab.itermSession, date: Date()))
        }
    }

    private func finish(_ req: MessageRequest, _ status: String, _ detail: String) {
        Log.info("messages", "\(req.pair) \(req.id): \(status) — \(detail)")
        let dir = Self.dir.appendingPathComponent("results")
        do {
            try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
            let body = try JSONSerialization.data(withJSONObject: [
                "status": status, "detail": detail, "to": req.to, "thread": req.thread,
                "at": Date().timeIntervalSince1970,
            ])
            try body.write(to: dir.appendingPathComponent("\(req.id).json"), options: [.atomic])
        } catch {
            Log.error("messages", "cannot write result for \(req.id): \(error.localizedDescription)")
        }
        remember(MessageRecord(id: req.id, thread: req.thread, from: req.from, to: req.to, status: status,
                               detail: detail, at: Date().timeIntervalSince1970,
                               preview: String(Self.clean(req.text).prefix(200))))
    }

    // MARK: history

    private func remember(_ record: MessageRecord) {
        do {
            var line = try JSONEncoder().encode(record)
            line.append(0x0A)
            if let handle = try? FileHandle(forWritingTo: Self.history) {
                defer { try? handle.close() }
                try handle.seekToEnd()
                try handle.write(contentsOf: line)
            } else {
                try line.write(to: Self.history, options: [.atomic])
            }
        } catch {
            Log.error("messages", "cannot add \(record.id) to the history: \(error.localizedDescription)")
        }
        listeners.forEach { $0() }
    }

    /// The latest finished messages, newest first.
    var recent: [MessageRecord] {
        guard let data = try? Data(contentsOf: Self.history) else { return [] }
        let decoder = JSONDecoder()
        // A message has a line per step (allowed, then delivered): newest line wins.
        var seen: Set<String> = []
        return data.split(separator: 0x0A).reversed().compactMap { line -> MessageRecord? in
            guard let r = try? decoder.decode(MessageRecord.self, from: Data(line)), seen.insert(r.id).inserted else { return nil }
            return r
        }.prefix(Self.historyShown).map { $0 }
    }
}
