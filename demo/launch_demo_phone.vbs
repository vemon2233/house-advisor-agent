' HouseAdvisor demo phone window - zero-flash hidden launcher (desktop shortcut target)
Set fso = CreateObject("Scripting.FileSystemObject")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
Set sh = CreateObject("WScript.Shell")
sh.Run "powershell -NoProfile -ExecutionPolicy Bypass -File """ & dir & "\demo_phone_window.ps1""", 0, False
