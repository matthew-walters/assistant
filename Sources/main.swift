import AppKit
import Carbon
import SwiftUI

final class TalkWindow: NSPanel {
    override var canBecomeKey: Bool { true }
    override func cancelOperation(_ sender: Any?) {
        if delegateApp.session.busy || delegateApp.session.recording { delegateApp.session.stop() }
        else { orderOut(nil) }
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate {
    let session = Session()
    let panel = TalkWindow(contentRect: NSRect(x: 0, y: 0, width: 406, height: 510),
                           styleMask: [.titled, .fullSizeContentView, .closable], backing: .buffered, defer: false)
    private var status: NSStatusItem!
    private var shortcut: EventHotKeyRef?

    func applicationDidFinishLaunching(_ notification: Notification) {
        let menu = NSMenu()
        let appMenu = NSMenu()
        menu.addItem(withTitle: "", action: nil, keyEquivalent: "").submenu = appMenu
        appMenu.addItem(withTitle: "Quit Winston", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        let edit = NSMenu(title: "Edit")
        menu.addItem(withTitle: "", action: nil, keyEquivalent: "").submenu = edit
        edit.addItem(withTitle: "Undo", action: Selector(("undo:")), keyEquivalent: "z")
        edit.addItem(withTitle: "Redo", action: Selector(("redo:")), keyEquivalent: "Z")
        edit.addItem(.separator())
        edit.addItem(withTitle: "Cut", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        edit.addItem(withTitle: "Copy", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        edit.addItem(withTitle: "Paste", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        edit.addItem(withTitle: "Select All", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        NSApp.mainMenu = menu
        status = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
        status.button?.image = NSImage(systemSymbolName: "bird.fill", accessibilityDescription: "Winston")
        status.button?.target = self
        status.button?.action = #selector(toggle)
        status.button?.toolTip = "Winston • Hold ⌃⌥Space to talk"
        panel.title = "Winston"
        panel.titleVisibility = .hidden
        panel.titlebarAppearsTransparent = true
        panel.standardWindowButton(.closeButton)?.isHidden = true
        panel.standardWindowButton(.miniaturizeButton)?.isHidden = true
        panel.standardWindowButton(.zoomButton)?.isHidden = true
        panel.isMovableByWindowBackground = true
        panel.hidesOnDeactivate = false
        panel.isReleasedWhenClosed = false
        panel.level = .floating
        panel.collectionBehavior = [.moveToActiveSpace, .fullScreenAuxiliary]
        panel.contentView = NSHostingView(rootView: Panel(session: session) { [weak self] in
            self?.panel.orderOut(nil)
        })
        installShortcut()
        session.launch()
        show()
    }

    func show() {
        if !panel.isVisible, let button = status.button, let window = button.window,
           let screen = window.screen ?? NSScreen.main {
            let frame = screen.visibleFrame
            let x = max(frame.minX + 12, min(window.frame.midX - panel.frame.width / 2,
                                              frame.maxX - panel.frame.width - 12))
            panel.setFrameTopLeftPoint(NSPoint(x: x, y: frame.maxY - 8))
        }
        NSApp.activate(ignoringOtherApps: true)
        panel.makeKeyAndOrderFront(nil)
    }

    @objc func toggle() {
        if panel.isVisible { panel.orderOut(nil) } else { show() }
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        show()
        return true
    }

    func installShortcut() {
        var events = [EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed)),
                      EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyReleased))]
        let handler = InstallEventHandler(GetApplicationEventTarget(), { _, event, _ in
            if GetEventKind(event) == UInt32(kEventHotKeyPressed) {
                delegateApp.show()
                delegateApp.session.hold()
            } else {
                delegateApp.session.release()
            }
            return noErr
        }, 2, &events, nil, nil)
        guard handler == noErr else { return }
        let key = EventHotKeyID(signature: 0x57494e53, id: 1)
        session.hotkey = RegisterEventHotKey(UInt32(kVK_Space), UInt32(controlKey | optionKey),
                                              key, GetApplicationEventTarget(), 0, &shortcut) == noErr
    }

    func applicationWillTerminate(_ notification: Notification) {
        session.shutdown()
        if let shortcut { UnregisterEventHotKey(shortcut) }
    }
}

let app = NSApplication.shared
// Carry preferences across the bundle rename before Session reads them.
let defaults = UserDefaults.standard
if let previous = defaults.persistentDomain(forName: "local.lark.assistant") {
    for key in ["speak", "voice", "area"] where defaults.object(forKey: key) == nil {
        if let value = previous[key] { defaults.set(value, forKey: key) }
    }
}
let delegateApp = AppDelegate()
app.setActivationPolicy(.accessory)
app.delegate = delegateApp
app.run()
