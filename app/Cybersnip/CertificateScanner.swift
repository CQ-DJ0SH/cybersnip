import AVFoundation
import SwiftUI

/// A certificate file carried by a QR code: a fixed prefix, then the PKCS#12 file in Base45 (RFC 9285).
/// The dashboard shows this code when it issues a certificate. The file stays protected by its password.
enum CertificateCode {
    static let prefix = "CYBERSNIP-P12:"
    private static let alphabet = Array("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ $%*+-./:")

    /// The certificate file in a scanned text, or nil if the text is no cybersnip certificate code.
    static func file(from text: String) -> Data? {
        guard text.hasPrefix(prefix) else { return nil }
        var digits: [Int] = []
        for character in text.dropFirst(prefix.count) {
            guard let digit = alphabet.firstIndex(of: character) else { return nil }
            digits.append(digit)
        }
        guard digits.count % 3 != 1, !digits.isEmpty else { return nil }
        var bytes = Data(capacity: digits.count / 3 * 2 + 1)
        var index = 0
        while index + 2 < digits.count {
            let value = digits[index] + digits[index + 1] * 45 + digits[index + 2] * 2025
            guard value <= 0xFFFF else { return nil }
            bytes.append(UInt8(value >> 8))
            bytes.append(UInt8(value & 0xFF))
            index += 3
        }
        if index < digits.count {
            let value = digits[index] + digits[index + 1] * 45
            guard value <= 0xFF else { return nil }
            bytes.append(UInt8(value))
        }
        return bytes
    }
}

/// Sheet with the camera picture; closes itself with the certificate file of the first fitting code.
struct CertificateScanner: View {
    let found: (Data) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var access = AVCaptureDevice.authorizationStatus(for: .video)
    @State private var foreign = false   // a QR code was read, but it is not a certificate code

    var body: some View {
        NavigationStack {
            ZStack {
                Theme.ink.ignoresSafeArea()
                switch access {
                case .authorized:
                    CameraView { text in
                        if let file = CertificateCode.file(from: text) {
                            found(file)
                            dismiss()
                        } else {
                            foreign = true
                        }
                    }
                    .ignoresSafeArea(edges: .bottom)
                    VStack {
                        Spacer()
                        Text(foreign ? "This is not a cybersnip certificate code."
                                     : "Point the camera at the code the dashboard shows after issuing a certificate.")
                            .font(.footnote)
                            .multilineTextAlignment(.center)
                            .foregroundStyle(foreign ? Theme.cut : Theme.text)
                            .padding(12)
                            .background(Theme.ink.opacity(0.8), in: RoundedRectangle(cornerRadius: 10))
                            .padding()
                    }
                case .notDetermined:
                    ProgressView()
                default:
                    VStack(spacing: 14) {
                        Text("The camera is not allowed for cybersnip.")
                            .foregroundStyle(Theme.text)
                        Text("Allow it in the Settings app, or import the certificate as a file.")
                            .font(.footnote)
                            .multilineTextAlignment(.center)
                            .foregroundStyle(Theme.mute)
                        if let url = URL(string: UIApplication.openSettingsURLString) {
                            Button("Open Settings") { UIApplication.shared.open(url) }
                        }
                    }
                    .padding()
                }
            }
            .navigationTitle("Scan certificate")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
            }
            .task {
                if access == .notDetermined {
                    access = await AVCaptureDevice.requestAccess(for: .video) ? .authorized : .denied
                }
            }
        }
    }
}

/// Live camera picture that reports the text of every QR code it reads.
private struct CameraView: UIViewRepresentable {
    let read: (String) -> Void

    func makeCoordinator() -> Coordinator { Coordinator(read: read) }

    func makeUIView(context: Context) -> PreviewView {
        let view = PreviewView()
        view.previewLayer.videoGravity = .resizeAspectFill
        view.previewLayer.session = context.coordinator.session
        context.coordinator.start()
        return view
    }

    func updateUIView(_ view: PreviewView, context: Context) {}

    static func dismantleUIView(_ view: PreviewView, coordinator: Coordinator) { coordinator.stop() }

    final class PreviewView: UIView {
        override class var layerClass: AnyClass { AVCaptureVideoPreviewLayer.self }
        var previewLayer: AVCaptureVideoPreviewLayer { layer as! AVCaptureVideoPreviewLayer }
    }

    final class Coordinator: NSObject, AVCaptureMetadataOutputObjectsDelegate {
        let session = AVCaptureSession()
        private let read: (String) -> Void
        private let queue = DispatchQueue(label: "de.cybersnip.app.scanner")
        private var last = ""

        init(read: @escaping (String) -> Void) { self.read = read }

        func start() {
            queue.async { [self] in
                guard session.inputs.isEmpty,
                      let camera = AVCaptureDevice.default(.builtInWideAngleCamera, for: .video, position: .back),
                      let input = try? AVCaptureDeviceInput(device: camera), session.canAddInput(input) else { return }
                session.beginConfiguration()
                // the code holds a whole file and is dense: use the full picture
                if session.canSetSessionPreset(.hd1920x1080) { session.sessionPreset = .hd1920x1080 }
                session.addInput(input)
                let output = AVCaptureMetadataOutput()
                if session.canAddOutput(output) {
                    session.addOutput(output)
                    output.setMetadataObjectsDelegate(self, queue: .main)
                    if output.availableMetadataObjectTypes.contains(.qr) { output.metadataObjectTypes = [.qr] }
                }
                session.commitConfiguration()
                if (try? camera.lockForConfiguration()) != nil {
                    if camera.isFocusModeSupported(.continuousAutoFocus) { camera.focusMode = .continuousAutoFocus }
                    if camera.isAutoFocusRangeRestrictionSupported { camera.autoFocusRangeRestriction = .near }
                    camera.unlockForConfiguration()
                }
                session.startRunning()
            }
        }

        func stop() {
            queue.async { [self] in if session.isRunning { session.stopRunning() } }
        }

        func metadataOutput(_ output: AVCaptureMetadataOutput, didOutput objects: [AVMetadataObject], from connection: AVCaptureConnection) {
            guard let text = (objects.first as? AVMetadataMachineReadableCodeObject)?.stringValue, text != last else { return }
            last = text
            read(text)
        }
    }
}
