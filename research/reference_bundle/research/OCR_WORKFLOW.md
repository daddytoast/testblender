# Локальная работа с PDF: безопасный порядок

Оригиналы семи книг (см. source_manifest.json) держать на VPS в `/home/dev/nakladka-literature/originals/`, не в Git. Отдельные каталоги `ocr/`, `text/`, `logs/`. Ни исходные книги, ни полные OCR-тексты не отправлять на GitHub. Локальное чтение законно полученных экземпляров не означает право их публичного распространения.

1. Проверить ОС и инструменты (только чтение):

```bash
cat /etc/os-release
command -v ocrmypdf || true
command -v tesseract || true
command -v pdftotext || true
command -v pdfinfo || true
tesseract --list-langs 2>/dev/null || true
df -h /home/dev
```

2. Если Debian/Ubuntu, и только после отдельного согласования установки, возможна команда:

```bash
sudo apt install ocrmypdf tesseract-ocr-rus tesseract-ocr-eng poppler-utils
```

Это системное изменение; без подтверждения не выполнять. Если версия ОС другая, использовать её пакетный менеджер. Проверить `ocrmypdf --version`, `ocrmypdf --help` и языки. Не обновлять всю систему ради OCR.

3. Создать локальную структуру, передать оригиналы через MobaXterm/SFTP. Проверить sha256sum и pdfinfo. Для S02/S03 текст уже есть, OCR не нужен. Для остальных сначала пробный диапазон на копии, например S01 PDF 141–147:

```bash
base=/home/dev/nakladka-literature
mkdir -p "$base/ocr" "$base/text" "$base/logs"
ocrmypdf -l rus+eng --skip-text --pages 141-147 --output-type pdf --optimize 0 -j 2 \
  "$base/originals/2024_Дефекты_нижних_конечностей_на_уровне_бедра.pdf" \
  "$base/ocr/S01_pilot.pdf"
pdftotext -layout -f 141 -l 147 "$base/ocr/S01_pilot.pdf" "$base/text/S01_pilot.txt"
```

Проверить поддержку `--pages` в установленной версии. Выходной PDF сохраняет все страницы, распознаются указанные. Не перезаписывать уже существующий результат. Проверить число страниц, читаемость оригинала/копии, совпадение нумерации, текст, таблицы и рисунки; особенно Ø, числа с запятой, артикулы, минусы и размеры. Сканированный рисунок нельзя считать извлечённым только по тексту. Если качество неудовлетворительно — сверить вручную. Полный OCR пяти книг (1243 страницы) — необязательный следующий шаг; начать с целевых страниц, не занимать сервер без необходимости. Не выполнять длительный OCR на VPS до проверки ресурсов и явного согласования.

Документация: https://ocrmypdf.readthedocs.io/en/stable/installation.html ; https://ocrmypdf.readthedocs.io/en/stable/cookbook.html ; https://manpages.ubuntu.com/manpages/noble/man1/ocrmypdf.1.html

Adobe Acrobat подключён в ChatGPT, но прямые операции обработки в текущем сеансе не были доступны. Это отдельный путь для небольших диапазонов, при желании и если интерфейс даёт вызов OCR; подключение не переносит файлы на VPS и не устанавливает Codex CLI-плагины. В этом комплекте распознанных копий нет.
