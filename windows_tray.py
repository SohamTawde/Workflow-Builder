"""Run an optional Windows notification-area menu for the local server."""

import base64
import json
import os
import subprocess
import webbrowser
from contextlib import contextmanager
from pathlib import Path
from threading import Event, Thread

SCRIPT = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$parentProcess = [Diagnostics.Process]::GetProcessById(__PARENT__)
$icon = New-Object System.Windows.Forms.NotifyIcon
$menu = New-Object System.Windows.Forms.ContextMenuStrip
$timer = New-Object System.Windows.Forms.Timer

function Send-Command([string] $command) {
    [Console]::Out.WriteLine($command)
    [Console]::Out.Flush()
}

function Read-Status([string] $command) {
    Send-Command $command
    $line = [Console]::In.ReadLine()
    if ($line) { $line | ConvertFrom-Json }
}

try {
    $open = $menu.Items.Add('Open Workflow Builder')
    $open.add_Click({ Send-Command 'open' })
    $pause = $menu.Items.Add('Pause automatic runs')
    $pause.add_Click({ Read-Status 'toggle' | Out-Null })
    $history = $menu.Items.Add('Open run history')
    $history.add_Click({ Send-Command 'history' })
    $recent = $menu.Items.Add('Recent runs')
    $menu.add_Opening({
        $status = Read-Status 'status'
        if ($null -eq $status) { return }
        $pause.Text = if ($status.paused) { 'Resume automatic runs' } else { 'Pause automatic runs' }
        $recent.DropDownItems.Clear()
        if ($status.recent.Count -eq 0) {
            $recent.DropDownItems.Add('No runs yet').Enabled = $false
        } else {
            foreach ($label in $status.recent) {
                $item = $recent.DropDownItems.Add([string] $label)
                $item.add_Click({ Send-Command 'history' })
            }
        }
    })
    $menu.Items.Add((New-Object System.Windows.Forms.ToolStripSeparator)) | Out-Null
    $quit = $menu.Items.Add('Exit Workflow Builder')
    $quit.add_Click({ Send-Command 'exit'; [Windows.Forms.Application]::ExitThread() })
    $icon.Icon = [Drawing.SystemIcons]::Application
    $icon.Text = 'Workflow Builder'
    $icon.ContextMenuStrip = $menu
    $icon.add_DoubleClick({ Send-Command 'open' })
    $timer.Interval = 2000
    $timer.add_Tick({ if ($parentProcess.HasExited) { [Windows.Forms.Application]::ExitThread() } })
    $timer.Start()
    $icon.Visible = $true
    Send-Command 'ready'
    [Windows.Forms.Application]::Run()
} finally {
    $timer.Dispose()
    $icon.Visible = $false
    $icon.Dispose()
    $menu.Dispose()
    $parentProcess.Dispose()
}
"""


def failure_notice(message):
    if os.name == "nt":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, message, "Workflow Builder", 0x10)


@contextmanager
def tray_session(server, url):
    if os.name != "nt":
        raise ValueError("Tray mode is available on Windows.")
    shell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    encoded = base64.b64encode(SCRIPT.replace("__PARENT__", str(os.getpid())).encode("utf-16-le")).decode()
    process = subprocess.Popen(
        [str(shell), "-NoProfile", "-NonInteractive", "-STA", "-EncodedCommand", encoded],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    ready, startup_failed = Event(), Event()

    def listen():
        try:
            for line in process.stdout:
                command = line.strip()
                if command == "ready":
                    ready.set()
                elif command == "open":
                    webbrowser.open(url + "/#/workspace")
                elif command == "history":
                    webbrowser.open(url + "/#/workspace/history")
                elif command == "exit":
                    return
                elif command in ("status", "toggle"):
                    with server.lock:
                        paused = server.store.paused()
                        if command == "toggle":
                            paused = server.store.set_paused(not paused)["paused"]
                        rows = server.store.db.execute(
                            "SELECT workflow_name, status FROM runs ORDER BY id DESC LIMIT 5"
                        )
                        recent = [f'{row["workflow_name"][:55]} · {row["status"].title()}' for row in rows]
                    process.stdin.write(json.dumps({"paused": paused, "recent": recent}) + "\n")
                    process.stdin.flush()
        except (BrokenPipeError, OSError):
            pass
        finally:
            if ready.is_set():
                server.shutdown()
            else:
                startup_failed.set()
                ready.set()

    thread = Thread(target=listen, name="tray-controls", daemon=True)
    thread.start()
    try:
        if not ready.wait(8) or startup_failed.is_set():
            raise ValueError("The Windows tray could not start. Open Workflow Builder in console mode instead.")
        yield
    finally:
        if process.poll() is None:
            process.terminate()
        process.wait(timeout=3)
        thread.join(timeout=1)
        process.stdin.close()
        process.stdout.close()
