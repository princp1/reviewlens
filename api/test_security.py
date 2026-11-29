import os
import time
import uuid
import pytest
import requests

API_URL = os.getenv("API_URL", "http://87.242.102.114/api/v1")

# Маркеры стектрейсов и внутренних утечек Java/Spring/SQL/Python
STACKTRACE_MARKERS = [
    "exception",
    "traceback",
    "at org.springframework",
    "at java.",
    "java.lang.",
    "org.hibernate",
    "org.postgresql",
    "sqlexception",
    "nullpointerexception",
    "stacktrace",
    "caused by:",
    "syntax error at or near",
]


def assert_no_stacktrace(response: requests.Response):
    """Проверяет, что в теле ответа нет сырых стектрейсов и внутренних путей."""
    body_lower = response.text.lower()
    for marker in STACKTRACE_MARKERS:
        assert marker not in body_lower, (
            f"Обнаружена утечка внутренней ошибки ('{marker}') "
            f"при статусе {response.status_code}:\n{response.text[:500]}"
        )


def register_and_login(prefix: str = "sec") -> dict:
    """Создаёт изолированного пользователя через /register + /login и возвращает заголовки."""
    email = f"{prefix}_{uuid.uuid4().hex[:8]}@example.com"
    password = "Password123"

    reg_resp = requests.post(
        f"{API_URL}/auth/register",
        json={"username": email, "password": password},
        timeout=10,
    )
    assert reg_resp.status_code in (200, 201), f"Ошибка регистрации: {reg_resp.status_code} {reg_resp.text}"

    login_resp = requests.post(
        f"{API_URL}/auth/login",
        json={"username": email, "password": password},
        timeout=10,
    )
    assert login_resp.status_code == 200, f"Ошибка логина: {login_resp.status_code} {login_resp.text}"
    tokens = login_resp.json()
    return {
        "email": email,
        "password": password,
        "headers": {"Authorization": f"Bearer {tokens['accessToken']}"},
    }


@pytest.fixture(scope="module")
def two_users():
    """Создаёт Пользователя А и Пользователя Б."""
    user_a = register_and_login("sec_owner")
    user_b = register_and_login("sec_attacker")
    return {"user_a": user_a, "user_b": user_b}


@pytest.fixture(scope="module")
def created_analysis_id(two_users):
    """Создаёт анализ от имени Пользователя А через /analyses/create и возвращает его ID."""
    user_a = two_users["user_a"]
    create_resp = requests.post(
        f"{API_URL}/analyses/create",
        headers=user_a["headers"],
        json={"url": "https://otzovik.com/reviews/smartphone_apple_iphone_duo/"},
        timeout=15,
    )
    assert create_resp.status_code in (200, 201), (
        f"Не удалось создать анализ: {create_resp.status_code} {create_resp.text}"
    )
    data = create_resp.json()
    analysis_id = data.get("id")
    assert analysis_id is not None, f"В ответе нет id анализа: {data}"
    return analysis_id


# =====================================================================
# РАЗДЕЛ 1: КОНТРОЛЬ ДОСТУПА И ЗАЩИТА ОТ IDOR (AC-1)
# =====================================================================

def test_sec_01_idor_get_other_user_analysis(two_users, created_analysis_id):
    """SEC-01: Пользователь Б не может прочитать результат анализа Пользователя А по ID."""
    user_b = two_users["user_b"]

    resp = requests.get(
        f"{API_URL}/analyses/{created_analysis_id}",
        headers=user_b["headers"],
        timeout=10,
    )
    assert resp.status_code in (403, 404), (
        f"IDOR! Пользователь Б получил статус {resp.status_code} при чтении чужого анализа: {resp.text}"
    )
    assert_no_stacktrace(resp)


def test_sec_02_idor_delete_other_user_analysis(two_users, created_analysis_id):
    """SEC-02: Пользователь Б не может удалить анализ Пользователя А."""
    user_a = two_users["user_a"]
    user_b = two_users["user_b"]

    del_resp = requests.delete(
        f"{API_URL}/analyses/{created_analysis_id}",
        headers=user_b["headers"],
        timeout=10,
    )
    assert del_resp.status_code in (403, 404), (
        f"IDOR! Пользователь Б смог удалить чужой анализ ({del_resp.status_code}): {del_resp.text}"
    )
    assert_no_stacktrace(del_resp)

    check_resp = requests.get(
        f"{API_URL}/analyses/{created_analysis_id}",
        headers=user_a["headers"],
        timeout=10,
    )
    assert check_resp.status_code == 200, "После попытки удаления чужим пользователем анализ исчез!"


def test_sec_03_idor_list_analyses_isolation(two_users, created_analysis_id):
    """SEC-03: Список анализов Пользователя Б не содержит записей Пользователя А."""
    user_b = two_users["user_b"]

    resp = requests.get(
        f"{API_URL}/analyses",
        headers=user_b["headers"],
        timeout=10,
    )
    assert resp.status_code == 200
    items = resp.json() if isinstance(resp.json(), list) else resp.json().get("items", [])
    returned_ids = [item.get("id") or item.get("analysisId") for item in items]
    assert created_analysis_id not in returned_ids, (
        f"IDOR! В списке анализов Б обнаружен чужой ID {created_analysis_id}"
    )


