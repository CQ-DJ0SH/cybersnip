import SwiftUI

/// A push button under a hinged protective cover. The cover is lifted with a tap;
/// the switch underneath has to be held for `Fleet.holdSeconds` before it fires.
struct GuardedSwitch: View {
    let title: String
    let isDisconnected: Bool
    var size: CGFloat = 76
    let action: () -> Void

    @EnvironmentObject private var fleet: Fleet
    @State private var coverOpen = false
    @State private var pressStart: Date?
    @State private var progress = 0.0
    @State private var closeTask: Task<Void, Never>?
    /// Set once the switch has snapped over; the cover then stays open until it is closed by hand.
    @State private var fired = false

    private var large: Bool { size > 120 }
    /// Colour of the action the switch will perform.
    private var actionColor: Color { isDisconnected ? Theme.live : Theme.cut }

    var body: some View {
        ZStack {
            plate
            button.padding(size * 0.17)
            cover
        }
        .frame(width: size, height: size)
        .accessibilityElement(children: .contain)
    }

    private var radius: CGFloat { size * 0.07 }
    /// Grey of the mounting plate, between the deck and the cable grey of the style.
    private static let plateGrey = Color(red: 0.25, green: 0.29, blue: 0.36)
    private static let plateStripe = Color(red: 0.68, green: 0.59, blue: 0.24)

    /// Mounting plate with a screw in each corner. A light bevel, a thin side below and a soft
    /// shadow make it stand out from the surface.
    private var plate: some View {
        RoundedRectangle(cornerRadius: radius)
            .fill(Self.plateGrey)
            // diagonal stripes in a muted yellow
            .overlay(
                DiagonalStripes(step: size * 0.26)
                    .stroke(Self.plateStripe.opacity(0.32), lineWidth: size * 0.09)
                    .clipShape(RoundedRectangle(cornerRadius: radius))
            )
            // light from the upper left
            .overlay(RoundedRectangle(cornerRadius: radius).fill(LinearGradient(
                colors: [.white.opacity(0.12), .clear, .black.opacity(0.18)], startPoint: .topLeading, endPoint: .bottom)))
            // bevelled edge: lit at the top, in shadow at the bottom
            .overlay(RoundedRectangle(cornerRadius: radius).strokeBorder(LinearGradient(
                colors: [.white.opacity(0.4), Theme.cable, .black.opacity(0.5)], startPoint: .top, endPoint: .bottom),
                lineWidth: max(1, size * 0.012)))
            // side of the plate and its shadow
            .background(RoundedRectangle(cornerRadius: radius).fill(Color(red: 0.15, green: 0.18, blue: 0.22))
                .offset(y: size * 0.022)
                .shadow(color: .black.opacity(0.45), radius: size * 0.025, y: size * 0.02))
            .overlay {
                let inset = size * 0.13
                ForEach(0..<4, id: \.self) { i in
                    SocketScrew(diameter: size * 0.105, turn: [12.0, 41, 27, 53][i])
                        .position(x: i % 2 == 0 ? inset : size - inset, y: i < 2 ? inset : size - inset)
                }
            }
            .onTapGesture { if coverOpen { setCover(open: false) } }
    }

    /// Round push button under the cover. It is lit green while connected and red once snipped.
    /// It has to be held for the hold time; the dashed ring around it shows the progress.
    private var button: some View {
        ZStack {
            // illuminated state sign above the button: LINK in green, CUT in red;
            // the sign has the same width for both words
            ledSign(lit: true, color: isDisconnected ? Theme.cut : Theme.live) {
                ZStack {
                    Text("LINK").hidden()
                    Text("CUT").hidden()
                    Text(isDisconnected ? "CUT" : "LINK")
                }
                .font(Theme.display(max(7, size * 0.085)))
            }
            .offset(y: -size * 0.355)
            // plain marking below the button
            HStack(spacing: size * 0.025) {
                Image(systemName: "scissors").foregroundStyle(Theme.text)
                Text("snip").kerning(size * 0.01)
            }
            .font(Theme.display(max(9, size * 0.1)))
            .foregroundStyle(isDisconnected ? Theme.cut : Theme.live)
            .fixedSize()
            .offset(y: size * 0.355)
            // hold progress around the button
            Circle()
                .trim(from: 0, to: progress)
                .stroke(actionColor, style: StrokeStyle(lineWidth: large ? 3 : 2, lineCap: .butt, dash: [size * 0.03, size * 0.022]))
                .rotationEffect(.degrees(-90))
                .frame(width: size * 0.53, height: size * 0.53)
            PushButton(size: size, lamp: isDisconnected ? Theme.cut : Theme.live, pressed: pressStart != nil)
            countdown
        }
        .contentShape(Rectangle())
        .onLongPressGesture(minimumDuration: Fleet.holdSeconds, maximumDistance: 60, perform: fire, onPressingChanged: pressing)
        .allowsHitTesting(coverOpen)
        .accessibilityLabel("\(isDisconnected ? "Reconnect" : "Disconnect") \(title)")
        .accessibilityHint("Hold for \(Int(Fleet.holdSeconds)) seconds")
        .accessibilityAddTraits(.isButton)
    }

