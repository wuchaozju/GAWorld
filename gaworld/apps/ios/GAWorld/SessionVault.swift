import Foundation
import Security

// Save the recipient, credential and one confirmed, unacknowledged report together.
// Until acknowledged or discarded, a retry carries the original id and recipient.
struct Session: Codable {
    let server: URL
    let token: String
    var pending: Report?
}

enum SessionVault {
    private static var query: [String: Any] {
        [kSecClass as String: kSecClassGenericPassword,
         kSecAttrService as String: "org.gaworld.twin",
         kSecAttrAccount as String: "active-session"]
    }

    static func read() throws -> Session? {
        var search = query
        search[kSecReturnData as String] = true
        var item: CFTypeRef?
        let status = SecItemCopyMatching(search as CFDictionary, &item)
        if status == errSecItemNotFound { return nil }
        guard status == errSecSuccess, let data = item as? Data else { throw TwinError.keychain }
        return try JSONDecoder().decode(Session.self, from: data)
    }

    static func save(_ session: Session?) throws {
        guard let session else {
            let status = SecItemDelete(query as CFDictionary)
            guard status == errSecSuccess || status == errSecItemNotFound else { throw TwinError.keychain }
            return
        }
        let values: [String: Any] = [
            kSecValueData as String: try JSONEncoder().encode(session),
            kSecAttrAccessible as String: kSecAttrAccessibleWhenUnlockedThisDeviceOnly
        ]
        var status = SecItemUpdate(query as CFDictionary, values as CFDictionary)
        if status == errSecItemNotFound {
            status = SecItemAdd(query.merging(values) { _, new in new } as CFDictionary, nil)
        }
        guard status == errSecSuccess else { throw TwinError.keychain }
    }
}
