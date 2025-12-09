# run_rubi.ps1

# Указываем путь к Python
$python = "C:\Users\admin\AppData\Local\Programs\Python\Python39\python.exe"

# Указываем папку проекта
$projectPath = "C:\RUBI"

# Делаем переход в папку с проектом
Set-Location $projectPath

# Запускаем main.py в cmd, чтобы видеть логи
Start-Process -FilePath "cmd.exe" -ArgumentList "/k `"$python`" main.py"
