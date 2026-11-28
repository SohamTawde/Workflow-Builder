"""Optional Windows desktop notifications for workflow completions."""

import base64
import json
import logging
import os
import subprocess
from pathlib import Path


SCRIPT = r"""
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$data = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{payload}')) | ConvertFrom-Json
$icon = New-Object System.Windows.Forms.NotifyIcon
try {{
    $icon.Icon = [Drawing.SystemIcons]::Information
    $icon.Text = 'Workflow Builder'
    $icon.Visible = $true
    $icon.ShowBalloonTip(5000, 'Workflow Builder', [string]$data.message, [Windows.Forms.ToolTipIcon]::Info)
    $end = [DateTime]::UtcNow.AddSeconds(6)
    while ([DateTime]::UtcNow -lt $end) {{
        [Windows.Forms.Application]::DoEvents()
        Start-Sleep -Milliseconds 150
    }}
}} finally {{
    $icon.Dispose()
}}
"""


def notify_run(run):
    if os.name != "nt":
        return
    result = run.get("result") or {}
    workflow = result.get("workflow") or {}
    if not workflow.get("notify") or result.get("mode", "run") != "run":
        return
    status = {"completed": "completed", "partial": "completed with errors", "failed": "failed"}.get(run["status"])
    if not status:
        return
    message = f'{run["workflow_name"][:150]} {status}. Open Run history for details.'
    payload = base64.b64encode(json.dumps({"message": message}).encode()).decode()
    encoded = base64.b64encode(SCRIPT.format(payload=payload).encode("utf-16-le")).decode()
    shell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    try:
        subprocess.Popen(
            [str(shell), "-NoProfile", "-NonInteractive", "-STA", "-EncodedCommand", encoded],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except OSError as error:
        logging.warning("Could not open the Windows notification service: %s", error)
