# Установка на новом компьютере (Windows). Запускается через install.bat в корне проекта.
# Ставит Python 3.11 (если нет), распаковывает kotormo_files.zip (Tesseract, адаптер, словари),
# создаёт .venv с библиотеками и скачивает базовую модель перевода. Нужен интернет.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
Set-Location $Root

function Step($text) { Write-Host ''; Write-Host "== $text" -ForegroundColor Cyan }
function Fail($text) { Write-Host ''; Write-Host "ОШИБКА: $text" -ForegroundColor Red; exit 1 }

Step 'Проверяю папку проекта'
if ($Root -match '[^\x20-\x7E]') {
    Fail "В пути к папке есть русские или другие не латинские буквы:`n  $Root`nTesseract с таким путём не работает. Перенесите папку, например, в C:\kotormo и запустите install.bat снова."
}
Write-Host "  $Root"

Step 'Ищу Python 3.11'
function Find-Python {
    foreach ($v in '3.11', '3.12') {
        try { $p = & py "-$v" -c 'import sys; print(sys.executable)' 2>$null; if ($LASTEXITCODE -eq 0 -and $p) { return $p.Trim() } } catch {}
    }
    foreach ($v in '311', '312') {
        $p = Join-Path $env:LOCALAPPDATA "Programs\Python\Python$v\python.exe"
        if (Test-Path $p) { return $p }
        $p = "C:\Program Files\Python$v\python.exe"
        if (Test-Path $p) { return $p }
    }
    return $null
}
$Py = Find-Python
if (-not $Py) {
    Write-Host '  Python не найден, ставлю Python 3.11 через winget (несколько минут)...'
    try {
        winget install -e --id Python.Python.3.11 --scope user --accept-package-agreements --accept-source-agreements
    } catch {}
    $Py = Find-Python
}
if (-not $Py) {
    Fail "Не получилось поставить Python автоматически.`nСкачайте Python 3.11 с https://www.python.org/downloads/windows/ (Windows installer 64-bit),`nпри установке отметьте 'Add python.exe to PATH', потом снова запустите install.bat."
}
Write-Host "  $Py"

Step 'Распаковываю kotormo_files.zip (Tesseract, адаптер модели, словари)'
$need = @('tools\tesseract\tesseract.exe', 'models\nllb-sft\adapter_model.safetensors', 'models\langid.joblib',
          'models\ocr_vocab_ky.tsv.gz', 'models\ocr_vocab_ru.tsv.gz')
$missing = $need | Where-Object { -not (Test-Path (Join-Path $Root $_)) }
if ($missing) {
    $places = @($Root, (Split-Path $Root -Parent), "$HOME\Downloads", "$HOME\Downloads\Telegram Desktop", "$HOME\Desktop")
    $zip = $places | ForEach-Object { Join-Path $_ 'kotormo_files.zip' } | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $zip) {
        Fail "Не нашёл kotormo_files.zip.`nСохраните его из Telegram в папку проекта ($Root) или в 'Загрузки' и запустите install.bat снова."
    }
    Write-Host "  $zip"
    Expand-Archive -Path $zip -DestinationPath $Root -Force
    $missing = $need | Where-Object { -not (Test-Path (Join-Path $Root $_)) }
    if ($missing) { Fail "В архиве не хватает файлов: $($missing -join ', ')" }
} else {
    Write-Host '  уже на месте'
}

Step 'Создаю окружение .venv и ставлю библиотеки (10-20 минут, нужен интернет)'
$VPy = Join-Path $Root '.venv\Scripts\python.exe'
if (-not (Test-Path $VPy)) {
    & $Py -m venv .venv
    if ($LASTEXITCODE -ne 0) { Fail 'Не получилось создать .venv' }
}
& $VPy -m pip install --disable-pip-version-check -r requirements-lock.txt
if ($LASTEXITCODE -ne 0) { Fail 'pip не смог поставить библиотеки. Проверьте интернет и запустите install.bat снова: уже скачанное не потеряется.' }

Step 'Скачиваю базовую модель перевода NLLB (около 2,4 ГБ, один раз)'
$base = Join-Path $Root 'models\nllb-base'
$haveBase = (Test-Path "$base\config.json") -and ((Test-Path "$base\model.safetensors") -or (Test-Path "$base\pytorch_model.bin"))
if (-not $haveBase) {
    $env:HF_HOME = Join-Path $Root 'tmp\hf'          # кэш скачивания внутри проекта, потом удаляется
    $env:HF_HUB_DISABLE_SYMLINKS_WARNING = '1'
    & $VPy -X utf8 -m scripts.download_base
    if ($LASTEXITCODE -ne 0) { Fail 'Модель не скачалась. Проверьте интернет и запустите install.bat снова.' }
    Remove-Item -Recurse -Force $env:HF_HOME -ErrorAction SilentlyContinue
} else {
    Write-Host '  уже скачана'
}

Step 'Проверяю, что всё работает'
$langs = & (Join-Path $Root 'tools\tesseract\tesseract.exe') --list-langs 2>&1 | Out-String
foreach ($l in 'kir', 'rus', 'deu', 'eng') {
    if ($langs -notmatch "(?m)^$l\s*$") { Fail "В Tesseract нет языка $l" }
}
& $VPy -X utf8 -m pytest -q -p no:cacheprovider
if ($LASTEXITCODE -ne 0) { Fail 'Тесты не прошли (вывод выше).' }

Write-Host ''
Write-Host 'Готово. Теперь запускайте start.bat' -ForegroundColor Green
