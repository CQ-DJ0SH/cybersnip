import SwiftUI

/// The server's log: the last commands and changes of the setup, newest first.
struct LogView: View {
    /// Entries per request, as the server sends them: a full page means there may be older ones.
    private static let page = 200
    private static let refreshSeconds = 10.0

    @EnvironmentObject private var fleet: Fleet
    @State private var entries: [LogEntry]?
    @State private var more = false        // older entries may exist
    @State private var loading = false
    @State private var failure: String?

    var body: some View {
        NavigationStack {
            List {
                if let failure {
                    Text(failure).font(.footnote).foregroundStyle(Theme.cut).listRowBackground(Theme.deck)
                }
                if fleet.credential == nil {
                    hint("Import a certificate in Settings to see the log.")
                } else if let entries {
                    if entries.isEmpty { hint("Nothing yet.") }
                    ForEach(entries) { entry in
                        VStack(alignment: .leading, spacing: 3) {
                            Text("\(entry.action) – \(entry.detail)")
                                .font(.subheadline)
                                .foregroundStyle(Theme.text)
                            Text("\(Date(timeIntervalSince1970: entry.ts).formatted(date: .numeric, time: .standard)) · \(entry.who)")
                                .font(.caption)
                                .foregroundStyle(Theme.mute)
                        }
                        .listRowBackground(Theme.deck)
                    }
                    if more {
                        Button(loading ? "Loading…" : "Load older") { Task { await older() } }
                            .disabled(loading)
                            .frame(maxWidth: .infinity)
                            .listRowBackground(Theme.deck)
                    }
                } else if failure == nil {
                    hint("Loading…")
                }
            }
            .scrollContentBackground(.hidden)
            .background(Theme.ink)
            .navigationTitle("Log")
        }
        // read while the tab is shown; later readings only put new entries on top, so the place in the list is kept
        .task(id: fleet.credential?.name) {
            entries = nil
            while !Task.isCancelled {
                await newest()
                try? await Task.sleep(for: .seconds(Self.refreshSeconds))
            }
        }
    }

    private func hint(_ text: String) -> some View {
        Text(text).font(.subheadline).foregroundStyle(Theme.mute).listRowBackground(Theme.deck)
    }

    private func newest() async {
        do {
            guard let page = try await fleet.log() else { entries = nil; return }
            if let known = entries {
                entries = page.filter { $0.id > (known.first?.id ?? 0) } + known
            } else {
                entries = page
                more = page.count >= Self.page
            }
            failure = nil
        } catch is CancellationError {
        } catch {
            if (error as? URLError)?.code != .cancelled { failure = error.localizedDescription }
        }
    }

    private func older() async {
        guard let last = entries?.last else { return }
        loading = true
        defer { loading = false }
        do {
            let page = try await fleet.log(before: last.id) ?? []
            entries = (entries ?? []) + page
            more = page.count >= Self.page
            failure = nil
        } catch {
            failure = error.localizedDescription
        }
    }
}
