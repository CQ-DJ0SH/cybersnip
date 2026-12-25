import Foundation
import Security

/// The client certificate of this phone: the only thing the app needs to reach its server.
/// The certificate names the server (URI in the subject alternative name); the server knows
/// from the certificate which tenant the phone belongs to. No user name, no password.
struct Credential {
    let identity: SecIdentity
    let server: URL
    let name: String

    enum ImportError: LocalizedError {
        case wrongPassword, unreadable, noIdentity, noServer

        var errorDescription: String? {
            switch self {
            case .wrongPassword: "The password does not fit this certificate file."
            case .unreadable: "This is not a certificate file the app can read (.p12)."
            case .noIdentity: "The file holds no certificate with its private key."
            case .noServer: "The certificate names no server. Issue a new one in the dashboard."
            }
        }
    }

    /// Opens a PKCS#12 file with its password.
    init(p12: Data, password: String) throws {
        var items: CFArray?
        let status = SecPKCS12Import(p12 as CFData, [kSecImportExportPassphrase as String: password] as CFDictionary, &items)
        if status == errSecAuthFailed { throw ImportError.wrongPassword }
        guard status == errSecSuccess, let first = (items as? [[String: Any]])?.first else { throw ImportError.unreadable }
        guard let value = first[kSecImportItemIdentity as String] else { throw ImportError.noIdentity }
        let identity = value as! SecIdentity
        var certificate: SecCertificate?
        guard SecIdentityCopyCertificate(identity, &certificate) == errSecSuccess, let certificate else { throw ImportError.noIdentity }
        guard let server = Credential.serverURL(in: SecCertificateCopyData(certificate) as Data) else { throw ImportError.noServer }
        self.identity = identity
        self.server = server
        self.name = (SecCertificateCopySubjectSummary(certificate) as String?) ?? "certificate"
    }

    /// Finds the URI entry of the subject alternative name in a DER certificate:
    /// context tag 6 (0x86), a length below 128 and the address in plain ASCII.
    static func serverURL(in der: Data) -> URL? {
        let bytes = [UInt8](der), prefix = Array("https://".utf8)
        guard bytes.count > prefix.count + 2 else { return nil }
        for i in 0..<(bytes.count - prefix.count - 2) where bytes[i] == 0x86 {
            let length = Int(bytes[i + 1]), start = i + 2
            guard length < 128, length > prefix.count, start + length <= bytes.count,
                  Array(bytes[start..<start + prefix.count]) == prefix,
                  let text = String(bytes: bytes[start..<start + length], encoding: .ascii),
                  let url = URL(string: text), url.host != nil else { continue }
            return url
        }
        return nil
    }
}

/// Keeps the certificate file and its password in the keychain of this device.
enum CredentialStore {
    private static let service = "de.cybersnip.app.certificate"

    private static func query(_ account: String) -> [String: Any] {
        [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: service, kSecAttrAccount as String: account]
    }

    private static func write(_ account: String, _ data: Data) {
        SecItemDelete(query(account) as CFDictionary)
        var item = query(account)
        item[kSecValueData as String] = data
        item[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
        SecItemAdd(item as CFDictionary, nil)
    }

    private static func read(_ account: String) -> Data? {
        var item = query(account)
        item[kSecReturnData as String] = true
        var out: CFTypeRef?
        return SecItemCopyMatching(item as CFDictionary, &out) == errSecSuccess ? out as? Data : nil
    }

    static func save(p12: Data, password: String) {
        write("p12", p12)
        write("password", Data(password.utf8))
    }

    static func load() -> Credential? {
        guard let p12 = read("p12"), let password = read("password").flatMap({ String(data: $0, encoding: .utf8) }) else { return nil }
        return try? Credential(p12: p12, password: password)
    }

    static func remove() {
        SecItemDelete(query("p12") as CFDictionary)
        SecItemDelete(query("password") as CFDictionary)
    }
}

/// What the server sends: three levels with eight positions each. See server/README.md.
struct ServerConfig: Decodable {
    struct Group: Decodable {
        let position: Int
        let name: String?
        let used: Bool
        let devices: Int
        let disconnected: Int
    }
    struct Snip: Decodable {
        let dev_eui: String
        let name: String
        let position: Int?
        let state: String
        let offline: Bool
        let battery_v: Double?
        let version: Int?
        let update: Update?
        struct Update: Decodable {
            let available: Int?
            let state: String?
            let progress: Int?
            let target: Int?
            let error: String?
        }
        let last_seen: Double?
    }
    struct Level: Decodable {
        let no: Int
        let name: String
        let groups: [Group]
        let snips: [Snip]
    }
    let tenant: String
    let role: String
    let levels: [Level]
}

/// HTTPS to the cybersnip server, authenticated with the client certificate.
/// One line of the server's log: a command or a change of the setup.
struct LogEntry: Decodable, Identifiable {
    let id: Int
    let ts: Double
    let who: String
    let action: String
    let detail: String
}

final class ServerLink: NSObject, URLSessionDelegate {
    let credential: Credential
    private lazy var session: URLSession = {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.timeoutIntervalForRequest = 15
        configuration.waitsForConnectivity = false
        return URLSession(configuration: configuration, delegate: self, delegateQueue: nil)
    }()

