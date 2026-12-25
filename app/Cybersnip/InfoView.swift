import SwiftUI

struct InfoView: View {
    private var version: String {
        Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "–"
    }

    var body: some View {
        ZStack {
            Theme.ink.ignoresSafeArea()
            ScrollView {
                VStack(spacing: 18) {
                    LogoView(symbolSize: 150, wordmarkWidth: 280)
                        .padding(.top, 12)
                    Text("Air gap during a cyber attack, via LoRaWAN®.")
                        .font(.headline)
                        .foregroundStyle(Theme.text)
                        .multilineTextAlignment(.center)
                    Text("Version \(version)")
                        .font(.footnote)
                        .foregroundStyle(Theme.mute)

                    card("How it works") {
                        point("lock.open", "Hold the lip on the lower edge of a protective cover for 1 second to lift it.")
                        point("hand.tap", "Hold the button for \(Int(Fleet.holdSeconds)) seconds. Letting go earlier cancels.")
                        point("antenna.radiowaves.left.and.right", "The command goes out via LoRaWAN, independently of the affected network.")
                        point("clock", "Battery devices receive it with their next heartbeat, by default within 5 minutes.")
                        point("scissors", "Latching relays open the cable. The state is kept without power.")
                    }

                    card("Project") {
                        link("cybersnip.de", "https://cybersnip.de/en/")
                        link("Source files on GitHub", "https://github.com/CQ-DJ0SH/cybersnip")
                        Text("Firmware: MIT License. Hardware: CERN-OHL-P-2.0.")
                            .font(.footnote)
                            .foregroundStyle(Theme.mute)
                    }

                    Text("LoRaWAN® is a mark used under license from the LoRa Alliance®.")
                        .font(.caption2)
                        .foregroundStyle(Theme.cable)
                        .multilineTextAlignment(.center)
                        .padding(.bottom, 16)
                }
                .padding(.horizontal, 18)
            }
        }
    }

    private func card(_ title: String, @ViewBuilder content: () -> some View) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            Text(title.uppercased())
                .font(.caption.weight(.bold))
                .kerning(1.2)
                .foregroundStyle(Theme.live)
            content()
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(16)
        .background(Theme.deck, in: RoundedRectangle(cornerRadius: 14))
        .overlay(RoundedRectangle(cornerRadius: 14).strokeBorder(Theme.rule))
    }

    private func point(_ icon: String, _ text: String) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 12) {
            Image(systemName: icon)
                .foregroundStyle(Theme.live)
                .frame(width: 24)
            Text(text)
                .font(.subheadline)
                .foregroundStyle(Theme.text)
        }
    }

    private func link(_ title: String, _ url: String) -> some View {
        Link(destination: URL(string: url)!) {
            HStack {
                Text(title).font(.subheadline.weight(.semibold))
                Spacer()
                Image(systemName: "arrow.up.right").font(.footnote)
            }
        }
    }
}
