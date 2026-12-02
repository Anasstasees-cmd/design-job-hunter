# Развёртывание

## Что даёт GitHub

Репозиторий — резервная копия исходников и удобный способ переноса кода. Для мониторинга нужен постоянно работающий компьютер с интернетом. GitHub Actions для постоянного Telegram-мониторинга в этом комплекте не используется.

## На другом Mac

1. Скачайте код и распакуйте в ~/design-job-bot вне защищённых macOS папок Documents/Desktop/Downloads. Не перезаписывайте существующую рабочую папку.
2. Установите Python 3.9 или новее, если его нет.
3. Откройте SETUP.command. Введите локально API ID/hash и токен, войдите с телефона по QR, выберите папку Orders и отправьте /start боту по подсказке.
4. На прежнем Mac остановите мониторинг через STOP_SERVICE.command из ~/design-job-bot. Сохраняйте его данные, пока перенос не проверен.
5. На новом Mac откройте RUN.command и проверьте /status и /sources в боте. Остановите ручной запуск через Ctrl+C, затем откройте INSTALL_SERVICE.command для фоновой работы.
6. Mac должен оставаться включённым и не спать. Автозапуск происходит после входа пользователя в macOS.

## На Linux-сервере для круглосуточной работы

Нужен сервер с доступом к Telegram и Python 3.9+. Работайте под отдельным непривилегированным пользователем. Пример предполагает путь /home/bot/design-job-hunter; замените его на фактический.

```bash
cd /home/bot/design-job-hunter
umask 077
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python setup_local.py
```

Настройка интерактивная: API ID/hash, токен, QR и при необходимости облачный пароль. QR отображается в SSH-терминале, его сканируют телефоном. Если запускаете новую машину для того же бота, остановите старый монитор перед рабочим запуском новой копии.

Для проверки запустите `.venv/bin/python vacancy_monitor.py`, проверьте /status и /sources. После проверки остановите через Ctrl+C. Для фоновой работы можно создать /etc/systemd/system/design-job-hunter.service с заменёнными User и путями:

```ini
[Unit]
Description=Design Job Hunter
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=bot
WorkingDirectory=/home/bot/design-job-hunter
ExecStart=/home/bot/design-job-hunter/.venv/bin/python /home/bot/design-job-hunter/vacancy_monitor.py
Restart=on-failure
RestartSec=60
UMask=0077

[Install]
WantedBy=multi-user.target
```

После создания unit-файла администратор выполняет:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now design-job-hunter
sudo systemctl status design-job-hunter
sudo journalctl -u design-job-hunter -n 30
```

Это инструкция, сервер и systemd-служба автоматически не созданы.

## Данные и резервная копия

.env и data/ создаются локально. Не храните их в GitHub, не отправляйте в чат и не включайте в исходный архив. Сессии дают доступ к аккаунту Telegram. База хранит очередь и признаки уже обработанных объявлений.

Для переноса без потери истории дублей сначала остановите старую службу и сделайте защищённую резервную копию .env и всей data/. Переносите их напрямую между своими устройствами защищённым способом, не через Git. Не объединяйте SQLite вручную и не копируйте активную базу во время записи. Свежая настройка на другой машине создаёт новую базу, поэтому прежняя история дублей в неё не попадёт.

При утечке сессии завершите её через Telegram → Устройства. При утечке токена перевыпустите его в BotFather. Архив исходников не заменяет приватную резервную копию базы.
