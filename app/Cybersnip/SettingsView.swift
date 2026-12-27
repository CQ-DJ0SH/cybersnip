import SwiftUI
import UniformTypeIdentifiers

struct SettingsView: View {
    @EnvironmentObject private var fleet: Fleet
    @State private var picking = false
    @State private var scanning = false
    @State private var scanned: Data?   // certificate file read from a QR code, until the scanner has closed
    @State private var file: Data?
    @State private var fileName = ""
    @State private var password = ""
    @State private var askPassword = false
    @State private var failure: String?
    @State private var working = false
    @State private var confirmRemove = false
    @State private var updating: SnipDevice?   // cybersnip whose update waits for confirmation
    @State private var opened: String?   // "level-position" of the group whose cybersnips are listed

    var body: some View {
        NavigationStack {
            Form {
                certificate
                levels
                Section {
                    LabeledContent("Hold time", value: "\(Int(Fleet.holdSeconds)) seconds")
                    Stepper("Cover closes after \(Int(fleet.coverCloseSeconds)) s",
                            value: $fleet.coverCloseSeconds, in: 4...30, step: 2)
                    Toggle("Haptic feedback", isOn: $fleet.haptics)
                } header: {
                    Text("Safety")
                } footer: {
                    Text("The hold time is fixed.")
                }
                .listRowBackground(Theme.deck)
            }
            .scrollContentBackground(.hidden)
            .background(Theme.ink)
            .navigationTitle("Settings")
            .fileImporter(isPresented: $picking, allowedContentTypes: [.pkcs12, .data]) { result in
                picked(result)
            }
            .sheet(isPresented: $scanning, onDismiss: {
                // the password prompt can only appear once the sheet is gone
                guard let scanned else { return }
                self.scanned = nil
                file = scanned
                fileName = "the scanned certificate"
                password = ""
                askPassword = true
            }) {
                CertificateScanner { scanned = $0 }
            }
            .alert("Password of \(fileName)", isPresented: $askPassword) {
                SecureField("Password", text: $password)
                Button("Import") { importFile() }
                Button("Cancel", role: .cancel) { password = ""; file = nil }
            } message: {
                Text("The password was set when the certificate was issued.")
            }
            .alert("Certificate not imported", isPresented: Binding(get: { failure != nil }, set: { if !$0 { failure = nil } })) {
                Button("OK", role: .cancel) {}
            } message: {
                Text(failure ?? "")
            }
            .alert("Update \(updating?.name ?? "")", isPresented: Binding(get: { updating != nil }, set: { if !$0 { updating = nil } }), presenting: updating) { device in
                Button("Start update") { fleet.update(device: device, start: true) }
                Button("Cancel", role: .cancel) {}
            } message: { device in
                Text("Install firmware version \(device.update.available.map(String.init) ?? "–") over LoRaWAN? The cybersnip keeps its switching state. On battery power the transfer takes hours to days and costs battery charge.")
            }
            .confirmationDialog("Remove the certificate from this phone?", isPresented: $confirmRemove, titleVisibility: .visible) {
                Button("Remove certificate", role: .destructive) { fleet.removeCertificate() }
            } message: {
                Text("The app can no longer switch until a certificate is imported again.")
            }
        }
    }

    /// The certificate is all the app needs: it names the server and identifies this phone.
    private var certificate: some View {
        Section {
            if let credential = fleet.credential {
                LabeledContent("Server", value: credential.server.host ?? credential.server.absoluteString)
                LabeledContent("Certificate", value: credential.name)
                if let tenant = fleet.tenant { LabeledContent("Tenant", value: tenant) }
                if let role = fleet.role { LabeledContent("Role", value: role) }
                HStack(spacing: 8) {
                    Circle().fill(fleet.problem == nil && fleet.tenant != nil ? Theme.live : Theme.cut).frame(width: 9, height: 9)
                    Text(fleet.problem ?? (fleet.tenant != nil ? "Connected" : "Connecting…"))
                        .foregroundStyle(fleet.problem == nil ? Theme.text : Theme.cut)
                }
                Button("Remove certificate", role: .destructive) { confirmRemove = true }
            } else {
                Button {
                    picking = true
                } label: {
                    Label(working ? "Importing…" : "Import certificate…", systemImage: "square.and.arrow.down")
                }
                .disabled(working)
                Button {
                    scanning = true
                } label: {
                    Label("Scan certificate…", systemImage: "qrcode.viewfinder")
                }
                .disabled(working)
            }
        } header: {
            Text("Certificate")
        } footer: {
            Text(fleet.credential == nil
                 ? "Choose the .p12 file you were given, or scan the code the dashboard shows when it issues a certificate, and enter the password. The certificate names the server and identifies this phone; there is no user name and no password for the server."
                 : "The certificate is kept in the keychain of this phone.")
        }
        .listRowBackground(Theme.deck)
    }

