# Источники презентации

Срез репозитория: f85171d6f3d465e5ac5178f22548f6b5d73ab03b, 15 декабря 2026

[Требования курса](https://github.com/AlgazinovAleksandr/LLM-Agents-Course/blob/main/GROUP_PROJECT.md): формат свободный, 10 минут выступления и 8 минут вопросов, выступает каждый участник. Не требуется перечислять соблюдение критериев на слайдах.

## Слайды 1–2

Идея, интерфейс и границы текущей сборки

- [README.md](https://github.com/asastyy/smart-grocery-agents/blob/f85171d6f3d465e5ac5178f22548f6b5d73ab03b/README.md)
- [docs/UI_ACCEPTANCE_2026-12-15.md](https://github.com/asastyy/smart-grocery-agents/blob/f85171d6f3d465e5ac5178f22548f6b5d73ab03b/docs/UI_ACCEPTANCE_2026-12-15.md)

## Аналоги на слайде 2

- [ВкусВилл об инструментах MCP](https://habr.com/ru/companies/vkusvill/articles/981866/)
- [Food.ru о редактировании списка покупок](https://food.ru/articles/12705-zachem-nuzhen-spisok-pokupok-v-prilozhenii)
- [Samsung Food о планировании меню](https://support.samsungfood.com/hc/en-us/articles/35369657798548-Getting-Started-with-Meal-Planner)

## Слайд 3

[Гостевой расчет](../../src/smart_grocery/guest_basket.py), [каталожные данные и запасы](../../data/demo/retail_scenarios.json), [проверка пересчета](../../tests/test_ui_redesign.py). На снимке от 18 декабря 2026 года сахара хватает дома. Стоимость трех упаковок составляет 90 + 383 + 236 = 709 руб. Из бюджета 750 руб. остается 41 руб.


Датированная оценка 854 руб., две порции, учебные остатки

- [docs/ROLE3_DEMO_RECORDING.md](https://github.com/asastyy/smart-grocery-agents/blob/f85171d6f3d465e5ac5178f22548f6b5d73ab03b/docs/ROLE3_DEMO_RECORDING.md)
- [fixtures/retail/browser_export_2026-12-14.csv](https://github.com/asastyy/smart-grocery-agents/blob/f85171d6f3d465e5ac5178f22548f6b5d73ab03b/fixtures/retail/browser_export_2026-12-14.csv)

## Слайды 4, 13–14

Две роли, Python-проверки и ограниченный цикл

- [docs/ARCHITECTURE.md](https://github.com/asastyy/smart-grocery-agents/blob/f85171d6f3d465e5ac5178f22548f6b5d73ab03b/docs/ARCHITECTURE.md)
- [src/smart_grocery/workflow/foodcom.py](https://github.com/asastyy/smart-grocery-agents/blob/f85171d6f3d465e5ac5178f22548f6b5d73ab03b/src/smart_grocery/workflow/foodcom.py)

## Слайды 5

13 сценариев на каждый режим; API 17 + 9

- [docs/PLANNER_HANDOFF.md](https://github.com/asastyy/smart-grocery-agents/blob/f85171d6f3d465e5ac5178f22548f6b5d73ab03b/docs/PLANNER_HANDOFF.md)
- [fixtures/evaluation/planner/planner_comparison_final.json.gz](https://github.com/asastyy/smart-grocery-agents/blob/f85171d6f3d465e5ac5178f22548f6b5d73ab03b/fixtures/evaluation/planner/planner_comparison_final.json.gz)
- [fixtures/evaluation/planner/manifest.json](https://github.com/asastyy/smart-grocery-agents/blob/f85171d6f3d465e5ac5178f22548f6b5d73ab03b/fixtures/evaluation/planner/manifest.json)

## Слайды 6

Постоянное хранение, восстановление и однократное списание

- [docs/DEMO_CHECKLIST.md](https://github.com/asastyy/smart-grocery-agents/blob/f85171d6f3d465e5ac5178f22548f6b5d73ab03b/docs/DEMO_CHECKLIST.md)

## Слайды 7

676 локальных тестов, 77 проверок приемки, ширины 1440/390

- [docs/UI_ACCEPTANCE_2026-12-15.md](https://github.com/asastyy/smart-grocery-agents/blob/f85171d6f3d465e5ac5178f22548f6b5d73ab03b/docs/UI_ACCEPTANCE_2026-12-15.md)
- [fixtures/integration/ui_redesign_acceptance_2026-12-15.json](https://github.com/asastyy/smart-grocery-agents/blob/f85171d6f3d465e5ac5178f22548f6b5d73ab03b/fixtures/integration/ui_redesign_acceptance_2026-12-15.json)

## Слайды 8

Поиск и отдельная выборка 50 рецептов

- [README.md](https://github.com/asastyy/smart-grocery-agents/blob/f85171d6f3d465e5ac5178f22548f6b5d73ab03b/README.md)
- [docs/REVIEWED_RECIPES.md](https://github.com/asastyy/smart-grocery-agents/blob/f85171d6f3d465e5ac5178f22548f6b5d73ab03b/docs/REVIEWED_RECIPES.md)

## Слайды 9

Явные требования 11/50, ВкусВилл и подготовленный адаптер Лавки

- [docs/PRODUCT_REQUIREMENTS.md](https://github.com/asastyy/smart-grocery-agents/blob/f85171d6f3d465e5ac5178f22548f6b5d73ab03b/docs/PRODUCT_REQUIREMENTS.md)
- [docs/LAVKA_INTEGRATION.md](https://github.com/asastyy/smart-grocery-agents/blob/f85171d6f3d465e5ac5178f22548f6b5d73ab03b/docs/LAVKA_INTEGRATION.md)

## Слайды 10

Независимый исходный результат и повтор на известных парах

- [docs/MATCHING_REVIEW_21_RESULTS.md](https://github.com/asastyy/smart-grocery-agents/blob/f85171d6f3d465e5ac5178f22548f6b5d73ab03b/docs/MATCHING_REVIEW_21_RESULTS.md)
- [fixtures/evaluation/matching_blind_21_before_changes_2026-12-14.json](https://github.com/asastyy/smart-grocery-agents/blob/f85171d6f3d465e5ac5178f22548f6b5d73ab03b/fixtures/evaluation/matching_blind_21_before_changes_2026-12-14.json)
- [fixtures/evaluation/matching_blind_21_development_after_2026-12-14.json](https://github.com/asastyy/smart-grocery-agents/blob/f85171d6f3d465e5ac5178f22548f6b5d73ab03b/fixtures/evaluation/matching_blind_21_development_after_2026-12-14.json)

## Слайд 11

18 декабря 2026 года. [Результаты сравнения](experiment18/scores.json), [решения по 21 паре](experiment18/pairs.csv), [расчет числа вызовов](experiment18/routing.json). Версия проекта [f6a5911](https://github.com/asastyy/smart-grocery-agents/tree/f6a5911283dac70f9b30abc27e325663062f76c1).

Сравниваются правила и вариант hybrid. В нем Gemini уточняет спорное решение только при единогласии трех ответов. Правила находят 6/9, смешанный вариант 8/9. Разница равна 2/9, или 22,2 процентного пункта. Точность среди принятых составляет 6/8 и 8/10. Оценка по записям 13 сценариев касается только планировщика и критика, без дополнительных экспериментов с товарами. Разница равна 19/26, или 73,1%. Предлагаемая схема отличается от работающей версии.

## Слайд 12

Ограничения и предлагаемый следующий этап

- [docs/ROLE3_RELEASE_HANDOFF.md](https://github.com/asastyy/smart-grocery-agents/blob/f85171d6f3d465e5ac5178f22548f6b5d73ab03b/docs/ROLE3_RELEASE_HANDOFF.md)
- [docs/PRODUCT_REQUIREMENTS.md](https://github.com/asastyy/smart-grocery-agents/blob/f85171d6f3d465e5ac5178f22548f6b5d73ab03b/docs/PRODUCT_REQUIREMENTS.md)

## Изображения

assets/ui-menu.png и assets/ui-cooking.png — неизмененные копии docs/assets/ui-final-dec15/02-menu-desktop.png и 03-cooking-desktop.png. Обрезка задается только параметрами includegraphics в LaTeX. Это изолированный учебный профиль, а не реальный пользовательский набор данных.

## Границы выводов

676 — локальный прогон текущей сборки, не заявленный новый прогон в Docker. 77 — отдельная приемка данных и покупок, не число пользователей. 854 руб. — оценка по датированному каталогу и учебным остаткам, не подтвержденная покупка. 522798 записей — полный каталог, который собирается отдельно, а не столько полностью проверенных рецептов. Столбец «после» по 21 паре — доработка на известных данных, не новая независимая оценка. Лавка подготовлена без входа; успешный живой поиск не подтвержден. Внешняя ссылка и серверный вызов модели на дату среза не заявлены выполненными. Будущие функции не представлены как готовые.