import CoreText
import SwiftUI

/// Colours of the cybersnip style, as on cybersnip.de.
enum Theme {
    static let ink = Color(red: 0x0B / 255, green: 0x12 / 255, blue: 0x20 / 255)
    static let deck = Color(red: 0x10 / 255, green: 0x1A / 255, blue: 0x2C / 255)
    static let rule = Color(red: 0x24 / 255, green: 0x32 / 255, blue: 0x4A / 255)
    static let cable = Color(red: 0x5B / 255, green: 0x6B / 255, blue: 0x82 / 255)
    static let text = Color(red: 0xE6 / 255, green: 0xED / 255, blue: 0xF7 / 255)
    static let mute = Color(red: 0xA9 / 255, green: 0xB6 / 255, blue: 0xC8 / 255)
    static let live = Color(red: 0x2B / 255, green: 0xE3 / 255, blue: 0x8F / 255)
    static let cut = Color(red: 0xFF / 255, green: 0x5A / 255, blue: 0x4E / 255)

    /// Neuropol, the typeface of the wordmark, at a fixed size.
    static func display(_ size: CGFloat) -> Font { .custom("Neuropol-Regular", fixedSize: size) }

    /// Makes the bundled Neuropol font file available to the app.
    static func registerFonts() {
        guard let url = Bundle.main.url(forResource: "neuropol", withExtension: "otf") else { return }
        CTFontManagerRegisterFontsForURL(url as CFURL, .process, nil)
    }
}

/// Firmware update of one cybersnip as the server reports it.
struct SnipUpdate {
    var available: Int?      // newer version on offer
    var state: String?       // requested, receiving, ready, failed
    var progress: Int?       // per cent
    var target: Int?         // version being installed
    var error: String?
}

/// One cybersnip as the server reports it; shown in the settings.
struct SnipDevice: Identifiable {
    var id: String { devEui }
    let devEui: String       // LoRaWAN DevEUI
    let name: String
    let batteryV: Double?
    let firmware: Int?       // firmware version, nil: not reported yet
    let lastSeen: Date?      // nil: never heard
    let offline: Bool
    let disconnected: Bool
    var update = SnipUpdate()
}

/// One of the eight positions of a level: a group of cybersnips that is switched together.
/// A position the dashboard has not given a group is unused and shown greyed out.
struct SnipGroup: Identifiable {
    let id: Int          // position 1...8
    var name: String
    var devices: Int
    var cut = 0          // devices of the group that are disconnected
    var used = true
    var members: [SnipDevice] = []

    var disconnected: Bool { devices > 0 && cut == devices }
    /// Something to switch: a named position with at least one cybersnip.
    var usable: Bool { used && devices > 0 }
}

/// One level of the control screen: a main switch and eight positions.
/// The levels are swiped through sideways.
struct SnipLevel: Identifiable {
    let id: Int
    var name: String
    var groups: [SnipGroup]
    var devices = 0
    var cut = 0
    var offline = 0

    var allDisconnected: Bool { devices > 0 && cut == devices }
}

/// State of the app: the certificate, and the levels as the server reports them.
@MainActor
final class Fleet: ObservableObject {
    /// At most this many levels can be set up.
    static let maxLevels = 3
    /// Seconds the switch under the cover has to be held.
    static let holdSeconds = 3.0
    /// How long the grip lip of a cover has to be held before the cover opens.
    static let lipSeconds = 1.0
    /// Seconds between two readings of the server while the app is in front.
    static let refreshSeconds = 5.0

    @Published var levels: [SnipLevel] = Fleet.empty
    @Published var lastCommand: String?
    /// Certificate in use; nil until one has been imported.
    @Published private(set) var credential: Credential?
    @Published private(set) var tenant: String?
    @Published private(set) var role: String?
    /// Why the server cannot be read at the moment; nil while it answers.
    @Published private(set) var problem: String?
    @Published var haptics = true
    @Published var coverCloseSeconds = 8.0

    private var link: ServerLink?
    private var polling: Task<Void, Never>?

    /// Three levels with eight unused positions: what is shown without a certificate.
    private static var empty: [SnipLevel] {
        (1...maxLevels).map { no in
            SnipLevel(id: no, name: "Level \(no)", groups: (1...8).map { SnipGroup(id: $0, name: "", devices: 0, used: false) })
        }
    }

    init() {
        if let stored = CredentialStore.load() { use(stored) }
    }

    var connected: Bool { credential != nil && problem == nil && tenant != nil }

    private func use(_ credential: Credential) {
        link?.close()
        self.credential = credential
        link = ServerLink(credential: credential)
        problem = nil
    }

    /// Opens a certificate file, keeps it in the keychain and reads the server.
    func importCertificate(p12: Data, password: String) async throws {
        let credential = try Credential(p12: p12, password: password)
        CredentialStore.save(p12: p12, password: password)
        use(credential)
        await refresh()
    }

    func removeCertificate() {
        CredentialStore.remove()
        link?.close()
        link = nil
        credential = nil
        tenant = nil
        role = nil
        problem = nil
        levels = Fleet.empty
        lastCommand = nil
    }

