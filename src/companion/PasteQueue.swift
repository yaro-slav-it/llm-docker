// PasteQueue — pastes an allowed message into a tab only when its input box
// is empty, so whatever Yaro has half-typed there is never sent along with it.
// The box must read empty on two checks a second apart: a single check races
// with someone who starts typing right then. A Claude tab with text in its
// input (or a question on screen instead of the input box) holds the message
// until the box is empty again. OpenCode's input can't be read yet, so it pastes at once.
import Foundation

final class PasteQueue {
    static let shared = PasteQueue()
    static let checkEvery: TimeInterval = 1

    private final class Held {
        let text: String
        let tab: Session
        let from: String
        let done: (Bool) -> Void
        var emptyBefore = false   // the previous check saw an empty box
        var announced = false     // the "Message waiting" card is shown
        init(text: String, tab: Session, from: String, done: @escaping (Bool) -> Void) {
            self.text = text
            self.tab = tab
            self.from = from
            self.done = done
        }
    }

    private var held: [Held] = []
    private var timer: Timer?

    /// Pastes `text` into `tab` once its input box has stayed empty for a second.
    /// `done(true)` after the paste, `done(false)` when the tab could not be reached.
    func paste(_ text: String, into tab: Session, from: String, done: @escaping (Bool) -> Void) {
        guard tab.tool != "opencode" else {
            done(ITerm.paste(text, into: tab.itermSession))
            return
        }
        let item = Held(text: text, tab: tab, from: from, done: done)
        item.emptyBefore = Self.empty(tab)
        held.append(item)
        startTimer()
    }

    /// True when the Claude tab's input box is empty (or the screen can't be read).
    static func empty(_ tab: Session) -> Bool {
        guard let screen = ITerm.screenText(of: tab.itermSession) else { return true }
        return InputBox.typed(in: screen) == ""
    }

    /// What the input box check saw, for the log: the typed text or why it is unknown.
    static func seen(_ tab: Session) -> String {
        guard let screen = ITerm.screenText(of: tab.itermSession) else { return "screen unreadable" }
        guard let typed = InputBox.typed(in: screen) else {
            let tail = screen.components(separatedBy: "\n").suffix(8).joined(separator: " ⏎ ")
            return "no input box found; last lines: \(tail)"
        }
        return "typed: \(typed.prefix(80))"
    }

    private func startTimer() {
        guard timer == nil else { return }
        timer = Timer.scheduledTimer(withTimeInterval: Self.checkEvery, repeats: true) { [weak self] _ in self?.check() }
    }

    private func check() {
        var still: [Held] = []
        for item in held {
            let empty = Self.empty(item.tab)
            if empty && item.emptyBefore {
                if item.announced {
                    Log.info("messages", "\(item.from) → \(item.tab.project): input empty — pasting the held message")
                }
                item.done(ITerm.paste(item.text, into: item.tab.itermSession))
                continue
            }
            if !empty && !item.announced {
                announce(item)
            }
            item.emptyBefore = empty
            still.append(item)
        }
        held = still
        if held.isEmpty {
            timer?.invalidate()
            timer = nil
        }
    }

    private func announce(_ item: Held) {
        item.announced = true
        Log.info("messages", "\(item.from) → \(item.tab.project): input not empty — holding the message (\(Self.seen(item.tab)))")
        AlertStore.shared.show(AlertItem(kind: "message", project: item.tab.project, tool: item.tab.shortTool,
                                         title: "Message waiting",
                                         message: "\(item.from) → \(item.tab.project): it is pasted as soon as that tab's input box is empty.",
                                         body: "", session: item.tab.itermSession, date: Date()))
    }
}
