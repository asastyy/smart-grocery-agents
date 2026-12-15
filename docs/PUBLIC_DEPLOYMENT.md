# Внешняя демонстрация

Для показа подойдет постоянно доступный Linux-сервер с Docker Compose, доменным
именем и входящими TCP-портами 80 и 443. Caddy завершает HTTPS и передает WebSocket
приложению. Streamlit остается на внутренней сети Docker и локальном порту хоста.
Профили, запасы и планы хранятся в SQLite на томе `household-state`. Запускаем один
экземпляр приложения с этой базой.

## Запуск

1. Направьте DNS-имя на сервер и укажите его в `.env` как `GROCERY_HOST`.
2. Для первой автономной проверки установите `MOCK_LLM=true`. Если нужен Gemini,
   владелец ключа настраивает на сервере `LLM_API_KEY`, `LLM_BASE_URL` и
   `LLM_MODEL`. До запуска с `MOCK_LLM=false` подтвердите лимит запросов.
3. Из корня репозитория запустите:

   ```sh
   docker compose -f compose.yaml -f compose.public.yaml config --quiet
   docker compose -f compose.yaml -f compose.public.yaml up --build -d
   ```

4. Откройте ссылку по HTTPS со второго устройства. В разделе «1. Профиль и запасы» создайте учебный
   профиль, сохраните запасы и меню. Проверьте кнопки интерфейса и вход в новой
   сессии после перезапуска контейнера:

   ```sh
   docker compose -f compose.yaml -f compose.public.yaml restart app
   ```

## Копия базы и проверка восстановления

Создайте согласованный снимок работающей базы через механизм SQLite Backup:

```sh
docker compose -f compose.yaml -f compose.public.yaml exec -T app python -c '
import sqlite3
from contextlib import closing
with closing(sqlite3.connect("file:/app/state/households.sqlite3?mode=ro", uri=True)) as source:
    with closing(sqlite3.connect("/tmp/grocery-backup.sqlite3")) as backup:
        source.backup(backup)
'
docker compose -f compose.yaml -f compose.public.yaml cp app:/tmp/grocery-backup.sqlite3 ./grocery-backup.sqlite3
```

Храните снимок в закрытом каталоге вне репозитория. Для проверки восстановления
загрузите его в отдельный тестовый том и запустите приложение с
`GROCERY_STATE_DB`, указывающим на копию. Войдите в учебный профиль, сверив
список запасов, последнее меню и отметку о приготовлении. Сохраняйте том
`household-state` при откате образа приложения.
