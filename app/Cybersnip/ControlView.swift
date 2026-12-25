import SwiftUI

/// Main screen: the logo on top, below it up to three levels that are swiped through sideways.
/// Each level has a central switch for all of its groups and one small switch per group.
struct ControlView: View {
    @EnvironmentObject private var fleet: Fleet
    @State private var current = 1

    private var level: SnipLevel? { fleet.levels.first { $0.id == current } }

    var body: some View {
        ZStack {
            Theme.ink.ignoresSafeArea()
            VStack(spacing: 0) {
                LogoView(symbolSize: 84, wordmarkWidth: 190)
                    .padding(.top, 4)
                header.padding(.top, 8)
                TabView(selection: $current) {
                    ForEach(fleet.levels.prefix(Fleet.maxLevels)) { level in
                        LevelPage(level: level).tag(level.id)
                    }
                }
                .tabViewStyle(.page(indexDisplayMode: .never))
                .overlay { arrows }
                // a line appears only when there is something to say
                if let footer {
                    Text(footer)
                        .font(.footnote)
                        .foregroundStyle(fleet.credential == nil ? Theme.mute : Theme.cut)
                        .multilineTextAlignment(.center)
                        .lineLimit(2)
                        .minimumScaleFactor(0.7)
                        .padding(.horizontal, 20)
                        .padding(.bottom, 10)
                }
                pageMarks.padding(.bottom, 10)
            }
        }
    }

    /// No certificate, no connection or a command that was not sent; otherwise nothing.
    private var footer: String? {
        if fleet.credential == nil { return "Import your certificate in Settings to connect." }
        return fleet.problem ?? fleet.lastCommand
    }

    /// Large arrows beside the main switch show that there are further levels; a tap goes there.
    private var arrows: some View {
        let ids = fleet.levels.prefix(Fleet.maxLevels).map(\.id)
        let index = ids.firstIndex(of: current) ?? 0
        return HStack {
            arrow("chevron.left", to: index > 0 ? ids[index - 1] : nil, label: "Previous level")
            Spacer()
            arrow("chevron.right", to: index < ids.count - 1 ? ids[index + 1] : nil, label: "Next level")
        }
        .padding(.horizontal, 14)
        .offset(y: -10)   // level with the main switch
    }

    @ViewBuilder private func arrow(_ symbol: String, to target: Int?, label: String) -> some View {
        if let target {
            Button {
                withAnimation { current = target }
            } label: {
                Image(systemName: symbol)
                    .font(.system(size: 54, weight: .light))
                    .foregroundStyle(Theme.cable)
                    .frame(width: 60, height: 120)
                    .contentShape(Rectangle())
            }
            .accessibilityLabel(label)
        } else {
            Color.clear.frame(width: 60, height: 120)
        }
    }

    /// One mark per level, at the bottom directly above the tab bar.
    private var pageMarks: some View {
        HStack(spacing: 7) {
            ForEach(fleet.levels.prefix(Fleet.maxLevels)) { level in
                Capsule()
                    .fill(level.id == current ? Theme.live : Theme.rule)
                    .frame(width: level.id == current ? 18 : 7, height: 7)
            }
        }
        .animation(.easeOut(duration: 0.2), value: current)
        .accessibilityElement()
        .accessibilityLabel("Level \(current) of \(min(fleet.levels.count, Fleet.maxLevels))")
    }

    /// Name and state of the level shown.
    private var header: some View {
        VStack(spacing: 6) {
            if let level {
                let cut = level.cut
                HStack(spacing: 8) {
                    Circle().fill(!fleet.connected ? Theme.cable : cut == 0 ? Theme.live : Theme.cut).frame(width: 9, height: 9)
                    Text(fleet.credential == nil ? "No certificate"
                         : !fleet.connected ? "Not connected to the server"
                         : cut == 0 ? "\(level.name) · \(level.devices) cybersnips connected"
                                    : "\(level.name) · \(cut) of \(level.devices) disconnected")
                        .font(.subheadline.weight(.medium))
                        .foregroundStyle(fleet.connected && cut > 0 ? Theme.cut : Theme.mute)
                        .lineLimit(1)
                        .minimumScaleFactor(0.7)
                }
            }
        }
        .padding(.horizontal, 16)
    }
}

/// One level: four group switches, the main switch, four group switches.
private struct LevelPage: View {
    @EnvironmentObject private var fleet: Fleet
    let level: SnipLevel

    var body: some View {
        VStack(spacing: 0) {
            Spacer(minLength: 20)
            row(level.groups.prefix(4))
            Spacer(minLength: 40)
            // the lip of the large switch reaches further down: same visible gap as under the group switches
            VStack(spacing: 11) {
                GuardedSwitch(title: "all groups of \(level.name)", isDisconnected: level.allDisconnected, size: 176) {
                    fleet.setAll(level: level.id, disconnected: !level.allDisconnected)
                }
                .opacity(level.devices > 0 ? 1 : 0.3)
                .allowsHitTesting(level.devices > 0)
                Text("ALL GROUPS")
                    .font(.system(size: 12, weight: .semibold, design: .monospaced))
                    .kerning(2)
                    .foregroundStyle(Theme.text)
            }
            Spacer(minLength: 24)
            row(level.groups.dropFirst(4).prefix(4))
            Spacer(minLength: 8)
        }
    }

    private func row(_ groups: ArraySlice<SnipGroup>) -> some View {
        HStack(alignment: .top, spacing: 12) {
            ForEach(groups) { group in
                VStack(spacing: 5) {
                    GuardedSwitch(title: group.name, isDisconnected: group.disconnected, size: 76) {
                        fleet.toggle(level: level.id, group: group.id)
                    }
                    .allowsHitTesting(group.usable)
                    // name and number of devices close together
                    VStack(spacing: 0) {
                    Text(group.used ? group.name : "unused")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(Theme.text)
                        .lineLimit(1)
                        .minimumScaleFactor(0.7)
                    Text(!group.used ? " " : group.disconnected ? "disconnected"
                         : group.cut > 0 ? "\(group.cut) of \(group.devices) cut" : "\(group.devices) device\(group.devices == 1 ? "" : "s")")
                        .font(.caption2)
                        .foregroundStyle(group.cut > 0 ? Theme.cut : Theme.mute)
                    }
                }
                .frame(width: 80)
                // a position without a group, or a group without cybersnips, is greyed out
                .opacity(group.usable ? 1 : 0.3)
            }
        }
    }
}
