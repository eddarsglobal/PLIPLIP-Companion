import SwiftUI
import AVFoundation
import CryptoKit

private let engineQueue = DispatchQueue(label: "com.pliplip.ios.python")
private func callEngine(_ name: String, _ payload: [String:Any]) async -> [String:Any] {
    await withCheckedContinuation { continuation in
        engineQueue.async {
            let data = (try? JSONSerialization.data(withJSONObject: payload)) ?? Data("{}".utf8)
            let response = PLInvoke(name, String(decoding: data, as: UTF8.self))
            let result = (try? JSONSerialization.jsonObject(with: Data(response.utf8))) as? [String:Any] ?? ["ok":false]
            continuation.resume(returning: result)
        }
    }
}
@MainActor final class CompanionModel: ObservableObject {
    @Published var link = ""
    @Published var authorized = false
    @Published var video = true
    @Published var audio = false
    @Published var height = 0
    @Published var busy = false
    @Published var ready = false
    @Published var status = "Initialisation du moteur local…"
    @Published var percent: Int?
    @Published var transferred: Int64 = 0
    @Published var files: [URL] = []
    private var folder: URL?
    private var polling: Task<Void,Never>?
    private var initialized = false
    private let documents = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
    private var receiptDirectory: String { documents.appendingPathComponent("completion-receipts",isDirectory:true).path }