    /// Illuminated sign: a dark window in which the legend glows in `color` when lit and is
    /// only faintly visible when not.
    private func ledSign(lit: Bool, color: Color, @ViewBuilder legend: () -> some View) -> some View {
        let corner = size * 0.025
        return legend()
            .foregroundStyle(lit ? color : color.opacity(0.22))
            .shadow(color: lit ? color : .clear, radius: size * 0.025)
            .fixedSize()
            .padding(.horizontal, size * 0.05)
            .padding(.vertical, size * 0.018)
            .background(
                RoundedRectangle(cornerRadius: corner)
                    .fill(Color(white: 0.03))
                    .overlay(RoundedRectangle(cornerRadius: corner).fill(color.opacity(lit ? 0.16 : 0)))
            )
            .overlay(RoundedRectangle(cornerRadius: corner).strokeBorder(Color(white: 0.32), lineWidth: max(0.5, size * 0.006)))
            .shadow(color: lit ? color.opacity(0.55) : .clear, radius: size * 0.035)
            .animation(.easeOut(duration: 0.25), value: lit)
    }

    /// Seconds left while the button is held, beside it.
    @ViewBuilder private var countdown: some View {
        if let start = pressStart {
            TimelineView(.periodic(from: start, by: 0.1)) { context in
                let left = max(0, Fleet.holdSeconds - context.date.timeIntervalSince(start))
                Text("\(Int(left.rounded(.up)))")
                    .font(Theme.display(max(9, size * 0.12)))
                    .foregroundStyle(Theme.text)
            }
            .frame(width: size * 0.18)
            .offset(x: size * 0.395)
        } else if large {
            Text("HOLD\n\(Int(Fleet.holdSeconds)) s")
                .font(Theme.display(9))
                .multilineTextAlignment(.center)
                .foregroundStyle(Theme.mute)
                .frame(width: size * 0.22)
            .offset(x: -size * 0.335)
        }
    }

    /// Protective cover, hinged at the top edge. Closed it lies over the switch,
    /// open it stands up and shows its hollow inside.
    private var cover: some View {
        ZStack {
            ZStack {
                coverOutside.opacity(coverOpen ? 0 : 1)
                coverInside.opacity(coverOpen ? 1 : 0)
            }
            .rotation3DEffect(.degrees(coverOpen ? 101 : 0), axis: (x: 1, y: 0, z: 0), anchor: .top, perspective: 0.16)
            // The cover itself takes no touches: it opens only when the grip lip is held, and when raised
            // it must not take the touches meant for the button.
            .allowsHitTesting(false)
            hinge
            // touch area of the grip lip at the free edge, somewhat larger than the lip itself
            Color.clear
                .contentShape(Rectangle())
                .frame(width: size * 0.56, height: max(30, size * 0.2))
                .offset(y: size * 0.5)
                .onLongPressGesture(minimumDuration: Fleet.lipSeconds, maximumDistance: 40) { setCover(open: true) }
                .allowsHitTesting(!coverOpen)
                .accessibilityLabel("Protective cover of \(title)")
                .accessibilityValue(coverOpen ? "open" : "closed")
                .accessibilityAddTraits(.isButton)
        }
    }

    private var coverShape: RoundedRectangle { RoundedRectangle(cornerRadius: radius) }

