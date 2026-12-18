# Лабораторна робота №4

RESTful API для обліку витрат на Flask і PostgreSQL з аутентифікацією через JSON Web Tokens, паролями в Argon2id та рольовою моделлю доступу (RBAC): `user`, `auditor`, `admin`. Безпековий функціонал покритий модульними та end-to-end тестами, що проганяються в GitHub Actions разом з базою даних.

> *Відтепер жоден сервітор не пройде до Адміністратуму без печатки Інквізиції. Печатку перевіряють на кожних воротах, а пароль від неї Адептус Механікус перемелює в Argon2 так, що навіть сам Омніссія не відновить його назад.*

Лабораторна продовжує [лабораторну №3](https://github.com/karpetsmyroslav-arch/Servers_lab_3): ORM, міграції, валідація та варіант 3 (рахунки) залишились, а всі ендпоінти, крім реєстрації, входу та healthz, тепер вимагають токен.

## Варіант індивідуального завдання

Номер залікової книжки: **N = 5**, `V = (5 % 3) + 1 = 3`. **Варіант 3 - рахунки користувача (Account)**: у кожного користувача рахунок з балансом, ендпоінт поповнення, а сума кожної витрати автоматично списується з рахунку. Докладно реалізацію описано в README лабораторної №3. У цій роботі рахунком керує лише його власник (і адміністратор), аудитор баланс тільки переглядає.

## Що додано

| Вимога | Як реалізовано |
| --- | --- |
| `POST /register` | Створює користувача з роллю `user` і рахунок з нульовим балансом. Поле `role` у тілі відхиляється з `400`, тож роль собі не обрати |
| `POST /login` | Перевіряє логін і пароль, видає Access JWT. Роль передається в claim `roles` |
| Зберігання паролів | **Argon2id** ([argon2-cffi](https://argon2-cffi.readthedocs.io/)) з рекомендованими параметрами RFC 9106: 64 МіБ пам'яті, 3 проходи, 4 потоки, випадкова сіль для кожного пароля. У БД лежить лише хеш |
| Аутентифікація | Токен передається в заголовку `Authorization: Bearer <token>`. Без токена, з пошкодженим, підробленим чи простроченим токеном - `401 Unauthorized` |
| RBAC | Декоратор `roles_required` ([app/security.py](app/security.py)) повертає `403 Forbidden`, якщо ролі не вистачає. Чужі дані звичайного користувача - `404 Not Found` |
| Тести | 273 тести pytest: модульні (хешування, декоратор ролей, конфігурація) та end-to-end (реєстрація → вхід → запити з токеном, уся матриця доступів) |
| CI | GitHub Actions: лінтер, pytest із сервісом PostgreSQL, перевірка міграцій, збірка Docker-образу та колекція Bruno проти запущеного стека |

## Аутентифікація

### Реєстрація

```http
POST /register
Content-Type: application/json

{ "username": "anna", "password": "correct horse battery staple", "name": "Анна" }
```

```json
{ "id": 1, "username": "anna", "name": "Анна", "role": "user" }
```

- `username` - від 3 до 50 символів: латинські літери, цифри, `_`, `.`, `-`. Регістр не враховується: логін зберігається в нижньому регістрі, `Anna` і `anna` - один користувач. Зайнятий логін - `409` з `"error": "conflict"`.
- `password` - від 8 до 128 символів. Пробіли по краях не обрізаються: вони теж частина пароля.
- `name` - необов'язкове ім'я для відображення; без нього береться логін.
- Пароль і його хеш ніколи не повертаються у відповідях.

### Вхід

```http
POST /login
Content-Type: application/json

{ "username": "anna", "password": "correct horse battery staple" }
```

```json
{ "access_token": "eyJhbGciOiJIUzI1NiIs...", "token_type": "Bearer", "expires_in": 3600 }
```

Payload токена (підпис HS256 ключем `JWT_SECRET_KEY`):

```json
{
  "sub": "1",
  "roles": ["user"],
  "type": "access",
  "fresh": false,
  "iat": 1797595200,
  "nbf": 1797595200,
  "exp": 1797598800,
  "jti": "97368b11-e35d-4cc2-b332-c288f718279c"
}
```

Хибний пароль і неіснуючий логін дають однакову відповідь `401` з `"error": "invalid_credentials"`. Для неіснуючого логіна пароль теж хешується, тож за часом відповіді не видно, які логіни зареєстровано. Якщо параметри Argon2 у конфігурації посилили, хеш користувача переобчислюється з новими параметрами під час наступного успішного входу.

### Запити з токеном

```http
GET /record/1
Authorization: Bearer eyJhbGciOiJIUzI1NiIs...
```

| Ситуація | Відповідь |
| --- | --- |
| Немає заголовка `Authorization` або він не `Bearer ...` | `401`, `"error": "unauthorized"` |
| Токен пошкоджено, підпис не збігається, `alg: none` | `401`, `"error": "invalid_token"` |
| Строк дії минув (за замовчуванням 60 хвилин) | `401`, `"error": "invalid_token"`, `"message": "Access token has expired"` |
| Користувача видалено або змінено його роль | `401`, `"error": "invalid_token"` - треба увійти знову |
| Токен дійсний, але ролі не вистачає | `403`, `"error": "forbidden"` |

Кожна відповідь `401` містить заголовок `WWW-Authenticate: Bearer ...` (RFC 6750).

JWT не зберігається на сервері, тож відкликати окремий токен не можна. Щоб старі привілеї не діяли до кінця строку, на кожному запиті сервер звіряє роль із claim `roles` з роллю в БД: після зміни ролі чи видалення облікового запису наявні токени одразу перестають працювати.

## Ролі та матриця доступу

| Роль | Права |
| --- | --- |
| `user` | Лише власні дані: свої витрати, свої персональні категорії, свій рахунок. Адміністративні ендпоінти - `403`, чужі дані - `404` (виглядають як неіснуючі, тож id інших користувачів не розкриваються) |
| `auditor` | Лише читання: бачить усіх користувачів, усі витрати, категорії та рахунки. Будь-яка спроба запису - `403` |
| `admin` | Повний доступ: глобальні категорії, зміна ролей, видалення будь-яких записів і користувачів |

| Ресурс / дія | Ендпоінт | user | auditor | admin |
| --- | --- | --- | --- | --- |
| Реєстрація та вхід | `POST /register`, `POST /login` | ✅ публічний | ✅ публічний | ✅ публічний |
| Стан системи | `GET /healthz/live`, `GET /healthz/ready` | ✅ публічний | ✅ публічний | ✅ публічний |
| Профіль | `GET /user/<user_id>` | ✅ лише свій, чужий `404` | ✅ будь-який | ✅ будь-який |
| Список користувачів | `GET /users` | ❌ `403` | 👁 читання | ✅ |
| Видалення користувача | `DELETE /user/<user_id>` | ❌ `403` | ❌ `403` | ✅ |
| Зміна ролі | `PATCH /user/<user_id>/role` | ❌ `403` | ❌ `403` | ✅ |
| Рахунок | `GET /user/<user_id>/account` | ✅ лише свій | 👁 будь-який | ✅ будь-який |
| Поповнення рахунку | `POST /user/<user_id>/account/deposit` | ✅ лише свій | ❌ `403` | ✅ будь-який |
| Створення витрати | `POST /record` | ✅ лише собі | ❌ `403` | ✅ будь-кому |
| Перегляд витрати | `GET /record/<record_id>` | ✅ лише свої | 👁 будь-які | ✅ будь-які |
| Видалення витрати | `DELETE /record/<record_id>` | ✅ лише свої | ❌ `403` | ✅ будь-які |
| Фільтрація витрат | `GET /record?user_id=X&category_id=Y` | ⚠️ лише за своїм `user_id` | ✅ за всіма | ✅ за всіма |
| Список категорій | `GET /category` | глобальні + свої | 👁 усі | ✅ усі |
| Глобальні категорії | `POST /category/global`, `DELETE /category/<id>` | 👁 перегляд, `403` | 👁 перегляд, `403` | ✅ створення / видалення |
| Персональні категорії | `POST /category`, `DELETE /category/<id>` | ✅ свої | 👁 перегляд, `403` | ✅ будь-які |

Уточнення до матриці:

- **Записи.** У `POST /record` поле `user_id` не обов'язкове: без нього запис створюється для власника токена. Звичайний користувач, що вказав чужий `user_id`, отримує ту саму відповідь, що й для неіснуючого (`400 User with id X does not exist`).
- **Категорія запису** має бути глобальною або персональною категорією власника запису. Чужу персональну категорію використати не можна навіть адміністратору: інакше витрата користувача потрапила б у категорію, якої він не бачить.
- **Фільтрація.** Звичайному користувачу `user_id` підставляється з токена, тож `GET /record` без параметрів повертає його витрати, а `?category_id=Y` - його витрати в категорії. Чужий `user_id` дає `404`. Аудитор і адмін мають вказати хоча б один параметр (`400` інакше), як у лабораторній №3.
- **Категорії.** Глобальна категорія має `"owner_id": null`, персональна - id власника. Користувач, що намагається видалити глобальну категорію, отримує `403` (він її бачить, але це адміністративна дія), а чужу персональну - `404`. Видалення категорії видаляє її записи, видалення користувача - його рахунок, записи й персональні категорії.

### Перший адміністратор

Через API роль `admin` видати нікому, поки адміністратора немає, а реєстрація завжди дає роль `user`. Першого адміністратора створює консольна команда:

```bash
docker compose exec app flask users create admin --role admin
# пароль запитується двічі; без діалогу: --password <пароль> або змінна NEW_USER_PASSWORD

docker compose exec app flask users set-role anna auditor   # змінити роль з консолі
```

Далі адміністратор змінює ролі через API:

```http
PATCH /user/2/role
Authorization: Bearer <токен адміністратора>
Content-Type: application/json

{ "role": "auditor" }
```

## Запуск через Docker Compose

Потрібні [Git](https://git-scm.com/) та [Docker](https://docs.docker.com/get-docker/) із Compose v2 (входить до Docker Desktop).

```bash
git clone <URL репозиторію>
cd <тека репозиторію>
cp .env.example .env
# впишіть у .env ключ JWT_SECRET_KEY, наприклад згенерований так:
python -c "import secrets; print(secrets.token_urlsafe(48))"

docker compose up --build --detach --wait
docker compose exec app flask users create admin --role admin
```

Застосунок буде доступний на `http://localhost:8080`. Зупинити його: `docker compose down`. Дані лежать у томі `pgdata` і переживають `down`/`up`. Видалити їх разом з томом: `docker compose down -v`.

Без `JWT_SECRET_KEY` Compose не запуститься, а застосунок відмовиться стартувати з ключем, коротшим за 32 символи. Значення за замовчуванням немає навмисно: інакше токени на будь-якому розгортанні, де ключ забули змінити, підписувалися б ключем, відомим усім, хто бачив репозиторій.

### Змінні середовища

| Змінна | За замовчуванням | Призначення |
| --- | --- | --- |
| `JWT_SECRET_KEY` | **немає, обов'язкова** | Ключ підпису JWT (HS256), щонайменше 32 символи |
| `JWT_ACCESS_TOKEN_EXPIRES_MINUTES` | `60` | Строк дії Access Token у хвилинах |
| `APP_PORT` | `8080` | Порт застосунку на хості |
| `DB_PORT` | `5432` | Порт PostgreSQL на хості |
| `POSTGRES_USER` | `expense` | Користувач БД |
| `POSTGRES_PASSWORD` | `expense` | Пароль БД. Для чогось, крім локального запуску, задайте власний |
| `POSTGRES_DB` | `expense` | Назва БД |
| `POSTGRES_HOST`, `POSTGRES_PORT` | `localhost`, `5432` | Адреса БД для застосунку. У Compose встановлюються автоматично (`db:5432`) |
| `DATABASE_URL` | немає | Повна адреса БД (`postgresql://user:pass@host:port/db`). Якщо задана, змінні `POSTGRES_*` не використовуються |

## API

| Ендпоінт | Призначення | Успіх | Помилки |
| --- | --- | --- | --- |
| `POST /register` | Реєстрація (роль `user`) і створення рахунку | `201` | `400`, `409` |
| `POST /login` | Вхід, видача Access JWT | `200` | `400`, `401` |
| `GET /users` | Список користувачів | `200` | `401`, `403` |
| `GET /user/<user_id>` | Один користувач | `200` | `401`, `404` |
| `PATCH /user/<user_id>/role` | Змінити роль | `200` | `400`, `401`, `403`, `404` |
| `DELETE /user/<user_id>` | Видалити користувача, його рахунок, записи й персональні категорії | `204` | `401`, `403`, `404` |
| `GET /user/<user_id>/account` | Рахунок користувача | `200` | `401`, `404` |
| `POST /user/<user_id>/account/deposit` | Поповнити рахунок | `200` | `400`, `401`, `403`, `404` |
| `GET /category` | Доступні категорії | `200` | `401` |
| `POST /category` | Створити персональну категорію | `201` | `400`, `401`, `403` |
| `POST /category/global` | Створити глобальну категорію | `201` | `400`, `401`, `403` |
| `DELETE /category/<category_id>` | Видалити категорію та її записи | `204` | `401`, `403`, `404` |
| `GET /record?user_id=X&category_id=Y` | Записи за фільтром | `200` | `400`, `401`, `404` |
| `GET /record/<record_id>` | Один запис | `200` | `401`, `404` |
| `POST /record` | Створити запис і списати суму з рахунку | `201` | `400`, `401`, `403` |
| `DELETE /record/<record_id>` | Видалити запис | `204` | `401`, `403`, `404` |
| `GET /healthz/live` | Процес живий | `200` | |
| `GET /healthz/ready` | Застосунок має з'єднання з БД | `200` | `503` |

`POST /user` з лабораторної №3 видалено: користувачі з'являються лише через `POST /register` (або консольну команду).

### Тіла запитів

`POST /category` і `POST /category/global`:

```json
{ "name": "Продукти" }
```

`POST /user/<user_id>/account/deposit`:

```json
{ "amount": 100.50 }
```

`POST /record` (`user_id` необов'язковий, за замовчуванням - власник токена):

```json
{ "category_id": 1, "amount": 30.25 }
```

Відповідь - запис і залишок на рахунку після списання:

```json
{
  "id": 1,
  "user_id": 1,
  "category_id": 1,
  "created_at": "2026-01-01T12:00:00.000000+00:00",
  "amount": "30.25",
  "remaining_balance": "70.25"
}
```

`amount` - від 0.01 до 1000000000, не більше двох знаків після коми, без округлення. Суми повертаються рядком, щоб клієнт не втратив точність на `float`.

### Помилки

Усі помилки мають поля `error` та `message`. Якщо дані не пройшли перевірку схемою, додається поле `errors` з переліком проблем для кожного поля:

```json
{
  "error": "invalid_request",
  "message": "Request validation failed",
  "errors": { "password": ["Length must be between 8 and 128."] }
}
```

```json
{ "error": "forbidden", "message": "Access denied: insufficient privileges" }
```

```json
{ "error": "unauthorized", "message": "Missing Authorization Header" }
```

Невідомі поля в тілі запиту відхиляються з `400`. Невідомі query-параметри ігноруються. Ідентифікатор у шляху, що не вміщується в `INTEGER`, дає `404`.

## Структура

| Файл | Вміст |
| --- | --- |
| [`app/security.py`](app/security.py) | Хешування паролів (Argon2id), декоратор `roles_required`, обробка помилок JWT, перевірка власника токена |
| [`app/auth.py`](app/auth.py) | `POST /register`, `POST /login` |
| [`app/cli.py`](app/cli.py) | Команди `flask users create` і `flask users set-role` |
| [`app/models.py`](app/models.py) | Моделі ORM `User` (з логіном, хешем пароля й роллю), `Category` (з власником), `Account`, `Record` |
| [`app/schemas.py`](app/schemas.py) | Схеми marshmallow: вхідні (перетворюють JSON на DTO) та вихідні |
| [`app/users.py`](app/users.py), [`app/accounts.py`](app/accounts.py), [`app/categories.py`](app/categories.py), [`app/records.py`](app/records.py) | Маршрути з перевіркою ролей і власника даних |
| [`app/config.py`](app/config.py) | Налаштування зі змінних середовища: БД, JWT, параметри Argon2 |
| [`app/errors.py`](app/errors.py), [`app/validation.py`](app/validation.py) | Єдиний JSON-формат помилок, завантаження тіла запиту через схему |
| [`migrations/versions/`](migrations/versions) | Міграції схеми |

### Схема БД

```
users (id, username UNIQUE, name, password_hash, role IN ('user', 'auditor', 'admin'))
  ├── accounts   (id, user_id UNIQUE → users.id ON DELETE CASCADE, balance >= 0)
  ├── categories (id, name, owner_id → users.id ON DELETE CASCADE; NULL - глобальна)
  └── records    (id, user_id → users.id ON DELETE CASCADE,
                  category_id → categories.id ON DELETE CASCADE,
                  created_at, amount > 0)
```

## Міграції

| Версія | Що робить |
| --- | --- |
| [`0001`](migrations/versions/0001_initial_schema.py) | Таблиці `users`, `categories`, `records` |
| [`0002`](migrations/versions/0002_accounts.py) | Таблиця `accounts` (варіант 3) |
| [`0003`](migrations/versions/0003_auth_and_roles.py) | `users.username`, `users.password_hash`, `users.role`; `categories.owner_id` |

Міграція `0003` зберігає наявні дані: користувачі, створені до неї, отримують логін `user<id>`, роль `user` і хеш-заглушку `!`, з якою увійти неможливо (пароля в них ніколи не було), а наявні категорії стають глобальними. Відкат `0003` видаляє персональні категорії, щоб вони не стали глобальними й видимими всім.

У Docker міграції застосовуються автоматично при старті контейнера. Локально: `flask db upgrade`, `flask db downgrade base`, `flask db check`.

## Тести

```bash
docker compose up --detach --wait db
pytest                                       # усі тести
pytest --maxfail=1 --disable-warnings -v     # як у CI
```

Тести працюють з окремою БД `<назва БД>_test` (створюється автоматично), схему якої будують ті самі міграції: на початку вони проганяються вгору, вниз до нуля і знову вгору. Якщо `JWT_SECRET_KEY` не задано, тести використовують власний тестовий ключ. Argon2id у тестах має мінімальну вартість (1 прохід, 8 КіБ), щоб сотні реєстрацій не забирали хвилини; окремий тест перевіряє, що без перевизначень застосунок хешує з профілем RFC 9106.

| Файл | Що перевіряє |
| --- | --- |
| [`tests/test_security.py`](tests/test_security.py) | **Модульні**: хеш має формат Argon2id і випадкову сіль, перевірка правильного й неправильних паролів, MD5/bcrypt/пошкоджені хеші не приймаються, параметри RFC 9106, `needs_rehash`; декоратор `roles_required` на окремому маршруті; застосунок не стартує без надійного `JWT_SECRET_KEY` |
| [`tests/test_auth.py`](tests/test_auth.py) | **End-to-end**: приклади з завдання; реєстрація (роль `user`, хеш замість пароля, унікальність логіна, заборона поля `role`, валідація), вхід (claims `sub`/`roles`/`exp`, HS256, однакова відповідь на хибний пароль і неіснуючий логін, оновлення хешу), `401` без токена, з пошкодженим, підробленим, непідписаним (`alg: none`), простроченим токеном, після видалення користувача та зміни ролі; кожен непублічний маршрут вимагає токен |
| [`tests/test_rbac.py`](tests/test_rbac.py) | **End-to-end**: уся матриця доступів - 56 комбінацій роль × ендпоінт з очікуваним статусом; користувач бачить лише свої категорії й записи, чужі дані дають `404`; аудитор нічого не може змінити (знімок даних до й після спроб запису однаковий) |
| [`tests/test_records.py`](tests/test_records.py), [`tests/test_accounts.py`](tests/test_accounts.py), [`tests/test_categories.py`](tests/test_categories.py), [`tests/test_users.py`](tests/test_users.py) | Функціонал лабораторних №2-3 від імені користувачів з токенами: валідація, списання з рахунку, паралельні витрати без перевитрати балансу |
| [`tests/test_migrations.py`](tests/test_migrations.py), [`tests/test_health.py`](tests/test_health.py), [`tests/test_errors.py`](tests/test_errors.py) | Відповідність міграцій моделям, міграція `0003` на наявних даних і її відкат, healthz, формат помилок |

Тест `test_frozen_time_check` із завдання заморожує час через [pytest-freezer](https://github.com/pytest-dev/pytest-freezer). Той самий механізм перевіряє, що токен діє 59 хвилин і перестає діяти після 61-ї.

## Колекція Bruno

Колекція лежить у [`bruno_collection/`](bruno_collection) у форматі OpenCollection (YAML), потрібен [Bruno](https://www.usebruno.com/) версії 3 або новішої.

1. Створіть адміністратора з паролем, як у змінній `admin_password` середовища `local`:
   `docker compose exec app flask users create admin --role admin --password admin-password-change-me`
2. У Bruno виберіть **Open Collection** і вкажіть теку `bruno_collection`, середовище `local` або `remote`.
3. Запускайте всю колекцію через **Run**.

| Папка | Що робить |
| --- | --- |
| Health | Публічні healthz |
| Auth | Реєструє двох користувачів і аудитора (логіни з випадковим суфіксом), перевіряє помилки реєстрації та входу, входить усіма ролями й зберігає токени, перевіряє `401` |
| Users, Categories, Records, Accounts | Функціонал від імені різних ролей: дозволені дії, `403` для заборонених, `404` для чужих даних |
| Cleanup | Адміністратор видаляє створених користувачів; токен видаленого користувача дає `401` |

Запуск із терміналу (потрібен Node.js):

```bash
cd bruno_collection
npx @usebruno/cli run --env local
npx @usebruno/cli run --env local --env-var base_url=http://localhost:8081 --env-var admin_password=<пароль>
```

## Локальна розробка

Потрібен Python 3.13 і запущений контейнер з БД:

```bash
docker compose up --detach --wait db

python -m venv .venv
source .venv/bin/activate      # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt -r requirements-dev.txt
# на Windows: pip install -r requirements.txt -r requirements-dev.txt -r requirements-windows.txt

export JWT_SECRET_KEY=<щонайменше 32 символи>   # PowerShell: $env:JWT_SECRET_KEY = "..."
flask db upgrade
flask users create admin --role admin
flask run --port 8080
ruff check . && ruff format --check .
pytest
```

## CI

Workflow [`.github/workflows/ci.yml`](.github/workflows/ci.yml) запускається при кожному `push` або `pull_request` у `main` чи `master` і має два етапи:

1. **Lint and tests.** Піднімає сервіс PostgreSQL 18, встановлює залежності з перевіркою хешів, запускає `ruff`, потім `pytest --maxfail=1 --disable-warnings -v` з `DATABASE_URL` та `JWT_SECRET_KEY`, застосовує міграції й перевіряє, що вони збігаються з моделями.
2. **Docker image and API collection** (лише якщо перший етап пройшов). Генерує випадковий `JWT_SECRET_KEY`, збирає образ, піднімає весь стек через Compose, створює адміністратора командою `flask users create` і проганяє колекцію Bruno проти запущеного застосунку.