    /// Reads the server every few seconds until `stopPolling` is called.
    func startPolling() {
        polling?.cancel()
        polling = Task { [weak self] in
            while !Task.isCancelled {
                await self?.refresh()
                try? await Task.sleep(for: .seconds(Fleet.refreshSeconds))
            }
        }
    }

    func stopPolling() {
        polling?.cancel()
        polling = nil
    }

    /// A page of the server's log; nil without a certificate. Throws when the server cannot be read.
    func log(before: Int? = nil) async throws -> [LogEntry]? {
        guard let link else { return nil }
        return try await link.log(before: before)
    }

    func refresh() async {
        guard let link else { return }
        do {
            let config = try await link.config()
            guard link === self.link else { return }
            tenant = config.tenant
            role = config.role
            problem = nil
            levels = config.levels.prefix(Fleet.maxLevels).map { level in
                SnipLevel(id: level.no, name: level.name,
                          groups: level.groups.map { group in
                              SnipGroup(id: group.position, name: group.name ?? "", devices: group.devices,
                                        cut: group.disconnected, used: group.used,
                                        members: level.snips.filter { $0.position == group.position }.map {
                                            SnipDevice(devEui: $0.dev_eui, name: $0.name, batteryV: $0.battery_v, firmware: $0.version,
                                                       lastSeen: $0.last_seen.map { Date(timeIntervalSince1970: $0) },
                                                       offline: $0.offline, disconnected: $0.state == "disconnected",
                                                       update: SnipUpdate(available: $0.update?.available, state: $0.update?.state,
                                                                          progress: $0.update?.progress, target: $0.update?.target,
                                                                          error: $0.update?.error))
                                        })
                          },
                          devices: level.snips.count,
                          cut: level.snips.filter { $0.state == "disconnected" }.count,
                          offline: level.snips.filter(\.offline).count)
            }
        } catch {
            guard link === self.link else { return }
            problem = error is ServerLink.Failure ? error.localizedDescription
                                                  : "Server not reachable: \(error.localizedDescription)"
        }
    }

    func setAll(level: Int, disconnected: Bool) {
        guard let l = levels.first(where: { $0.id == level }) else { return }
        send(disconnect: disconnected, level: level, position: nil, what: "all cybersnips of \(l.name)")
    }

    func toggle(level: Int, group: Int) {
        guard let g = levels.first(where: { $0.id == level })?.groups.first(where: { $0.id == group }) else { return }
        send(disconnect: !g.disconnected, level: level, position: group, what: g.name)
    }

    /// Only an admin certificate may start or abort firmware updates.
    var admin: Bool { role == "admin" }

    /// Starts (or, with `start` false, aborts or clears) the firmware update of one cybersnip.
    func update(device: SnipDevice, start: Bool) {
        guard let link else { return }
        Task {
            do {
                try await link.update(devEui: device.devEui, start: start)
                lastCommand = nil
            } catch {
                note("Update of \(device.name) not \(start ? "started" : "aborted"): \(error.localizedDescription)")
            }
            await refresh()
        }
    }

    /// Switches one cybersnip; used by the device list in the settings.
    func toggle(device: SnipDevice) {
        send(disconnect: !device.disconnected, level: 0, position: nil, what: device.name, devEui: device.devEui)
    }

    private func send(disconnect: Bool, level: Int, position: Int?, what: String, devEui: String? = nil) {
        guard let link else { return }
        Task {
            do {
                if let devEui { try await link.send(disconnect: disconnect, devEui: devEui) }
                else { try await link.send(disconnect: disconnect, level: level, position: position) }
                lastCommand = nil   // a command that went through needs no line; the switch shows the new state
            } catch {
                note("\(disconnect ? "Disconnect" : "Reconnect") of \(what) not sent: \(error.localizedDescription)")
            }
            await refresh()
        }
    }

    private func note(_ text: String) {
        let time = Date().formatted(date: .omitted, time: .shortened)
        lastCommand = "\(text) · \(time)"
    }
}

@main
struct CybersnipApp: App {
    @StateObject private var fleet = Fleet()
    @Environment(\.scenePhase) private var scenePhase

    init() { Theme.registerFonts() }

    var body: some Scene {
        WindowGroup {
            TabView {
                ControlView()
                    .tabItem { Label("Control", systemImage: "power") }
                SettingsView()
                    .tabItem { Label("Settings", systemImage: "gearshape") }
                LogView()
                    .tabItem { Label("Log", systemImage: "clock.arrow.circlepath") }
                InfoView()
                    .tabItem { Label("Info", systemImage: "info.circle") }
            }
            .environmentObject(fleet)
            .tint(Theme.live)
            .preferredColorScheme(.dark)
            .onChange(of: scenePhase, initial: true) { _, phase in
                if phase == .active { fleet.startPolling() } else { fleet.stopPolling() }
            }
        }
    }
}

/// Symbol above the wordmark, as in the main logo.
struct LogoView: View {
    var symbolSize: CGFloat = 110
    var wordmarkWidth: CGFloat = 230

    var body: some View {
        VStack(spacing: 4) {
            Image("Symbol").resizable().scaledToFit().frame(height: symbolSize)
            Image("Wordmark").resizable().scaledToFit().frame(width: wordmarkWidth)
        }
        .accessibilityElement()
        .accessibilityLabel("cybersnip")
    }
}