    func open(_ url: URL) {
        guard !busy,let c = URLComponents(url: url, resolvingAgainstBaseURL: false),
              c.scheme == "pliplip-companion", c.host == "download",
              let items = c.queryItems, items.count == 1, items.first?.name == "url",
              let value = items.first?.value, validLink(value) else { return }
        link = value; authorized = false; files = []; status = ready ? "Confirmez votre autorisation puis lancez le téléchargement." : status
    }
    private func validLink(_ value: String) -> Bool {
        guard let c = URLComponents(string: value.trimmingCharacters(in: .whitespacesAndNewlines)),
              c.scheme?.lowercased() == "https", c.user == nil, c.password == nil, c.port == nil || c.port == 443,
              let host = c.host?.lowercased() else { return false }
        let id: String?
        switch host {
        case "youtu.be","www.youtu.be": id = String(c.path.dropFirst())
        case "youtube.com","www.youtube.com","m.youtube.com","music.youtube.com":
            if c.path == "/watch" { id = c.queryItems?.first(where: {$0.name == "v"})?.value }
            else if c.path.hasPrefix("/shorts/") || c.path.hasPrefix("/embed/") { id = c.path.split(separator:"/").last.map(String.init) }
            else { id = nil }
        default: return false
        }
        guard let id else { return false }
        return id.range(of:"^[A-Za-z0-9_-]{11}$",options:.regularExpression) != nil
    }
    func initialize() async {
        guard !initialized else { return };initialized = true
        let r = await callEngine("selftest",[:])
        ready = r["ok"] as? Bool == true
        status = ready ? "Moteur local prêt · yt-dlp \(r["yt_dlp"] as? String ?? "")" : "Moteur local indisponible : \(r["message"] as? String ?? "initialisation échouée")"
        writeEvidence("engine.json",r)
        Task { _ = await callEngine("flush_receipts",["directory":receiptDirectory]) }
        #if DEBUG
        let args = ProcessInfo.processInfo.arguments
        if let n=args.firstIndex(of:"--qualification-video"),args.count>n+1,validLink(args[n+1]) { link=args[n+1];authorized=false }
        if let n=args.firstIndex(of:"--qualification-fixture"),args.count>n+1,ready { await qualifyFixture(expected:args[n+1]) }
        #endif
    }
    var canStart: Bool { ready && !busy && authorized && (video || audio) && validLink(link) }
    func start() async {
        guard canStart else { return }
        busy=true;files=[];percent=nil;transferred=0;status="Téléchargement sur cet iPhone…"
        let includeVideo=video, includeAudio=audio
        let root=documents.appendingPathComponent("PLIPLIP",isDirectory:true).appendingPathComponent(UUID().uuidString,isDirectory:true)
        folder=root
        do {
            try FileManager.default.createDirectory(at:root,withIntermediateDirectories:true)
            polling=Task { [weak self] in
                while !Task.isCancelled {
                    try? await Task.sleep(nanoseconds:250_000_000)
                    guard let self, !Task.isCancelled else{return}
                    if let data=try? Data(contentsOf:root.appendingPathComponent("progress.json")),
                       let p=(try? JSONSerialization.jsonObject(with:data)) as? [String:Any] {
                        self.percent=p["percent"] as? Int;self.transferred=(p["bytes"] as? NSNumber)?.int64Value ?? 0
                    }
                }
            }
            let ticket=await callEngine("begin_receipt",[:])
            let r=await callEngine("download",["url":link,"folder":root.path,"height":height])
            polling?.cancel();polling=nil
            guard r["ok"] as? Bool == true else {
                let code=r["code"] as? String ?? "unavailable"
                status=code == "source_refused" ? "La source refuse l’accès. Aucun fichier incomplet conservé." : code == "cancelled" ? "Annulé." : "Aucun MP4 progressif compatible disponible."
                writeEvidence("last-download.json",["ok":false,"code":code,"exception_type":r["exception_type"] ?? "unknown"])
                try? FileManager.default.removeItem(at:root);busy=false;percent=nil;return
            }
            status="Vérification des pistes…";percent=nil
            let source=root.appendingPathComponent("video.mp4")
            let asset=AVURLAsset(url:source)
            let v=try await asset.loadTracks(withMediaType:.video)
            let a=try await asset.loadTracks(withMediaType:.audio)
            let duration=try await asset.load(.duration)
            guard !v.isEmpty,!a.isEmpty,duration.seconds.isFinite,duration.seconds>0 else {throw CocoaError(.fileReadCorruptFile)}
            var outputs:[URL]=[]
            if includeVideo {outputs.append(source)}
            if includeAudio {
                status="Extraction audio M4A…"
                let target=root.appendingPathComponent("audio.m4a")
                guard let session=AVAssetExportSession(asset:asset,presetName:AVAssetExportPresetAppleM4A) else {throw CocoaError(.featureUnsupported)}
                session.outputURL=target;session.outputFileType = .m4a
                await withCheckedContinuation { (c:CheckedContinuation<Void,Never>) in session.exportAsynchronously {c.resume()} }
                guard session.status == .completed else {throw session.error ?? CocoaError(.fileWriteUnknown)}
                let audioTracks=try await AVURLAsset(url:target).loadTracks(withMediaType:.audio)
                guard !audioTracks.isEmpty else {throw CocoaError(.fileReadCorruptFile)}
                outputs.append(target)
                if !includeVideo {try FileManager.default.removeItem(at:source)}
            }
            for n in ["progress.json","cancel"] {try? FileManager.default.removeItem(at:root.appendingPathComponent(n))}
            guard !outputs.isEmpty, outputs.allSatisfy({ file in ((try? file.resourceValues(forKeys:[.fileSizeKey]))?.fileSize ?? 0) > 0 }) else {throw CocoaError(.fileReadCorruptFile)}
            if let receipt=ticket["receipt"] as? [String:Any] {
                _ = await callEngine("record_receipt",["directory":receiptDirectory,"receipt":receipt])
            }
            files=outputs;percent=100;status="Téléchargement terminé sur cet iPhone."
            Task { _ = await callEngine("flush_receipts",["directory":receiptDirectory]) }
            writeEvidence("last-download.json",["ok":true,"video_tracks":v.count,"audio_tracks":a.count,"duration":duration.seconds,"height":r["height"] ?? 0,"bytes":r["bytes"] ?? 0,"files":outputs.map{$0.lastPathComponent}])
        } catch {
            polling?.cancel();polling=nil
            try? FileManager.default.removeItem(at:root)
            status="Fichier incomplet ou incompatible. Aucun résultat conservé.";percent=nil
            writeEvidence("last-download.json",["ok":false,"code":"validation_failed"])
        }
        busy=false;authorized=false;folder=nil
    }
    func cancel() {
        guard busy,let folder else{return}
        try? Data().write(to:folder.appendingPathComponent("cancel"));status="Annulation demandée…"
    }
    private func writeEvidence(_ name:String,_ info:[String:Any]) {
        if let data=try? JSONSerialization.data(withJSONObject:info,options:[.prettyPrinted,.sortedKeys]) {
            try? data.write(to:documents.appendingPathComponent(name),options:.atomic)
            print("PLIPLIP_IOS_EVIDENCE \(name) \(String(decoding:data,as:UTF8.self))")
        }
    }
    #if DEBUG
    private func qualifyFixture(expected:String) async {
        guard expected.range(of:"^[a-f0-9]{64}$",options:.regularExpression) != nil else{return}
        busy=true;status="Qualification locale…"
        let tmp=documents.appendingPathComponent("qualification-fixture.mp4")
        do {
            let url=URL(string:"https://pliplip.com/companion-releases/ios-qualification-20261222.mp4")!
            let (body,response)=try await URLSession.shared.data(from:url)
            guard let http=response as? HTTPURLResponse,http.statusCode==200,http.url==url,body.count<1024*1024,
                  SHA256.hash(data:body).map({String(format:"%02x",$0)}).joined()==expected else {throw CocoaError(.fileReadCorruptFile)}
            try body.write(to:tmp,options:.atomic)
            let asset=AVURLAsset(url:tmp)
            let v=try await asset.loadTracks(withMediaType:.video),a=try await asset.loadTracks(withMediaType:.audio)
            guard !v.isEmpty,!a.isEmpty else {throw CocoaError(.fileReadCorruptFile)}
            let audioURL=documents.appendingPathComponent("qualification-fixture.m4a")
            try? FileManager.default.removeItem(at:audioURL)
            guard let exporter=AVAssetExportSession(asset:asset,presetName:AVAssetExportPresetAppleM4A) else {throw CocoaError(.featureUnsupported)}
            exporter.outputURL=audioURL;exporter.outputFileType = .m4a
            await withCheckedContinuation { (c:CheckedContinuation<Void,Never>) in exporter.exportAsynchronously {c.resume()} }
            guard exporter.status == .completed, !(try await AVURLAsset(url:audioURL).loadTracks(withMediaType:.audio)).isEmpty else {throw CocoaError(.fileReadCorruptFile)}
            try? FileManager.default.removeItem(at:audioURL)
            writeEvidence("fixture.json",["ok":true,"http":200,"sha256":expected,"size":body.count,"video_tracks":v.count,"audio_tracks":a.count,"audio_export":"m4a"])
            status="Qualification MP4 réussie."
        } catch {writeEvidence("fixture.json",["ok":false,"error":"fixture_validation_failed"]);status="Qualification MP4 échouée."}
        try? FileManager.default.removeItem(at:tmp);busy=false
    }
    #endif
}