    struct Failure: LocalizedError {
        let text: String
        var errorDescription: String? { text }
    }

    init(credential: Credential) { self.credential = credential }

    func urlSession(_ session: URLSession, didReceive challenge: URLAuthenticationChallenge,
                    completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        if challenge.protectionSpace.authenticationMethod == NSURLAuthenticationMethodClientCertificate {
            completionHandler(.useCredential, URLCredential(identity: credential.identity, certificates: nil, persistence: .forSession))
        } else {
            completionHandler(.performDefaultHandling, nil)   // the server's own certificate is checked as usual
        }
    }

    private func call(_ method: String, _ path: String, query: [URLQueryItem] = [], body: [String: Any]? = nil) async throws -> Data {
        var url = credential.server.appendingPathComponent("api/v1/" + path)
        if !query.isEmpty { url.append(queryItems: query) }
        var request = URLRequest(url: url)
        request.httpMethod = method
        if let body {
            request.httpBody = try JSONSerialization.data(withJSONObject: body)
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        let (data, response) = try await session.data(for: request)
        guard let http = response as? HTTPURLResponse else { throw Failure(text: "No answer from the server.") }
        guard http.statusCode == 200 else {
            let detail = (try? JSONSerialization.jsonObject(with: data) as? [String: Any])?["detail"] as? String
            switch http.statusCode {
            case 400, 401, 403: throw Failure(text: detail ?? "The server does not accept this certificate.")
            default: throw Failure(text: detail ?? "The server answered with error \(http.statusCode).")
            }
        }
        return data
    }

    func config() async throws -> ServerConfig {
        try JSONDecoder().decode(ServerConfig.self, from: try await call("GET", "config"))
    }

    /// The newest entries of the log; with `before` the ones older than that entry. A full page means there may be more.
    func log(before: Int? = nil) async throws -> [LogEntry] {
        let query = before.map { [URLQueryItem(name: "before", value: String($0))] } ?? []
        return try JSONDecoder().decode([LogEntry].self, from: try await call("GET", "log", query: query))
    }

    /// `position` nil: all cybersnips of the level.
    func send(disconnect: Bool, level: Int, position: Int?) async throws {
        var body: [String: Any] = ["target": position == nil ? "level" : "group", "level": level,
                                   "action": disconnect ? "disconnect" : "connect"]
        if let position { body["position"] = position }
        _ = try await call("POST", "command", body: body)
    }

    /// Starts the firmware update of one cybersnip over LoRaWAN, or aborts it. Admin certificates only.
    func update(devEui: String, start: Bool) async throws {
        _ = try await call(start ? "POST" : "DELETE", "snips/\(devEui)/update")
    }

    /// One cybersnip, named by its DevEUI.
    func send(disconnect: Bool, devEui: String) async throws {
        _ = try await call("POST", "command", body: ["target": "device", "dev_eui": devEui,
                                                     "action": disconnect ? "disconnect" : "connect"])
    }

    func close() { session.invalidateAndCancel() }
}
