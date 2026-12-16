import AppKit
import AVFoundation
import SwiftUI

struct Message: Identifiable {
    let id = UUID()
    let mine: Bool
    let text: String
}

final class Session: ObservableObject {
    @Published var messages: [Message] = []
    @Published var state = "Loading voice models"
    @Published var ready = false
    @Published var busy = false
    @Published var recording = false
    @Published var draft = ""
    @Published var error = ""
    @Published var folder: URL?
    @Published var hotkey = false
    @Published var level = 0.0
    @Published var settings = false
    var holding = false
    @Published var speak = UserDefaults.standard.object(forKey: "speak") as? Bool ?? true {
        didSet { UserDefaults.standard.set(speak, forKey: "speak") }
    }
    @Published var voice = UserDefaults.standard.string(forKey: "voice") ?? "caramel-2-male" {
        didSet { UserDefaults.standard.set(voice, forKey: "voice") }
    }
    @Published var area = UserDefaults.standard.string(forKey: "area") ?? "" {
        didSet { UserDefaults.standard.set(area, forKey: "area") }
    }

    private var process: Process?
    private var input: FileHandle?
    private let sender = DispatchQueue(label: "winston.requests")
    private var recorder: AVAudioRecorder?
    private var timer: Timer?
    private var sequence = 0
    private var pressed = false
    private var started = Date()