    /// One cybersnip of an opened group: name, DevEUI, battery voltage, last contact.
    private func deviceRow(_ device: SnipDevice) -> some View {
        // radio contact of the cybersnip itself; whether it has cut its network is shown by the switch
        let colour = device.offline ? Theme.cable : Theme.live
        return HStack(spacing: 12) {
            // the same guarded switch as on the control screen, for this one cybersnip
            GuardedSwitch(title: device.name, isDisconnected: device.disconnected, size: 64) {
                fleet.toggle(device: device)
            }
            .padding(.bottom, 6)
        VStack(alignment: .leading, spacing: 2) {
            HStack(spacing: 8) {
                // the dot follows the switch: red while the cybersnip has cut its network
                Circle().fill(device.disconnected ? Theme.cut : colour).frame(width: 8, height: 8)
                Text(device.name).font(.subheadline.weight(.medium)).foregroundStyle(Theme.text).lineLimit(1).minimumScaleFactor(0.8)
                Spacer()
                statusSign(offline: device.offline)
            }
            Text("DevEUI: \(device.devEui.uppercased())")
                .font(.caption.monospaced()).foregroundStyle(Theme.mute)
            // a battery symbol instead of the word
            (Text(Image(systemName: "battery.100percent")) + Text(" \(device.batteryV.map { String(format: "%.2f V", $0) } ?? "–") · FW \(device.firmware.map(String.init) ?? "–") · \(Self.ago(device.lastSeen))"))
                .font(.caption).foregroundStyle(Theme.mute).lineLimit(1).minimumScaleFactor(0.8)
                .accessibilityLabel("Battery \(device.batteryV.map { String(format: "%.2f volts", $0) } ?? "unknown"), last contact \(Self.ago(device.lastSeen)), firmware version \(device.firmware.map(String.init) ?? "unknown")")
            // a newer version on offer gets a line of its own under the installed one
            if let offer = device.update.available, device.update.state == nil {
                Group {
                    if fleet.admin {
                        Button("update to FW \(offer)") { updating = device }
                            .fontWeight(.semibold).buttonStyle(.borderless)
                    } else {
                        Text("FW \(offer) available").foregroundStyle(Theme.live)
                    }
                }
                .font(.caption).lineLimit(1)
            }
            updateLine(device)
        }
        .padding(.bottom, 8)   // the switch has room for its lip below: keeps the text level with the plate
        }
    }

    /// Radio contact as a small illuminated sign, like the LINK/CUT sign on the switch:
    /// ONLINE glows green, OFFLINE stays dark.
    private func statusSign(offline: Bool) -> some View {
        let shape = RoundedRectangle(cornerRadius: 3)
        return Text(offline ? "OFFLINE" : "ONLINE")
        .font(Theme.display(7.5))
        .foregroundStyle(offline ? Theme.cable : Theme.live)
        .shadow(color: offline ? .clear : Theme.live.opacity(0.6), radius: 1)
        .fixedSize()
        .padding(.horizontal, 5)
        .padding(.vertical, 3)
        .background(shape.fill(Color(white: 0.03)).overlay(shape.fill(Theme.live.opacity(offline ? 0 : 0.08))))
        .overlay(shape.strokeBorder(Color(white: 0.32), lineWidth: 0.7))
        .accessibilityLabel(offline ? "offline" : "online")
    }

