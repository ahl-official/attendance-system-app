$ErrorActionPreference = 'SilentlyContinue'
$py = 'C:\Users\HP\Desktop\attendance system app\attendance-app\bridge\aiface_web_sheets\.venv\Scripts\python.exe'
$script = 'C:\Users\HP\Desktop\attendance system app\attendance-app\bridge\aiface_web_sheets\aiface_web_to_sheets.py'
$cwd = 'C:\Users\HP\Desktop\attendance system app\attendance-app\bridge\aiface_web_sheets'
$running = @(Get-CimInstance Win32_Process -Filter "name='python.exe'" |
  Where-Object { $_.CommandLine -like '*aiface_web_to_sheets.py*' })
if ($running.Count -gt 1) {
  $running | Select-Object -Skip 1 | ForEach-Object {
    Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
  }
}
elseif ($running.Count -eq 0) {
  Start-Process -FilePath $py -ArgumentList "`"$script`"" -WorkingDirectory $cwd -WindowStyle Hidden
}
