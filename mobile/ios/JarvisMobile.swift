import SwiftUI
import SafariServices

struct Destination: Identifiable {
    let url: URL
    var id: String { url.absoluteString }

    static func parse(_ text: String) -> Destination? {
        let host = text.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        let pattern = #"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$"#
        guard host.count <= 253, !host.contains("xn--"),
              host.range(of: pattern, options: .regularExpression) != nil,
              host.range(of: #"\.(localhost|local|lan|internal|home|onion)$"#,
                         options: .regularExpression) == nil,
              let url = URL(string: "https://\(host)/m"), url.host == host else { return nil }
        return Destination(url: url)
    }
}

struct Browser: UIViewControllerRepresentable {
    let url: URL
    func makeUIViewController(context: Context) -> SFSafariViewController {
        let controller = SFSafariViewController(url: url)
        controller.preferredControlTintColor = .systemTeal
        return controller
    }
    func updateUIViewController(_ controller: SFSafariViewController, context: Context) {}
}

@main
struct JarvisMobile: App {
    var body: some Scene { WindowGroup { Home() } }
}

struct Home: View {
    @AppStorage("host") private var host = ""
    @State private var input = ""
    @State private var pending: Destination?
    @State private var page: Destination?
    @State private var invalid = false
    var body: some View {
        NavigationStack {
            Form {
                Section {
                    Label("J.A.R.V.I.S", systemImage: "calendar.badge.clock")
                        .font(.headline).foregroundStyle(.cyan)
                    Text("Hatırlatıcılarını ve günlük özetini bilgisayarından oku.")
                    TextField("asistan.example.com", text: $input)
                        .textInputAutocapitalization(.never).autocorrectionDisabled()
                        .keyboardType(.URL)
                    if invalid { Text("Yalnızca kendi alan adını gir.").foregroundStyle(.orange) }
                    Button("Sunucuya bağlan") {
                        pending = Destination.parse(input)
                        invalid = pending == nil
                    }.buttonStyle(.borderedProminent)
                } header: { Text("Kişisel sunucun") }
                Section("İlk bağlantı") {
                    Text("Bilgisayarda JARVIS açık kalmalı. Kendi adresinde Access oturumunu açıp Kurulum bölümündeki altı haneli sahip kodunu gir.")
                    Text("Oturum Safari görünümünde yönetilir. Eşleşmeyi bilgisayarda Kurulum bölümünden kaldırabilirsin.")
                    Button("Kayıtlı adresi unut", role: .destructive) { host = ""; input = "" }
                }
            }.navigationTitle("Günüme bağlan")
        }.preferredColorScheme(.dark).onAppear { input = host }
        .alert(item: $pending) { dest in
            Alert(title: Text("Adresi doğrula"), message: Text(dest.url.absoluteString + "\nYalnızca kendi sunucuna bağlan."),
                  primaryButton: .default(Text("Aç")) {
                      host = dest.url.host ?? ""
                      page = dest
                  }, secondaryButton: .cancel(Text("Vazgeç")))
        }.sheet(item: $page) { dest in Browser(url: dest.url).ignoresSafeArea() }
    }
}