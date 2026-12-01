import pytest

# 5 разных моковых страниц из списка бэкенда с ожидаемым количеством отзывов (AC-1)
MOCK_PAGES = [
    pytest.param(
        "https://otzovik.com/reviews/svetomaskirovka_far_sssr_as_122/",
        6,
        id="mock_1_svetomaskirovka_6_reviews",
    ),
    pytest.param(
        "https://otzovik.com/reviews/pnevmoballon_peredniy_volkswagen_touareg_nf/",
        2,
        id="mock_2_pnevmoballon_2_reviews",
    ),
    pytest.param(
        "https://otzovik.com/reviews/avtomobilnoe_zaryadnoe_ustroystvo_baseus/",
        9,
        id="mock_3_baseus_9_reviews",
    ),
    pytest.param(
        "https://otzovik.com/reviews/zaryadnoe_ustroystvo_goodyear_ch-4a/",
        6,
        id="mock_4_goodyear_6_reviews",
    ),
    pytest.param(
        "https://otzovik.com/reviews/zaryadnoe_ustroystvo_orion_dlya_6_12-voltovih_akkumulyatornih_batarey_vimpel-20/",
        8,
        id="mock_5_orion_vimpel_20_8_reviews",
    ),
]


# =====================================================================
# AC-1 & AC-3: ПОЗИТИВНЫЕ ТЕСТЫ НА 5 ЛОКАЛЬНЫХ HTML-МОКОВ И ПРОВЕРКА ПОЛЕЙ
# =====================================================================

@pytest.mark.parametrize("mock_url, expected_count", MOCK_PAGES)
def test_parser_local_html_success(api_client, base_url, auth_headers, mock_url, expected_count):
    """PARSER-P-1..5: Успешное чтение мокового HTML и проверка полей (название, оценка, тексты отзывов)."""
    response = api_client.get(
        f"{base_url}/parser/otzovik",
        params={"url": mock_url},
        headers=auth_headers,
        timeout=15,
    )
    assert response.status_code == 200, (
        f"Ожидали 200 для {mock_url}, получили {response.status_code}: {response.text}"
    )

    data = response.json()
    assert isinstance(data, dict), f"Ожидали JSON-объект карточки товара, получили: {type(data)}"

    # AC-3: Проверяем поля карточки товара (название, общая оценка, счётчик отзывов)
    assert isinstance(data.get("productName"), str) and len(data["productName"].strip()) > 0, (
        f"Отсутствует или пустое название товара productName: {data}"
    )
    assert data.get("rating") is not None and 1 <= float(data["rating"]) <= 5, (
        f"Некорректная оценка товара rating: {data.get('rating')}"
    )
    assert data.get("reviewsTotal") == expected_count, (
        f"Поле reviewsTotal={data.get('reviewsTotal')} не совпадает с ожидаемым {expected_count}"
    )

    # Проверяем массив отзывов и поля каждого отзыва
    reviews = data.get("reviews")
    assert isinstance(reviews, list), f"Поле reviews должно быть списком: {data}"
    assert len(reviews) == expected_count, (
        f"Для {mock_url} ожидали {expected_count} отзывов в массиве, получили {len(reviews)}"
    )

    for idx, review in enumerate(reviews):
        assert isinstance(review, dict), f"Отзыв #{idx} не является объектом: {review}"
        assert isinstance(review.get("reviewTeaser"), str) and len(review["reviewTeaser"].strip()) > 0, (
            f"В отзыве #{idx} отсутствует или пустой текст reviewTeaser: {review}"
        )
        assert "reviewPlus" in review and "reviewMinus" in review, (
            f"В отзыве #{idx} отсутствуют поля reviewPlus/reviewMinus: {review}"
        )


# =====================================================================
# AC-2: НЕГАТИВНЫЕ ТЕСТЫ (НЕСУЩЕСТВУЮЩИЙ ФАЙЛ / ПУСТОЙ URL)
# =====================================================================

def test_parser_non_existent_mock_file(api_client, base_url, auth_headers):
    """PARSER-N-1: Запрос несуществующего локального HTML-файла возвращает ошибку."""
    response = api_client.get(
        f"{base_url}/parser/otzovik",
        params={"url": "https://otzovik.com/reviews/non_existent_mock_product_999999/"},
        headers=auth_headers,
        timeout=10,
    )
    assert response.status_code in (400, 401, 404, 422), (
        f"Для несуществующего мока ожидали ошибку клиента (400/401/404), получили {response.status_code}: {response.text}"
    )


def test_parser_empty_url_param(api_client, base_url, auth_headers):
    """PARSER-N-2: Пустой параметр url отклоняется сервером."""
    response = api_client.get(
        f"{base_url}/parser/otzovik",
        params={"url": ""},
        headers=auth_headers,
        timeout=10,
    )
    assert response.status_code in (400, 401, 422), (
        f"Для пустого url ожидали ошибку валидации, получили {response.status_code}: {response.text}"
    )