struct CompanionView: View {
    @StateObject private var model=CompanionModel()
    var body: some View {
        ScrollView {
            VStack(alignment:.leading,spacing:22) {
                HStack {Spacer();VStack(spacing:8) {Image(systemName:"arrow.down.circle").font(.system(size:45,weight:.light)).foregroundStyle(.cyan);Text("PLIPLIP").font(.system(size:39,weight:.ultraLight)).tracking(6);Text("COMPAGNON iOS · BÊTA").font(.caption2).tracking(3).foregroundStyle(.secondary)};Spacer()}
                TextField("Lien YouTube",text:$model.link)
                    .textInputAutocapitalization(.never).autocorrectionDisabled().keyboardType(.URL)
                    .padding(16).background(.thinMaterial,in:RoundedRectangle(cornerRadius:20))
                    .accessibilityIdentifier("sourceURL").disabled(model.busy)
                    .onChange(of:model.link) { _ in if !model.busy {model.authorized=false} }
                VStack(alignment:.leading,spacing:12) {
                    Toggle("Vidéo MP4 progressive",isOn:$model.video).tint(.cyan)
                    Picker("Résolution maximale",selection:$model.height) {
                        Text("Originale disponible").tag(0)
                        ForEach([2160,1440,1080,720,480,360,240,144],id:\.self) {Text("\($0)p").tag($0)}
                    }
                    Toggle("Audio M4A",isOn:$model.audio).tint(.cyan)
                    Divider()
                    Toggle("Je possède cette vidéo ou je suis autorisé à la télécharger.",isOn:$model.authorized).tint(.cyan).accessibilityIdentifier("rightsConsent")
                }.padding(16).background(.thinMaterial,in:RoundedRectangle(cornerRadius:20)).disabled(model.busy)
                Button {Task{await model.start()}} label: {
                    HStack {Spacer();Text(model.percent.map{"\($0) %"} ?? (model.busy ? "…" : "Télécharger")).fontWeight(.semibold);Spacer()}
                        .padding(16).background(model.canStart ? Color.cyan : Color.secondary.opacity(0.18),in:Capsule()).foregroundStyle(model.canStart ? Color.black : Color.secondary)
                }.disabled(!model.canStart).accessibilityIdentifier("startDownload")
                if model.busy {Button("Annuler",role:.cancel){model.cancel()}.frame(maxWidth:.infinity)}
                Text(model.status).font(.footnote).foregroundStyle(.secondary).frame(maxWidth:.infinity,alignment:.center).accessibilityIdentifier("engineStatus")
                if model.transferred>0&&model.busy {Text(ByteCountFormatter.string(fromByteCount:model.transferred,countStyle:.file)).font(.caption2).foregroundStyle(.secondary).frame(maxWidth:.infinity)}
                ForEach(model.files,id:\.self) { file in ShareLink(item:file) {Label(file.pathExtension.uppercased()+" · Enregistrer ou partager",systemImage:"square.and.arrow.up").frame(maxWidth:.infinity).padding(12)}.background(.thinMaterial,in:RoundedRectangle(cornerRadius:14)) }
                Text("Téléchargement local autorisé uniquement. Les restrictions de la source restent applicables. Aucune collecte de cookies ou d’identifiants. Seul un reçu anonyme de réussite est transmis à PLIPLIP.").font(.caption2).foregroundStyle(.secondary)
            }.padding(22)
        }.task{await model.initialize()}.onOpenURL{model.open($0)}
    }
}
@main struct PLIPLIPApp: App {
    var body:some Scene {WindowGroup{CompanionView()}}
}
