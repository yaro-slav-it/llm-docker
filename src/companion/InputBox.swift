// InputBox — what is typed in a Claude tab's input box, read from the tab's
// visible screen text. A message is pasted only when the box is empty, so a
// half-typed prompt is never sent along with it.
//
// Claude draws its input between two full-width rules:
//     ──────────────
//     > typed text      (or "❯ …"; more lines follow for a long prompt)
//     ──────────────
import Foundation

enum InputBox {
    /// The empty box's grey hint ("Try "…"") is not typing.
    static let hintPrefix = "Try \""

    /// Typed text in the LAST input box on screen: "" when empty, nil when no
    /// input box is visible (Claude is asking a question, or the screen is unknown).
    static func typed(in screen: String) -> String? {
        let lines = screen.components(separatedBy: "\n").map(strip)
        guard let prompt = lines.lastIndex(where: isPromptLine),
              prompt > 0, isRule(lines[prompt - 1]),
              let close = lines[(prompt + 1)...].firstIndex(where: isRule) else { return nil }
        var text = [String(lines[prompt].dropFirst(1))]
        text += lines[(prompt + 1)..<close]
        let typed = text.joined(separator: "\n").trimmingCharacters(in: .whitespacesAndNewlines)
        return typed.hasPrefix(hintPrefix) ? "" : typed
    }

    private static func strip(_ line: String) -> String {
        line.trimmingCharacters(in: CharacterSet(charactersIn: " \u{00A0}\t│"))
    }

    private static func isPromptLine(_ line: String) -> Bool {
        guard let first = line.first, first == ">" || first == "❯" else { return false }
        return line.count == 1 || line.dropFirst().first?.isWhitespace == true
    }

    /// A border line: starts with 10+ rule characters (the top one may carry the chat's title, "──── SaaS ─").
    private static func isRule(_ line: String) -> Bool {
        line.prefix { "─━╭╮╰╯".contains($0) }.count >= 10
    }
}