@pytest.mark.parametrize(
    "bad_headers",
    [
        {},
        {"Authorization": ""},
        {"Authorization": "Bearer "},
        {"Authorization": "Bearer eyJhbGciOiJIUzI1NiJ9.invalid.signature"},
    ],
)
def test_sec_04_protected_endpoints_reject_invalid_token(bad_headers):
    """SEC-04: Защищённые эндпоинты отклоняют запросы без токена или с поддельным JWT."""
    for path in ["/user", "/analyses"]:
        resp = requests.get(f"{API_URL}{path}", headers=bad_headers, timeout=10)
        assert resp.status_code in (401, 403), (
            f"Эндпоинт {path} пропустил невалидный заголовок {bad_headers}: {resp.status_code}"
        )
        assert_no_stacktrace(resp)


# =====================================================================
# РАЗДЕЛ 2: API-ВАЛИДАЦИЯ ПРОТИВ XSS И ИНЪЕКЦИЙ (AC-2)
# =====================================================================

@pytest.mark.parametrize(
    "xss_email",
    [
        "<script>alert('XSS')</script>@test.ru",
        "\"><img src=x onerror=alert(1)>@test.ru",
        "javascript:alert(1)@test.ru",
    ],
)
def test_sec_06_api_register_rejects_xss_payloads(xss_email):
    """SEC-06 (API): Регистрация отклоняет XSS-пейлоады в поле username/email."""
    resp = requests.post(
        f"{API_URL}/auth/register",
        json={"username": xss_email, "password": "ValidPassword123!"},
        timeout=10,
    )
    assert resp.status_code in (400, 422), (
        f"Сервер принял XSS-email '{xss_email}' со статусом {resp.status_code}"
    )
    assert_no_stacktrace(resp)


def test_sec_07_api_login_rejects_sqli_and_xss():
    """SEC-07 (API): Логин безопасно отклоняет SQLi и XSS без утечки ошибок БД."""
    payloads = [
        {"username": "' OR 1=1 --", "password": "' OR 1=1 --"},
        {"username": "<script>alert(1)</script>", "password": "Password123"},
    ]
    for data in payloads:
        resp = requests.post(f"{API_URL}/auth/login", json=data, timeout=10)
        assert resp.status_code in (400, 401, 422)
        assert_no_stacktrace(resp)


# =====================================================================
# РАЗДЕЛ 3: ОТСУТСТВИЕ СТЕКТРЕЙСОВ В ОТВЕТАХ API (AC-4)
# =====================================================================

@pytest.mark.parametrize(
    "invalid_id",
    [
        "abc_invalid_id",
        "-99999999999999999999",
        "1; DROP TABLE analyses;--",
        "%00",
    ],
)
def test_sec_10_invalid_path_id_no_stacktrace(two_users, invalid_id):
    """SEC-10: Невалидный тип/значение {id} возвращает 400/404 без стектрейсов Spring/Java."""
    headers = two_users["user_a"]["headers"]
    resp = requests.get(f"{API_URL}/analyses/{invalid_id}", headers=headers, timeout=10)
    assert resp.status_code in (400, 401, 404, 422)
    assert_no_stacktrace(resp)


def test_sec_11_malformed_json_no_stacktrace(two_users):
    """SEC-11: Битый JSON в теле запроса не раскрывает внутренние классы парсера."""
    headers = {
        **two_users["user_a"]["headers"],
        "Content-Type": "application/json",
    }
    for path in ["/auth/login", "/analyses/create"]:
        resp = requests.post(
            f"{API_URL}{path}",
            headers=headers,
            data='{"broken_json": [1, 2, ',
            timeout=10,
        )
        assert resp.status_code in (400, 401, 422)
        assert_no_stacktrace(resp)


def test_sec_12_unknown_route_and_method_no_stacktrace(two_users):
    """SEC-12: Несуществующий маршрут и неподдерживаемый метод не отдают стектрейс."""
    headers = two_users["user_a"]["headers"]

    resp_404 = requests.get(f"{API_URL}/non_existent_endpoint_12345", headers=headers, timeout=10)
    assert resp_404.status_code in (401, 403, 404)
    assert_no_stacktrace(resp_404)

    resp_405 = requests.patch(f"{API_URL}/auth/login", json={}, timeout=10)
    assert resp_405.status_code in (400, 401, 404, 405)
    assert_no_stacktrace(resp_405)


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"username": None, "password": None},
    ],
)
def test_sec_13_null_and_empty_fields_no_null_pointer_stacktrace(body):
    """SEC-13: Передача null или пустого объекта не вызывает NullPointerException в ответе."""
    resp = requests.post(f"{API_URL}/auth/register", json=body, timeout=10)
    assert resp.status_code in (400, 422)
    assert_no_stacktrace(resp)