    /// Outer face: a clear, green-tinted shell of moulded plastic. Thick walls, the inner edge
    /// of the walls, a hard reflection and the shadow of the rim on the plate give it depth;
    /// the button stays visible through it.
    private var coverOutside: some View {
        let wall = size * 0.06
        let inner = RoundedRectangle(cornerRadius: max(1, radius - wall * 0.6))
        return ZStack {
            // shadow of the rim on the plate below
            coverShape
                .strokeBorder(.black.opacity(0.55), lineWidth: wall)
                .blur(radius: size * 0.02)
                .offset(x: size * 0.012, y: size * 0.03)
                .clipShape(coverShape)
            // top face
            coverShape.fill(Guard.body.opacity(0.2))
            // hard reflection running diagonally across the top face
            inner
                .fill(LinearGradient(stops: [
                    .init(color: .clear, location: 0.26),
                    .init(color: .white.opacity(0.26), location: 0.265),
                    .init(color: .white.opacity(0.14), location: 0.39),
                    .init(color: .clear, location: 0.395),
                    .init(color: .clear, location: 0.46),
                    .init(color: .white.opacity(0.16), location: 0.465),
                    .init(color: .white.opacity(0.09), location: 0.51),
                    .init(color: .clear, location: 0.515),
                ], startPoint: .topLeading, endPoint: .bottomTrailing))
                .padding(wall)
            // walls, seen through their thickness: lit from above, dark below
            coverShape.strokeBorder(LinearGradient(colors: [Guard.mark.opacity(0.75), Guard.top.opacity(0.6), Guard.line.opacity(0.85)],
                                                   startPoint: .top, endPoint: .bottom), lineWidth: wall)
            // inner edge of the walls
            inner
                .strokeBorder(LinearGradient(colors: [.black.opacity(0.4), .white.opacity(0.35)], startPoint: .top, endPoint: .bottom),
                              lineWidth: max(0.5, size * 0.008))
                .padding(wall)
            // outer edge
            coverShape.strokeBorder(LinearGradient(colors: [.white.opacity(0.8), Guard.line], startPoint: .top, endPoint: .bottom),
                                    lineWidth: max(0.5, size * 0.008))
            // grip lip at the free edge
            RoundedRectangle(cornerRadius: size * 0.015)
                .fill(LinearGradient(colors: [Guard.mark.opacity(0.8), Guard.top.opacity(0.85), Guard.line], startPoint: .top, endPoint: .bottom))
                .frame(width: size * 0.36, height: size * 0.05)
                .offset(y: size * 0.5)
        }
    }

    /// Inner face, seen when the cover stands open.
    private var coverInside: some View {
        let wall = size * 0.06
        return ZStack {
            coverShape.fill(Guard.body.opacity(0.4))
            RoundedRectangle(cornerRadius: radius * 0.5)
                .fill(Guard.inside.opacity(0.6))
                .padding(wall)
            // The raised cover is seen from below and strongly foreshortened, so the warning is
            // drawn upside down and stretched to read normally.
            Text("DANGER")
                .font(Theme.display(size * 0.085))
                .kerning(size * 0.03)
                .foregroundStyle(Guard.mark)
                .fixedSize()
                .scaleEffect(x: 1, y: -4)
            coverShape.strokeBorder(LinearGradient(colors: [Guard.line.opacity(0.9), Guard.top.opacity(0.7), Guard.mark.opacity(0.8)],
                                                   startPoint: .top, endPoint: .bottom), lineWidth: wall)
        }
    }

    /// Hinge: a steel pin through two brackets at the top edge.
    private var hinge: some View {
        ZStack {
            Rectangle()
                .fill(LinearGradient(colors: [Color(white: 0.75), Color(white: 0.38)], startPoint: .top, endPoint: .bottom))
                .frame(width: size * 0.62, height: max(2, size * 0.028))
            HStack(spacing: size * 0.3) {
                ForEach(0..<2, id: \.self) { _ in
                    Rectangle()
                        .fill(Color(white: 0.09))
                        .overlay(Rectangle().strokeBorder(Color(white: 0.3), lineWidth: 0.5))
                        .frame(width: size * 0.11, height: size * 0.075)
                }
            }
        }
        .offset(y: -size * 0.5)
        .allowsHitTesting(false)
    }

    private func setCover(open: Bool) {
        closeTask?.cancel()
        withAnimation(.spring(response: 0.38, dampingFraction: 0.72)) { coverOpen = open }
        if fleet.haptics { UIImpactFeedbackGenerator(style: .rigid).impactOccurred() }
        if open { scheduleClose() }
    }

    /// The cover falls shut again if the switch is left alone.
    private func scheduleClose() {
        closeTask?.cancel()
        let seconds = fleet.coverCloseSeconds
        closeTask = Task { @MainActor in
            try? await Task.sleep(for: .seconds(seconds))
            if !Task.isCancelled, pressStart == nil { setCover(open: false) }
        }
    }

    private func pressing(_ down: Bool) {
        if down {
            closeTask?.cancel()
            fired = false
            pressStart = Date()
            if fleet.haptics { UIImpactFeedbackGenerator(style: .medium).impactOccurred() }
            withAnimation(.linear(duration: Fleet.holdSeconds)) { progress = 1 }
        } else {
            pressStart = nil
            withAnimation(.easeOut(duration: 0.25)) { progress = 0 }
            if coverOpen, !fired { scheduleClose() }
        }
    }

    private func fire() {
        if fleet.haptics { UINotificationFeedbackGenerator().notificationOccurred(.success) }
        fired = true
        closeTask?.cancel()
        pressStart = nil
        // change the lamp colour and clear the ring
        withAnimation(.easeOut(duration: 0.25)) {
            action()
            progress = 0
        }
    }
}