    /// Firmware update of one cybersnip: a button while a newer image is offered, the progress while
    /// it is transferred. Starting and aborting need an admin certificate; others only see the state.
    @ViewBuilder private func updateLine(_ device: SnipDevice) -> some View {
        let u = device.update
        if u.state == "failed" {
            HStack {
                Text("Update failed\(u.error.map { ": \($0)" } ?? "")").font(.caption).foregroundStyle(Theme.cut)
                Spacer()
                if fleet.admin {
                    Button("Clear") { fleet.update(device: device, start: false) }
                        .font(.caption.weight(.medium)).buttonStyle(.borderless)
                }
            }
        } else if let state = u.state {
            let target = u.target.map(String.init) ?? "–"
            HStack {
                Text(state == "ready" ? "Update to FW \(target): restarting"
                     : state == "requested" ? "Update to FW \(target): waiting"
                     : "Update to FW \(target): \(u.progress ?? 0) %")
                    .font(.caption).foregroundStyle(Theme.live)
                Spacer()
                if fleet.admin {
                    Button("Abort") { fleet.update(device: device, start: false) }
                        .font(.caption.weight(.medium)).foregroundStyle(Theme.cut).buttonStyle(.borderless)
                }
            }
        }   // an offer is shown beside the firmware version
    }

    /// "just now", "12 min ago", "3 h ago", "5 d ago".
    private static func ago(_ date: Date?) -> String {
        guard let date else { return "never" }
        let d = Int(Date().timeIntervalSince(date))
        if d < 90 { return "just now" }
        if d < 5400 { return "\((d + 30) / 60) min ago" }
        if d < 172800 { return "\((d + 1800) / 3600) h ago" }
        return "\(d / 86400) d ago"
    }

    /// Levels and groups as set up in the dashboard; they cannot be changed in the app.
    @ViewBuilder private var levels: some View {
        if fleet.tenant != nil {
            // a command or update that was not accepted is reported here as well as on the control screen
            if let failed = fleet.lastCommand {
                Section { Text(failed).font(.footnote).foregroundStyle(Theme.cut) }.listRowBackground(Theme.deck)
            }
            ForEach(fleet.levels) { level in
                Section {
                    ForEach(level.groups) { group in
                        // a tap on a group with cybersnips lists them below it
                        let key = "\(level.id)-\(group.id)"
                        let open = opened == key && !group.members.isEmpty
                        HStack {
                            Text("\(group.id)")
                                .font(.subheadline.monospacedDigit())
                                .foregroundStyle(Theme.mute)
                                .frame(width: 20, alignment: .leading)
                            Text(group.used ? group.name : "unused")
                                .foregroundStyle(group.used ? Theme.text : Theme.cable)
                            Spacer()
                            if group.used {
                                Text("\(group.devices) device\(group.devices == 1 ? "" : "s")")
                                    .font(.subheadline)
                                    .foregroundStyle(group.members.isEmpty ? Theme.mute : Theme.live)
                                if !group.members.isEmpty {
                                    Image(systemName: open ? "chevron.up" : "chevron.down")
                                        .font(.caption.weight(.semibold))
                                        .foregroundStyle(Theme.live)
                                }
                            }
                        }
                        .contentShape(Rectangle())
                        .onTapGesture {
                            guard !group.members.isEmpty else { return }
                            withAnimation { opened = open ? nil : key }
                        }
                        if open {
                            ForEach(group.members) { device in deviceRow(device) }
                        }
                    }
                } header: {
                    Text("Level \(level.id) · \(level.name)")
                } footer: {
                    if level.id == fleet.levels.last?.id { Text("Levels and groups are set up in the dashboard.") }
                }
                .listRowBackground(Theme.deck)
            }
        }
    }

    private func picked(_ result: Result<URL, Error>) {
        switch result {
        case .failure(let error):
            failure = error.localizedDescription
        case .success(let url):
            let scoped = url.startAccessingSecurityScopedResource()
            defer { if scoped { url.stopAccessingSecurityScopedResource() } }
            do {
                file = try Data(contentsOf: url)
                fileName = url.lastPathComponent
                password = ""
                askPassword = true
            } catch {
                failure = error.localizedDescription
            }
        }
    }

    private func importFile() {
        guard let file else { return }
        let secret = password
        password = ""
        self.file = nil
        working = true
        Task {
            do {
                try await fleet.importCertificate(p12: file, password: secret)
            } catch {
                failure = error.localizedDescription
            }
            working = false
        }
    }
}