    func launch() {
        guard process == nil else { return }
        let root = Bundle.main.bundleURL.deletingLastPathComponent()
        let task = Process(), stdin = Pipe(), stdout = Pipe()
        task.executableURL = root.appendingPathComponent(".venv/bin/python")
        task.currentDirectoryURL = root
        task.arguments = ["-u", "worker/main.py"]
        var env = ProcessInfo.processInfo.environment
        env["PATH"] = NSHomeDirectory() + "/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
        task.environment = env
        task.standardInput = stdin
        task.standardOutput = stdout
        task.standardError = FileHandle.standardError
        task.terminationHandler = { [weak self] task in
            DispatchQueue.main.async {
                guard let self, self.process === task else { return }
                self.process = nil
                self.input = nil
                self.ready = false
                self.busy = false
                self.cancelCapture()
                self.state = "Disconnected"
                if self.error.isEmpty { self.error = "The speech worker stopped. Try reconnecting." }
            }
        }
        do {
            state = "Loading voice models"
            error = ""
            try task.run()
            process = task
            input = stdin.fileHandleForWriting
        } catch {
            self.error = "Could not launch speech worker. Run make setup in the project folder."
            state = "Disconnected"
            return
        }
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            let stream = stdout.fileHandleForReading
            var data = Data()
            while true {
                let chunk = stream.availableData
                if chunk.isEmpty { return }
                data.append(chunk)
                while let newline = data.firstIndex(of: 10) {
                    let row = data[..<newline]
                    data.removeSubrange(...newline)
                    if let msg = try? JSONSerialization.jsonObject(with: row) as? [String: Any] {
                        DispatchQueue.main.async {
                            if self?.process === task { self?.receive(msg) }
                        }
                    }
                }
            }
        }
    }

    private func receive(_ message: [String: Any]) {
        guard let event = message["event"] as? String, let id = message["id"] as? Int,
              id == 0 || id == sequence else { return }
        let text = message["text"] as? String ?? ""
        switch event {
        case "ready": ready = true; state = "Ready"
        case "status": state = text
        case "heard": messages.append(Message(mine: true, text: text))
        case "draft": draft = text
        case "answer": messages.append(Message(mine: false, text: text))
        case "fatal", "error": error = text
        case "done": busy = false; state = "Ready"
        default: break
        }
    }

    private func send(_ op: String, text: String = "", audio: Data? = nil) {
        guard let input else { return }
        var job: [String: Any] = ["id": sequence, "op": op, "text": text, "voice": voice,
                                   "speak": speak, "folder": folder?.path ?? "", "area": area]
        if let audio { job["audio"] = audio.base64EncodedString() }
        guard var line = try? JSONSerialization.data(withJSONObject: job) else { return }
        line.append(10)
        sender.async { [line] in try? input.write(contentsOf: line) }
    }

    func submit() {
        let text = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        guard ready, !text.isEmpty, !recording, !busy else { return }
        messages.append(Message(mine: true, text: text))
        draft = ""
        error = ""
        busy = true
        state = "Thinking"
        sequence += 1
        send("ask", text: text)
    }

    func toggleSpeech() {
        speak.toggle()
        if !speak { send("mute") }
    }

    func stop() {
        sequence += 1
        cancelCapture()
        if busy { send("cancel") }
        busy = false
        if ready { state = "Ready" }
    }

    func reset(_ url: URL?) {
        stop()
        folder = url
        messages = []
        draft = ""
        error = ""
        send("reset")
    }

    func selectProject() {
        let dialog = NSOpenPanel()
        dialog.canChooseFiles = false
        dialog.canChooseDirectories = true
        dialog.allowsMultipleSelection = false
        dialog.prompt = "Use project"
        dialog.message = "Codex can edit files and run commands in this folder. Voice requests go into a draft for review. Switching folders starts a new chat."
        if dialog.runModal() == .OK, let url = dialog.url { reset(url) }
    }

    func hold() {
        guard ready, !pressed else { return }
        if busy { stop() }
        pressed = true
        error = ""
        switch AVCaptureDevice.authorizationStatus(for: .audio) {
        case .authorized: beginCapture()
        case .notDetermined:
            state = "Allow microphone access"
            pressed = false
            AVCaptureDevice.requestAccess(for: .audio) { [weak self] ok in
                DispatchQueue.main.async {
                    guard let self else { return }
                    self.state = "Ready"
                    if !ok { self.micDenied() }
                }
            }
        default: micDenied()
        }
    }

    private func micDenied() {
        pressed = false
        state = "Ready"
        error = "Enable Winston in System Settings → Privacy & Security → Microphone, or type below."
    }

    private func beginCapture() {
        let file = FileManager.default.temporaryDirectory.appendingPathComponent("winston-\(UUID()).wav")
        let settings: [String: Any] = [
            AVFormatIDKey: kAudioFormatLinearPCM, AVSampleRateKey: 16000,
            AVNumberOfChannelsKey: 1, AVLinearPCMBitDepthKey: 16,
            AVLinearPCMIsFloatKey: false, AVLinearPCMIsBigEndianKey: false
        ]
        do {
            let mic = try AVAudioRecorder(url: file, settings: settings)
            recorder = mic
            mic.isMeteringEnabled = true
            guard mic.record() else { throw CocoaError(.fileWriteUnknown) }
            started = Date()
            recording = true
            state = "Listening"
            timer = Timer.scheduledTimer(withTimeInterval: 0.05, repeats: true) { [weak self] _ in
                guard let self, let recorder = self.recorder else { return }
                recorder.updateMeters()
                self.level = max(0, min(1, Double(recorder.averagePower(forChannel: 0) + 55) / 48))
                if Date().timeIntervalSince(self.started) >= 60 { self.release() }
            }
        } catch {
            cancelCapture()
            self.error = "Couldn’t start recording. Check the input device in Sound settings."
        }
    }

    private func cancelCapture() {
        pressed = false
        timer?.invalidate()
        timer = nil
        recorder?.stop()
        recorder?.deleteRecording()
        recorder = nil
        level = 0
        recording = false
    }

    func release() {
        pressed = false
        guard let mic = recorder else { return }
        mic.stop()
        let data = try? Data(contentsOf: mic.url)
        cancelCapture()
        guard let data, data.count > 8000 else {
            state = "Ready"
            error = "Hold while speaking, then release to send."
            return
        }
        busy = true
        state = "Transcribing"
        sequence += 1
        send("ask", audio: data)
    }

    func shutdown() {
        cancelCapture()
        try? input?.close()
    }
}