/// Colours of the cover: the live green of the style, matte and darkened.
private enum Guard {
    static let top = Color(red: 0.17, green: 0.60, blue: 0.42)
    static let body = Color(red: 0.14, green: 0.52, blue: 0.36)
    static let rail = Color(red: 0.10, green: 0.40, blue: 0.28)
    static let field = Color(red: 0.12, green: 0.46, blue: 0.32)
    static let inside = Color(red: 0.05, green: 0.21, blue: 0.15)
    static let line = Color(red: 0.07, green: 0.29, blue: 0.20)
    static let mark = Color(red: 0.86, green: 1.0, blue: 0.93)
}

/// Round illuminated push button seen from above: metal bezel, dark gap and a domed cap
/// that glows in the lamp colour. While pressed, the cap sits lower.
private struct PushButton: View {
    let size: CGFloat
    let lamp: Color
    let pressed: Bool

    var body: some View {
        ZStack {
            // bezel
            Circle()
                .fill(LinearGradient(colors: [Color(white: 0.85), Color(white: 0.38)], startPoint: .top, endPoint: .bottom))
                .overlay(Circle().strokeBorder(Color(white: 0.2), lineWidth: 0.5))
                .frame(width: size * 0.44, height: size * 0.44)
                .shadow(color: .black.opacity(0.5), radius: size * 0.02, y: size * 0.015)
            Circle().fill(Color(white: 0.07)).frame(width: size * 0.36, height: size * 0.36)
            // cap
            Circle()
                .fill(RadialGradient(colors: [lamp, lamp.opacity(0.55)], center: UnitPoint(x: 0.38, y: 0.32),
                                     startRadius: 0, endRadius: size * 0.2))
                .overlay(Circle().fill(.black.opacity(pressed ? 0.28 : 0)))
                .overlay(Circle().strokeBorder(LinearGradient(colors: [.white.opacity(0.55), .black.opacity(0.4)],
                                                              startPoint: .top, endPoint: .bottom), lineWidth: max(0.6, size * 0.012)))
                .frame(width: size * 0.32, height: size * 0.32)
                .scaleEffect(pressed ? 0.93 : 1)
                .shadow(color: lamp.opacity(pressed ? 0.2 : 0.7), radius: size * 0.04)
                .animation(.easeOut(duration: 0.12), value: pressed)
        }
    }
}

/// Socket head cap screw (hex socket) seen from above: raised cylindrical head with a
/// chamfered rim and a recessed hexagon.
private struct SocketScrew: View {
    let diameter: CGFloat
    /// Rotation of the socket in degrees, so that the four screws do not look identical.
    let turn: Double

    var body: some View {
        ZStack {
            // side of the head, seen as a rim below the top face
            Circle()
                .fill(LinearGradient(colors: [Color(white: 0.55), Color(white: 0.12)], startPoint: .top, endPoint: .bottom))
                .offset(y: diameter * 0.07)
            // top face
            Circle()
                .fill(LinearGradient(colors: [Color(white: 0.86), Color(white: 0.5)], startPoint: .topLeading, endPoint: .bottomTrailing))
            // chamfer
            Circle()
                .strokeBorder(LinearGradient(colors: [.white.opacity(0.9), Color(white: 0.3)],
                                             startPoint: .topLeading, endPoint: .bottomTrailing), lineWidth: max(0.6, diameter * 0.09))
            // socket: dark recess, its upper walls in shadow, the lower ones catching light
            Hexagon()
                .fill(LinearGradient(colors: [Color(white: 0.02), Color(white: 0.22)], startPoint: .top, endPoint: .bottom))
                .overlay(Hexagon().stroke(LinearGradient(colors: [Color(white: 0.1), Color(white: 0.75)],
                                                         startPoint: .top, endPoint: .bottom), lineWidth: max(0.5, diameter * 0.05)))
                .frame(width: diameter * 0.56, height: diameter * 0.56)
                .rotationEffect(.degrees(turn))
        }
        .frame(width: diameter, height: diameter)
        .shadow(color: .black.opacity(0.6), radius: diameter * 0.12, x: diameter * 0.05, y: diameter * 0.1)
    }
}

/// Parallel lines running from the lower left to the upper right.
private struct DiagonalStripes: Shape {
    let step: CGFloat

    func path(in rect: CGRect) -> Path {
        var p = Path()
        var x = -rect.height
        while x < rect.width {
            p.move(to: CGPoint(x: x, y: rect.maxY))
            p.addLine(to: CGPoint(x: x + rect.height, y: rect.minY))
            x += step
        }
        return p
    }
}

private struct Hexagon: Shape {
    func path(in rect: CGRect) -> Path {
        var p = Path()
        let r = min(rect.width, rect.height) / 2
        for i in 0..<6 {
            let a = Double(i) * .pi / 3
            let pt = CGPoint(x: rect.midX + r * cos(a), y: rect.midY + r * sin(a))
            if i == 0 { p.move(to: pt) } else { p.addLine(to: pt) }
        }
        p.closeSubpath()
        return p
    }
}
