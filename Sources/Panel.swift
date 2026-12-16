import SwiftUI

private let orange = Color(red: 0.94, green: 0.32, blue: 0.12)

private struct Signal: View {
    let running: Bool
    let volume: Double
    var body: some View {
        TimelineView(.animation(minimumInterval: 1.0 / 30.0, paused: !running)) { tick in
            Canvas { context, size in
                let t = running ? tick.date.timeIntervalSinceReferenceDate * 5 : 0
                for i in 0..<55 {
                    let x = Double(i) / 54
                    let envelope = pow(sin(.pi * x), 1.6)
                    let pulse = 0.55 + 0.27 * sin(x * 23 + t) + 0.18 * sin(x * 61 - t)
                    let h = 3 + envelope * pulse * (running ? 50 + 40 * volume : 62)
                    let rect = CGRect(x: x * (size.width-3), y: (size.height-h)/2, width: 3, height: h)
                    let color = Color(hue: 0.02 + x * 0.075, saturation: 0.83, brightness: 0.98)
                    context.fill(Path(roundedRect: rect, cornerRadius: 2), with: .color(color.opacity(0.35 + 0.65 * envelope)))
                }
            }
        }.frame(height: 82).accessibilityHidden(true)
    }
}

struct Panel: View {
    @ObservedObject var session: Session
    var hide: () -> Void

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 14) {
                Image(systemName: "bird.fill").foregroundStyle(orange).font(.title2)
                Text("Winston").font(.system(size: 19, weight: .semibold, design: .rounded))
                Spacer()
                Button { session.reset(session.folder) } label: { Image(systemName: "square.and.pencil") }
                    .help("Start a new conversation")
                Button { session.toggleSpeech() } label: { Image(systemName: session.speak ? "speaker.wave.2" : "speaker.slash") }
                    .help(session.speak ? "Mute speech" : "Enable speech")
                Button { session.settings.toggle() } label: { Image(systemName: "slider.horizontal.3") }
                    .help("Settings").popover(isPresented: $session.settings) { preferences }
                Button(action: hide) { Image(systemName: "xmark") }.help("Hide Winston")
            }.buttonStyle(.plain).padding(20)

            HStack {
                if let url = session.folder {
                    Label(url.lastPathComponent, systemImage: "folder.fill").lineLimit(1).help(url.path)
                    Text("Can edit").foregroundStyle(orange)
                    Spacer()
                    Button("Leave project") { session.reset(nil) }
                } else {
                    Label("Ask anything", systemImage: "globe")
                    Spacer()
                    Button { session.selectProject() } label: { Label("Choose project", systemImage: "folder") }
                }
            }.font(.system(size: 12, weight: .medium)).buttonStyle(.plain)
                .disabled(session.busy || session.recording)
                .padding(.horizontal, 14).padding(.vertical, 10)
                .background(.primary.opacity(0.05), in: RoundedRectangle(cornerRadius: 12))
                .padding(.horizontal, 16)

            if session.messages.isEmpty {
                VStack(spacing: 12) {
                    Signal(running: session.recording || session.busy, volume: session.level)
                    Text(session.recording ? "Listening…" : session.folder == nil ? "What’s on your mind?" : "What should we work on?")
                        .font(.system(size: 23, weight: .medium, design: .rounded))
                    Text(session.folder == nil ? "Try “Find a sushi place near me that’s open now.”" : "Review your transcript below, then press Return to send it to Codex.")
                        .foregroundStyle(.secondary).multilineTextAlignment(.center)
                        .lineSpacing(3).padding(.horizontal, 18).fixedSize(horizontal: false, vertical: true)
                }.padding(.horizontal, 24).frame(maxHeight: .infinity)
            } else {
                ScrollViewReader { proxy in
                    ScrollView {
                        LazyVStack(alignment: .leading, spacing: 16) {
                            ForEach(session.messages) { msg in
                                if msg.mine {
                                    Text(msg.text).padding(12).background(orange.opacity(0.13), in: RoundedRectangle(cornerRadius: 15))
                                        .frame(maxWidth: .infinity, alignment: .trailing).padding(.leading, 28).id(msg.id)
                                } else {
                                    VStack(alignment: .leading, spacing: 6) {
                                        Label("Winston", systemImage: "bird.fill").font(.caption.bold()).foregroundStyle(orange)
                                        Text(.init(msg.text)).lineSpacing(3).fixedSize(horizontal: false, vertical: true)
                                    }.id(msg.id)
                                }
                            }
                        }.textSelection(.enabled).font(.system(size: 14)).padding(20)
                    }.onChange(of: session.messages.count) {
                        if let last = session.messages.last { proxy.scrollTo(last.id, anchor: last.mine ? .bottom : .top) }
                    }
                }
            }

            if !session.error.isEmpty {
                Text(session.error).font(.callout).foregroundStyle(.red).textSelection(.enabled)
                    .lineLimit(4).padding(.horizontal, 18).padding(.bottom, 8)
            }
            HStack {
                Circle().fill(session.ready ? (session.busy || session.recording ? orange : Color.green) : Color.secondary)
                    .frame(width: 7, height: 7)
                Text(session.state)
                Spacer()
                if session.busy || session.recording {
                    Button("Stop") { session.stop() }.keyboardShortcut(.cancelAction)
                } else if session.state == "Disconnected" {
                    Button("Reconnect") { session.launch() }
                } else if session.hotkey {
                    Text("Hold  ⌃ ⌥ Space").foregroundStyle(.secondary)
                } else {
                    Text("Shortcut unavailable").foregroundStyle(.secondary)
                }
            }.font(.system(size: 12, weight: .medium)).frame(height: 26).padding(.horizontal, 19)
            HStack(spacing: 10) {
                Image(systemName: session.recording ? "waveform" : "mic.fill")
                    .font(.system(size: 17, weight: .medium)).foregroundStyle(.white)
                    .frame(width: 42, height: 42).background(orange, in: Circle()).contentShape(Circle())
                    .scaleEffect(session.recording ? 1 + session.level * 0.1 : 1)
                    .gesture(DragGesture(minimumDistance: 0).onChanged { _ in
                        if !session.holding { session.holding = true; session.hold() }
                    }.onEnded { _ in session.holding = false; session.release() })
                    .help("Hold to talk").accessibilityLabel("Hold to talk")
                TextField(session.folder == nil ? "Hold mic or type a question" : "Review or type a coding request", text: $session.draft, axis: .vertical)
                    .lineLimit(1...4).textFieldStyle(.plain).disabled(session.recording)
                    .onKeyPress(.return) { session.submit(); return .handled }
                Button { session.submit() } label: {
                    Image(systemName: "arrow.up.circle.fill").font(.system(size: 26))
                }.buttonStyle(.plain).disabled(session.draft.isEmpty || session.busy || session.recording || !session.ready)
                .help("Send")
            }.padding(9).background(.background, in: RoundedRectangle(cornerRadius: 28))
                .overlay(RoundedRectangle(cornerRadius: 28).stroke(.primary.opacity(0.09)))
                .padding(.horizontal, 14).padding(.top, 5).padding(.bottom, 16)
        }.frame(width: 406, height: 510).background(.regularMaterial)
    }

    var preferences: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("Preferences").font(.headline)
            Picker("Voice", selection: $session.voice) {
                Text("Male").tag("caramel-2-male")
                Text("Female").tag("caramel-2-female")
            }
            TextField("Neighborhood or city (optional)", text: $session.area).textFieldStyle(.roundedBorder)
            Text("Your search area is included with general questions. Voice runs locally. Codex receives text through your ChatGPT account.")
                .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            Divider()
            Button("Quit Winston") { NSApp.terminate(nil) }.keyboardShortcut("q")
        }.frame(width: 254).padding(18)
    }
}
