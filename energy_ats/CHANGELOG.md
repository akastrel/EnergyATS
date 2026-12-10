# Changelog

## 1.4.2

Добавлено необязательное условие отсрочки Scheduled Exercise по внутренней двери гаража.

- Только при явном `binary_sensor.garage_door_inside = on` (дверь открыта) ordinary/forced пробный запуск откладывается без предельного срока. `off`, `unknown`, `unavailable` либо отсутствие датчика не мешают запуску при соблюдении прочих условий. Проверка повторяется до фактического REMOTE ON; новая попытка после отсрочки рассматривается в следующее суточное окно.
- Дверь является soft input исключительно Scheduled Exercise и не блокирует outage/manual ATS, переключение питания, продолжение/остановку уже работающего генератора.
- MAIN-сообщение об отсрочке указывает реальную причину: «семья дома и внутренняя дверь гаража открыта» для обычного запуска при двух условиях либо «внутренняя дверь гаража открыта» при одном условии/forced; отмена в STARTING использует ту же формулировку.
- С учётом review подтверждённое присутствие семьи (`home`/`on`) остаётся основанием отсрочки ordinary Exercise, а `unknown`/`unavailable` либо отсутствие presence entity теперь не откладывают запуск; повторная проверка перед REMOTE ON сохраняется.
- Предупреждение о forced Exercise возвращено к краткому первоначальному тексту без перечисления дополнительных датчиков или условий.
- Новые defaults запусков A/B разведены по времени: 14:00 / 15:00. Сохранённые в HA настройки add-on автоматически не перезаписываются — время следует проверить при обновлении.
- Regression tests: ordinary/forced/unknown door, изменение состояния перед start, HA snapshot, отдельные временные окна и end-to-end задержка.
- Версии приложения и add-on = `1.4.2`; persistent `schema_version` остаётся `3`.

---

## 1.4.1

Исправлены два воспроизведённых дефекта UPS Run, проявившихся во время повторных частичных аварий Grid.

- Корректный неизменившийся SoC больше не считается stale только потому, что Home Assistant давно не создавал новый `state_changed`. Стабильные 99% могут оставаться неизменными длительное время и не являются основанием для преждевременного запуска generator.
- Fail-safe запуск по плохим battery data сохраняется для действительно недоступного/`unknown`/`unavailable`, нечислового или выходящего за диапазон 0–100% SoC. Защита от бесконечного ожидания корректного, но потенциально замороженного значения остаётся через `generator_max_start_delay_hours`.
- Исправлена гонка после Target SoC: если Grid вернулась во время cooldown/stop, но ещё не прошла `grid_restore_stable_time`, завершение generator session больше не теряет обязанность восстановить сетевой ввод. После stable-delay дом автоматически возвращается на Grid.
- Добавлены regression tests ночного сценария: неизменившийся высокий SoC спустя более 5 минут не запускает generator; Grid, вернувшаяся во время post-cycle cooldown, подключается после stable-delay.
- Требования и пользовательская документация синхронизированы с фактической семантикой SoC/HA и post-cycle Grid restore.
- App и add-on version подняты до `1.4.1`; persistent `schema_version` остаётся `3`.

---

## 1.4.0

Упрощена политика UPS Run после реальных преждевременных повторных запусков генератора по оценочному TTG SmartShunt.

- Запуск генератора в UPS-only wait теперь определяется Start SoC или Max Start Delay, а также fail-safe проверкой достоверности SoC. TTG полностью исключён из управления АВР.
- Отсутствие, устаревание или низкое значение TTG, а также недоступность диагностического признака разряда не прерывают ожидание UPS. Проверки достоверности и свежести SoC сохранены; логический `ups_ready` больше не участвует в управлении АВР.
- Удалены настройка `generator_min_ttg_before_start`, HA-считывание TTG, сообщения и status attribute TTG. Старое сохранённое значение настройки игнорируется и удаляется при нормализации options; внешний сенсор Victron/HA не изменяется.
- Удалена дублирующая зависимость от `ups_ready` (производного от SoC > 10%) как при ожидании запуска, так и при автоматической остановке зарядного цикла; внешняя HA-сущность остаётся без изменений.
- Обновлены требования, документация, переводы и unit/integration тесты, включая ожидание после charge cycle, отсутствие перезапуска через 30 минут при достаточном свежем SoC и игнорирование `ups_ready=OFF/UNKNOWN`.

---

## 1.3.0

Крупный архитектурный рефакторинг runtime без намеренного изменения силовой policy АВР. Цель — вернуть `main.py` роль прозрачного composition root и сделать порядок принятия/исполнения решений явно читаемым и проверяемым.

- Нормальный control tick теперь имеет явный поток `observe -> decide -> plan -> execute -> publish/persist`.
- `GeneratorController` и `PowerTransferController` разделены на `observe()` и `plan()`: физический feedback применяется ровно один раз до Supervisor, новые hardware actions формируются только после системного решения. Прежний двойной mutating `step()` до/после Supervisor в application loop удалён; `step()` временно оставлен как compatibility wrapper для unit/external callers.
- Добавлен `runtime_observations.py`: построение узких observation DTO для Supervisor, Scheduled Exercise, UPS Run и Load Manager вынесено из `main.py` в чистые application-layer функции без state/policy.
- `StateStore` стал единственной persistence boundary: schema validation, core restore, локализованное soft restore, сборка общего snapshot, deduplication и атомарное сохранение больше не дублируются в `main.py`.
- `operator_status.py` стал единой read-only presentation boundary для `sensor.energy_ats_status`, `sensor.energy_ats_health`, runtime-log signature и weekly summary. Presentation не выполняет hardware I/O и не продвигает управляющие FSM.
- `main.py` оставляет process/HA lifecycle, sequencing, Supervisor/Recovery dispatch, выполнение hardware actions и delivery готовых operator projections; бизнес-арбитраж, persistence policy и formatting из него убраны.
- Сохранена fail-safe семантика restart/reconnect: observation gap разрывает доказательство физической непрерывности, core pending action остаётся Recovery trigger, а повреждение soft Load Manager / UPS Run state локализуется.
- Добавлены отдельные regression tests границы `observe -> plan`: observation сам не начинает новый запуск/transfer, а следующая hardware command появляется только в planning pass после intent.
- Тесты status/runtime-log переведены с private presentation-методов `main.py` на новую presentation boundary, чтобы архитектурная граница проверялась тестами, а не обходилась compatibility-кодом.
- `ARCHITECTURE_RU.md`, repository README и встроенный App README синхронизированы с новой runtime/persistence/presentation моделью; одновременно исправлено устаревшее описание weekly summary после 1.2.1.
- Финальный Python suite после рефакторинга и version sync: `398 passed`; production `addon-container-smoke` проходит.
- App и add-on version подняты до `1.3.0`; persistent `schema_version` остаётся `3`, migration не требуется.

---

## 1.2.1

Единая наблюдаемая история всех физических запусков генераторов и устранение параллельного учёта qualifying RUNNING в Scheduled Exercise.

- Добавлен общий monitor фактических запусков A/B: учитываются automatic, manual, exercise и external RUNNING с типом, временем начала/окончания, длительностью, результатом и причиной ошибки.
- Для каждого генератора сохраняются aggregate `total_starts` / `total_runtime_seconds` и bounded history последних 100 завершённых запусков. Полный history намеренно не публикуется в HA attributes, чтобы не раздувать Recorder.
- `sensor.energy_ats_status` получил компактные per-generator totals и данные последнего завершённого запуска.
- Первый уже-RUNNING snapshot после restart/reconnect не превращается в выдуманный historical start; неизвестное время до observation gap не добавляется к runtime. После gap непрерывность должна быть доказана заново.
- Qualifying run для Scheduled Exercise теперь определяется тем же владельцем физической RUNNING continuity, что и общая история. `ExerciseScheduler` больше не ведёт параллельные `_run_started_at/_run_faulted/_run_qualified`, а принимает только подтверждённый qualifying timestamp.
- Достаточно длинный fault-free run любого происхождения может переносить следующий Exercise due. После restart уже работающий generator должен заново доказать полный configured interval; это не создаёт фиктивную historical запись.
- Weekly summary при наличии истории показывает последний фактический запуск с доступной длительностью/типом/результатом; старый `last_qualifying_run` используется только как fallback.
- Добавлены unit/app/summary/qualification regression tests, включая fault-before-threshold и restart-baseline без выдуманного start/runtime.
- App и add-on version подняты до `1.2.1`; persistent `schema_version` остаётся `3`, `generator_runs` является обратно совместимым optional payload.

---

## 1.2.0

Пользовательский слой наблюдаемости АВР без изменения силовой policy: отдельный светофор состояния и регулярная сводка плановых проверок генераторов.

- Добавлен read-only `sensor.energy_ats_health` со состояниями `green / yellow / red`, кратким `summary` и списком текущих `reasons`. Health вычисляется только из уже существующих фактов Supervisor/Generator Controller/TPC/UPS Run/Load Manager и не является вторым policy layer.
- `green` означает полностью работоспособный автоматический резерв без причин для внимания; `yellow` — core АВР остаётся работоспособным, но есть конкретная локальная проблема/деградация; `red` — автоматическое безопасное резервирование сейчас нельзя считать работоспособным.
- Штатный полный Grid outage сам по себе не ухудшает health; `grid_input_state=partial` отображается как `yellow`. Fault одного разрешённого генератора при доступном втором — `yellow`; fault всех разрешённых генераторов, `RECOVERY_REQUIRED`, E-stop, неизвестные обязательные feedback, `armed=false` или отключённый automatic transfer — `red`.
- Раз в ISO-неделю после понедельника 09:00 по локальному времени Home Assistant в MAIN Logbook публикуется одна человекочитаемая сводка Scheduled Exercise: последний успешный qualifying run и следующая плановая дата каждого генератора с относительным сроком. Если App не работал в понедельник утром, сводка публикуется при первом последующем tick той же недели.
- Weekly summary использует существующие данные `ExerciseScheduler`; отдельного расписания/таймера запусков не добавлено. Ключ последней опубликованной недели сохраняется в optional `operator_status` persistent payload и предотвращает дубли после restart.
- Ежедневное объяснение отложенного due-запуска из-за присутствия/неизвестного presence остаётся существующей ответственностью Exercise Scheduler: не более одной пользовательской записи на календарное окно запуска в день.
- `sensor.energy_ats_status` и `sensor.energy_ats_health` используют один общий последовательный latest-wins REST publisher с retry и общей reconnect-семантикой; после restart/reconnect Home Assistant оба REST-created sensor создаются заново.
- README, встроенная Home Assistant Documentation и `ENTITIES_RU.md` синхронизированы с health/weekly summary; номера релизов в README/DOCS не добавляются.
- Добавлены unit и integration regression tests health-классификации, weekly formatting/deduplication, persistence через restart, общего REST publisher и восстановления status/health после reconnect.
- Финальный Python suite перед release housekeeping: `372 passed`; production `addon-container-smoke` проходит.
- App и add-on version подняты до `1.2.0`; persistent `schema_version` остаётся `3`, новое поле `operator_status` является optional и обратно совместимо внутри текущей schema.

---

## 1.1.0

Первый minor release после production-hardening: уточнён публичный HA-контракт входной сети и устранена ложная аварийная блокировка при потере отдельной фазы.

- Добавлен `sensor.grid_input_state` со значениями `normal / partial / lost`; `binary_sensor.grid_input_ready` остаётся совместимым признаком «вся сеть пригодна».
- Power Transfer Controller больше не использует качество внешней сети как доказательство положения сетевого контактора. Состояние `grid_input_ready=OFF + grid_input_state=partial + house_powered_by_grid=ON` является штатным и не приводит к Recovery.
- `partial` и `lost` проходят обычный `grid_failure_delay`; если сеть восстановилась раньше, генератор не запускается, если нет — начинается штатная outage-session.
- `grid_input_state` публикуется в атрибутах `sensor.energy_ats_status`; physical event journal различает частичную потерю фаз и полный blackout.
- Исправлен lifecycle `sensor.energy_ats_status`: после restart/reconnect Home Assistant REST-created entity публикуется заново даже при неизменившемся status.
- Некорректная конфигурация UPS Run теперь диагностируется сразу после запуска App с конкретной причиной; ошибка отключает только Delayed Start / Charge Cycling и не блокирует обычный запуск генератора.
- Синхронизированы `REQUIREMENTS_RU.md`, `PHYSICAL_POWER_TOPOLOGY_RU.md`, `ENTITIES_RU.md`, `SETTINGS_RU.md`, README и встроенная Home Assistant Documentation.
- Regression suite покрывает partial < delay, partial >= delay, complete loss, Grid-path interpretation, startup UPS validation и HA status recreation.
- Финальный Python suite: `358 passed`; production `addon-container-smoke` проходит.
- App и add-on version подняты до `1.1.0`; persistent `schema_version` остаётся `3`.

---

## 1.0.8

Production hardening по результатам повторного review версии 1.0.7. Новых пользовательских режимов и новых архитектурных слоёв не добавлено; исправлены шесть воспроизведённых дефектов R1–R6.

- **R1 / Recovery:** Recovery при всё ещё выбранной generator-ветви и исчезнувшем generator feedback использует тот же безопасный break/`DESELECT_GENERATOR`, что обычный transfer. Принятый Recovery Reset больше не может бесконечно ждать неподтверждённую физическую операцию: каждый шаг имеет конечный timeout и при отказе остаётся в `RECOVERY_REQUIRED`.
- **R2 / Grid continuity:** потеря наблюдения Home Assistant/reconnect разрывает доказанную непрерывность Grid. `grid_failure_delay` и `grid_restore_stable_time` после observation gap отсчитываются заново от валидных observations; wall-clock время внутри разрыва не считается доказательством стабильности.
- **R3 / Generator bus FIFO:** persisted owner/run-context больше не считается доказанной непрерывной FIFO-историей через restart/gap. Если после разрыва оба уже RUNNING и порядок их запуска нельзя наблюдаемо доказать, owner остаётся `UNKNOWN`; persisted данные используются только как совместимый journal payload/диагностика.
- **R4 / Status priority:** `RECOVERY_REQUIRED` имеет приоритет в основном пользовательском status над штатными локальными labels UPS Run/Exercise/Load Manager и больше не может отображаться как обычное «Питание от UPS».
- **R5 / Status delivery:** `sensor.energy_ats_status` переведён на один последовательный latest-wins publisher с retry. Старый медленный REST write больше не может завершиться после нового аварийного состояния и затереть его; при временной ошибке доставляется последнее актуальное desired state.
- **R6 / Load Manager:** frozen generator-power sample не считается восстановлением measurement stream. Recovery начинается только с новой revision/sample, затем обязательно проходит новый stabilization window; событие «восстановлено» публикуется только после успешного завершения этого окна, старые overload/admission timers не продолжаются.
- `REQUIREMENTS_RU.md` синхронизирован с R1–R6: устранено противоречие `REQ-BUS-06/07`, уточнены Grid observation continuity, Recovery deadlines, status priority/latest-wins и meter recovery; обновлены `TC-CORE-14`, `TC-LOAD-25`, добавлены `TC-CORE-26/27` и `TC-OBS-01/02`.
- Добавлен отдельный `tests/test_review_regressions_1_0_7.py` с человеко-читаемыми regression-сценариями R1–R6. Старые тесты, защищавшие небезопасную семантику persisted FIFO-owner и мгновенного meter recovery, скорректированы по требованиям.
- Финальный Python suite перед release housekeeping: `347 passed`; production `addon-container-smoke` также проходит.
- App и add-on version подняты до `1.0.8`; persistent `schema_version` остаётся `3`, формат persisted payload не расширялся.

---

## 1.0.7

Небольшие уточнения пользовательского состояния по результатам физических тестов M4, M5 и M6 без изменения силовой policy EnergyATS.

- Во время базового `grid_failure_delay` статус называется «Проверка отсутствия сети» вместо прежнего «Ожидание запуска генератора».
- После перехода UPS Run в `waiting_on_ups` App log и `sensor.energy_ats_status` показывают «Питание от UPS»; внутренний Supervisor phase остаётся `grid_failure_delay` для совместимости FSM.
- Сообщение о базовой задержке больше не обещает обязательный запуск резервного питания после её окончания: дальнейшее решение может принять Delayed Start.
- Сообщение Delayed Start понятнее объясняет, что АВР продолжает работу от батарей UPS до возвращения сети или снижения заряда до настроенного порога.
- Обе части M4 записаны как PASS: краткая потеря Grid не запустила генератор, а её краткое возвращение не начало преждевременный возврат дома на сеть.
- После фактического возврата питания дома на Grid подтверждение «Подтверждено: дом питается от основной сети» публикуется в основном пользовательском журнале; промежуточные подтверждения контакторов остаются только в полном App log.
- M5 записан как PASS с некритичным замечанием к отсутствовавшему в основном журнале подтверждению завершённого возврата на Grid.
- Пользовательская настройка максимальной работы от UPS задаётся в часах: `generator_max_start_delay_hours = 6`; старое значение `generator_max_start_delay` в секундах автоматически преобразуется при обновлении.
- Названия и пояснения всех настроек UPS Run изложены по-русски, без внутренних терминов реализации.
- В русских пользовательских сообщениях система называется «АВР», а значения SoC выводятся целыми процентами без лишнего `.0`.
- M4-B и M6 записаны как PASS. M6 физически подтвердил цепочку `Delayed Start -> Start SoC -> отказ PRIMARY -> fallback на SECONDARY`.
- Добавлен сквозной regression test отказа PRIMARY после запуска по SoC и успешного перехода на SECONDARY в той же UPS Run session.
- Перезапуск или временная недоступность Home Assistant теперь учитывается как один интервал: повторные reconnect/HTTP 502 не создают дублирующиеся аварии, уже существующий `RECOVERY_REQUIRED` не выдаётся за следствие потери HA, а после восстановления публикуется одна сводка с длительностью и числом попыток.
- Добавлены regression tests для `NORMAL`, стабильной работы от генератора, уже существующего Recovery и потери HA во время незавершённой операции Supervisor/TPC; Python suite: `338 passed`, `addon-container-smoke` проходит.
- App и add-on version подняты до `1.0.7`; persistent `schema_version` остаётся `3`, формат persisted state не менялся.

---

## 1.0.6

Исправления журнала по результатам физического теста M2 без изменения силовой policy EnergyATS.

- App log закреплён как полный последовательный журнал: в него попадают MAIN/DETAIL events, команды Generator Controller, Power Transfer и Load Manager, а также отправляемое предупреждение Scheduled Exercise.
- В основной Home Assistant Logbook публикуются только существенные MAIN events; искусственная привязка DETAIL к `sensor.energy_ats_activity_detail` удалена.
- Сообщения о managed RUNNING/STOP сформулированы естественнее: «Генератор Elemax запущен. Запуск управляется АВР.» и «Генератор Elemax остановлен.».
- Добавлен журнал результатов физического commissioning; M2 отмечен как успешно пройденный с некритичными замечаниями.
- Добавлены regression tests полноты App log и фильтрации HA Logbook.
- App и add-on version подняты до `1.0.6`; persistent `schema_version` остаётся `3`, формат persisted state не менялся.

---

## 1.0.5

Разделение пользовательского журнала на MAIN/DETAIL и cleanup событий без изменения силовой policy EnergyATS.

- Добавлен независимый `EventVisibility.MAIN/DETAIL`; severity (`info/warning/critical`) остаётся отдельным признаком.
- Home Assistant Logbook разделён на основной журнал существенных событий и подробный диагностический журнал.
- Scheduled Exercise сокращён в MAIN: промежуточные `due`, start window, warning delivery и duration-complete перенесены в DETAIL; фактический старт, defer/handoff и итог остаются MAIN.
- Устранён двойной MAIN при достижении Target SoC в UPS Run / Charge Cycling.
- Load Manager очищен от реализационного жаргона в пользовательских сообщениях; команды, thresholds, samples и технические причины остаются DETAIL, а в MAIN остаются подтверждённые существенные результаты и ошибки.
- Для Load Manager G1 называется «некритичные нагрузки 1-го этажа», G2 — «некритичные нагрузки цокольного этажа».
- Повтор одной и той же деградации Load Manager не создаёт повторный MAIN/notification; изменение технической причины остаётся в DETAIL.
- Добавлены regression tests MAIN/DETAIL routing, Exercise visibility, Target SoC deduplication и Load Manager messages/recovery.
- App и add-on version подняты до `1.0.5`; persistent `schema_version` остаётся `3`, формат persisted state не менялся.

---

## 1.0.4

Человеко-читаемый причинно-следственный журнал событий без изменения силовой policy EnergyATS.

- Добавлен централизованный каталог пользовательских сообщений со стабильными ключами: `user_messages.py` выбирает язык, русские формулировки вынесены в `user_messages_ru.py`. Это отделяет тексты Logbook/notification от FSM и создаёт основу для будущей локализации.
- Добавлен `PhysicalEventTracker`, который журналирует реально наблюдаемые изменения Grid, PowerPath/PowerSource, RUNNING/REMOTE обоих генераторов, generator bus owner, automatic transfer и Emergency Stop. Первый snapshot после start/reconnect задаёт baseline и не создаёт ложных событий.
- Внешний запуск/остановка генератора отличим от managed-запуска EnergyATS; команды и подтверждённые физические изменения больше не смешиваются в одну запись.
- Manual start/stop/reset, automatic outage start/fallback, return-to-Grid и Recovery получили пользовательские причинные сообщения без внутренних терминов FSM.
- UPS Run журналирует начало ожидания на UPS, запуск по SoC/TTG/max-delay, отказ от ожидания при недостоверной/критической батарее, начало automatic charge и достижение целевого уровня заряда.
- Scheduled Exercise журналирует due/start window, presence defer, forced-warning delivery, подтверждённый RUNNING, выдержанное время, SUCCESS/FAILED и handoff в Manual/Outage.
- Исправлена семантика `UPS_ONLY` в журнале: отдельно различаются работа UPS при ещё физически подключённом Grid path и подтверждённая изоляция основных вводов.
- Добавлены regression tests причинного журнала и message catalog; они проверяют последовательности trigger -> decision -> observed result и отсутствие технического жаргона в новых пользовательских сообщениях.
- README и Home Assistant Documentation синхронизированы с новым журналом.
- Финальный Python suite перед релизом: `314 passed`; production `addon-container-smoke` также проходит.
- App и add-on version подняты до `1.0.4`; persistent `schema_version` остаётся `3`, формат persisted state не менялся.

---

## 1.0.3

Runtime hardening после диагностического review 1.0.1 и исправлений F1–F5 в 1.0.2. Новых пользовательских режимов не добавлено.

- Recovery arbitration перенесён к заявленному владельцу системной логики — `EnergySupervisor`. Supervisor теперь решает, можно ли начинать reset, блокирует захват внешнего generator, задаёт порядок `Grid path -> owned generator stop -> complete` и возвращает явные `RecoveryDirective`; `main.py` только исполняет TPC/GC-действия.
- Сохранена прежняя безопасная семантика: если Grid path уже подтверждён в момент recovery request, reset не получает искусственный дополнительный tick и может сразу перейти к остановке owned generator либо завершению.
- Обычные Logbook/status/Load Manager notifications переведены в best-effort background publications и больше не ждут сетевой timeout внутри control tick. Незавершённые publication tasks отменяются перед reconnect/закрытием HA transport.
- Forced Scheduled Exercise warning намеренно остаётся синхронным: Scheduler подтверждает warning только после успешного ответа Home Assistant, так как доставка является safety prerequisite для forced start.
- Добавлены production-like runtime tests: реальный внешний `run()/reconnect` loop при потере HA во время transient operation, сохранение persisted Grid-restore obligation, независимые RUNNING/REMOTE/selector/house feedback, Supervisor-owned Recovery order/ownership и медленные publication calls.
- CI теперь не ограничивается pytest: отдельно собирается реальный Home Assistant add-on container. Внутри собранного production image smoke-test проходит настоящий `HomeAssistantClient` WebSocket/REST auth/subscribe/get_states/get_config/service/state flow и проверяет обработку App-команды/остановки.
- Финальный Python suite: `288 passed`; отдельный `addon-container-smoke` также проходит.
- App и add-on version подняты до `1.0.3`; persistent `schema_version` остаётся `3`, так как формат persisted state не менялся.

---

## 1.0.2

Исправления пяти воспроизведённых дефектов F1–F5, найденных независимым ревью EnergyATS 1.0.1, без нового архитектурного слоя.

- **F1:** manual stop во время продолжающегося outage сохраняет EnergyATS-owned обязанность вернуть Grid path после устойчивого восстановления сети; ownership переживает завершение generator session и restart App, но не распространяется на произвольный пользовательский `grid_power=OFF`.
- **F2:** stop fault/timeout managed generator после уже подтверждённого возврата дома на Grid переводит Supervisor в `RECOVERY_REQUIRED`; fallback SECONDARY для ошибки остановки после возврата Grid не запускается.
- **F3:** TPC при исчезновении generator voltage/feedback и всё ещё подтверждённом `generator_selected=ON` разрешает безопасный break `DESELECT_GENERATOR` с физическим подтверждением. Отсутствие напряжения не считается доказательством размыкания и не съедает допустимый start interval SECONDARY старым transfer timeout.
- **F4:** ordinary Scheduled Exercise повторно проверяет presence непосредственно до физического REMOTE ON; `home` и `unknown/unavailable` отменяют ещё не начатую попытку как `DEFERRED`. Forced Exercise сохраняет отдельные правила grace/warning.
- **F5:** Load Manager контролирует freshness потока generator-power samples и в `STABLE`; stale gap переводит только Load Manager в `DEGRADED`, разрывает overload/admission continuity и требует нового stabilization после восстановления samples.
- Добавлены отдельные regression tests F1–F5 с человеко-читаемым описанием проверяемого поведения. До production fixes они воспроизводили все находки: `6 failed, 276 passed`; после исправлений полный suite проходит.
- `REQUIREMENTS_RU.md` дополнен точной семантикой ownership Grid isolation, stop fault, generator-selector feedback, presence recheck и sample freshness; добавлены `TC-CORE-24`, `TC-CORE-25`, `TC-LOAD-25`.
- `USER_TESTS_RU.md` расширен: C4 теперь проверяет окончательный возврат Grid, включая restart между stop и restore; C7 оставляет реальной схеме подтверждение feedback/contactors для F3.
- App и add-on version подняты до `1.0.2`; persistent `schema_version` остаётся `3`, так как новое поле Supervisor обратно совместимо внутри существующего payload.

---

## 1.0.1

Терминологический cleanup UPS Run без изменения поведения EnergyATS.

- `outage_power_policy.py` и семейство `OutagePower*` полностью переименованы в `ups_run.py` и `UPSRun*`.
- `main.py`, unit/integration tests и internal state используют единое имя `UPS Run` / `ups_run`; старые runtime/test identifiers удалены.
- Persistent state key переименован в `ups_run`; `schema_version` поднят до `3`. Миграции schema 2 намеренно нет.
- `ARCHITECTURE_RU.md` синхронизирован с фактическим именем модуля.
- Версия App и add-on поднята до `1.0.1`.

---

## 1.0.0

Архитектурная стабилизация EnergyATS после Exercise, Load Manager и UPS Run / Charge Cycling. Версия 1.0.0 фиксирует единую модель верхнеуровневого поведения перед физическим commissioning.

- `EnergySupervisor` теперь является единственным центром системных решений: Manual, Grid outage, fallback, возврат Grid, Recovery и пересечения с Exercise/UPS Run разрешаются в одном месте. Дополнительный `PolicyCoordinator` не используется.
- `main.py` оставлен composition/I/O/dispatch слоем: Scheduler и UPS Run передают локальные факты/условия, Supervisor принимает решение, GC/TPC безопасно исполняют его, Load Manager управляет только G1/G2.
- `REQUIREMENTS_RU.md` переработан в цельную спецификацию с `REQ-BEH-*`, стабильными `TC-*` identifiers и traceability `requirement -> Supervisor branch -> automated / physical test`.
- Уже RUNNING исправный Exercise-generator при подтверждённом outage может быть принят той же outage-session без `REMOTE OFF -> cold start`; при manual reserve request тот же run может быть передан manual managed-session.
- Exercise -> Manual handoff фиксируется как нейтральный `INTERRUPTED_BY_MANUAL`, а не как технический failure; до явного handoff Scheduler сохраняет обязанность безопасной остановки своего auto-run.
- Manual stop при продолжающемся outage теперь явно переводит дом `Generator -> UPS_ONLY`, после подтверждённого снятия нагрузки штатно останавливает managed generator и подавляет automatic restart до восстановления Grid либо нового manual start.
- Stable Grid имеет приоритет над завершением automatic charge cycle; manual override снимает cycle ownership. Исправлена same-tick гонка, при которой уже отменённый пользователем cycle мог ошибочно создать новый post-cycle UPS wait.
- Recovery имеет абсолютный приоритет, но не оставляет автоматически запущенный Exercise без ответственного за будущий stop.
- `ARCHITECTURE_RU.md` синхронизирован с моделью: Exercise Scheduler, UPS Run и Load Manager являются специализированными подсистемами, а не конкурирующими верхнеуровневыми policy.
- Удалён устаревший отдельный `GENERATOR_EXERCISE_REQUIREMENTS_RU.md`; согласованные требования находятся в общей спецификации.
- Добавлены Supervisor/integration regression tests для конфликтов Exercise / Manual / Outage / UPS Run / Recovery и manual-stop/cycle boundary case.
- Обновлён набор физических испытаний для проверки новых handoff и `Generator -> UPS_ONLY` сценариев перед вводом 1.0.0 в эксплуатацию.

---

## 0.7.0

Добавлены Delayed Generator Start и Long Outage Charge Cycling по разделу 25 требований.

- Независимые разрешатели выключены по умолчанию; добавлены Start/Target SoC, минимальный TTG и максимальная задержка с переводами HA configuration на русский и английский.
- Ожидание на UPS заканчивается по любому порогу или при недостоверной/критической батарее. SoC и TTG проверяются независимо; TTG не используется при зарядке/поддержании. Возраст HA cache учитывается и после restart.
- Только cycle-owned автоматическая outage-сессия завершается по Target SoC: подтверждённое снятие нагрузки через TPC, штатный GC cooldown/stop, новый интервал UPS. Ручные и внешние сессии не захватываются.
- Ручной override сохраняется после restart; запрос во время остановки возобновляет штатный запуск без ложного fallback. Отказ остановки приводит к Recovery.
- Устойчивый возврат Grid имеет приоритет, включая ожидание между циклами. Краткое появление Grid не обнуляет максимальное время ожидания.
- Сохраняются время ожидания, cycle ownership и ручной override; top-level journal schema остаётся совместимой. Незавершённые аппаратные переходы требуют обычного Recovery.
- Расширен status sensor; добавлены сквозные сценарии 78–94 с краткими русскими описаниями и проверки гонок, отказов telemetry/feedback, Load Manager и safety blocks.
- Применены замечания к требованиям, исправлен устаревший список фаз Load Manager, обновлены руководство и физические проверки.

---

## 0.6.0

Добавлен отдельный Load Manager для управления некритичными нагрузками при питании дома от общей генераторной шины.

- Добавлены группы `G1 = switch.non_critical_loads_first_floor` и `G2 = switch.non_critical_loads_basement_floor`; восстановление выполняется `G1 -> G2`, overload `LOAD_SHEDDING` — `G2 -> G1`.
- Перед managed transfer Load Manager после прогрева генератора поочерёдно отключает доступные некритичные группы и только затем разрешает TPC подключить дом к generator bus.
- После transfer нагрузки возвращаются по одной с отдельным stabilization window и проверкой запаса относительно Nominal Power.
- Load Manager непрерывно контролирует generator power, а не только startup; sustained nominal overload и подтверждённое превышение Maximum Power вызывают поэтапный `LOAD_SHEDDING`.
- Generator meter, G1/G2 и паспортные power metadata являются soft dependencies: их отказ переводит только Load Manager в `DEGRADED` и не создаёт `RECOVERY_REQUIRED` основной ATS-логики.
- Добавлены per-generator numeric metadata `Nominal Power` / `Maximum Power`; фактические limits выбираются по текущему `GeneratorBusOwner`.
- Добавлен hysteresis/retry для повторного admission, persistence собственного `shed_by_energy_ats` ownership и восстановление только собственных отключений после подтверждённого возврата Grid.
- `sensor.energy_ats_status` дополнен фазой Load Manager, measured power, active limits, состоянием/ownership G1/G2, overload timers и retry state.
- Добавлены конфигурационные параметры Load Manager; функция по умолчанию выключена (`load_management_enabled = false`).
- Добавлены unit и app-level integration tests Load Manager, включая pre-transfer shedding, soft-dependency failures, continuous overload и Grid restore.
- Версия App и add-on поднята до `0.6.0`.

---

## 0.5.1

Исправления по результатам первого физического прогона `USER_TESTS_RU.md`.

- Default `grid_failure_delay` изменён с 5 до 60 секунд и синхронизирован между add-on manifest и runtime defaults.
- После отказа managed PRIMARY и аппаратного takeover внешним SECONDARY EnergyATS больше не пытается повторно запускать этот SECONDARY, если пользователь затем остановил его вручную; система переходит в `RECOVERY_REQUIRED`.
- Отсутствующий optional `input_boolean.generator_test_mode` трактуется как `OFF`; внешний запуск при отсутствующей Grid поэтому корректно классифицируется как `OUTAGE_RELATED` и участвует в cleanup после возврата Grid.
- Добавлены E2E regression tests для пользовательских сценариев M9 и M10.
- Версия App и add-on поднята до `0.5.1`.

---

## 0.5.0

Плановый автоматический пробный запуск генераторов после длительного простоя без изменения физической силовой топологии.

### Exercise Scheduler

- Добавлен отдельный `ExerciseScheduler`: maintenance-policy не смешивается с TPC и не дублирует Generator Controller.
- Generator A и B имеют независимые interval/start-time/run-duration/presence-grace настройки.
- Defaults после включения:
  - A: 30 дней, 15:00, 10 минут, grace 7 дней;
  - B: 45 дней, 15:00, 10 минут, grace 14 дней.
- Scheduled exercise по умолчанию выключен для обоих генераторов.
- Новый slot получает initial reference при первом наблюдении; первый exercise не запускается сразу после обновления.
- Любой достоверный непрерывный run достаточной длительности может стать qualifying run и перенести следующий due.
- Пропущенное дневное окно не создаёт произвольный catch-up запуск.

### Presence / forced exercise

- Presence читается из конфигурируемого `family_presence_entity` (default `group.family`).
- До forced-date обычный exercise запускается только при подтверждённом отсутствии семьи; `unknown/unavailable` приводит к `DEFERRED`.
- Presence является мягким Scheduler-input и не блокирует запуск/работу основной ATS-логики.
- После configured grace presence перестаёт блокировать test, но все остальные safety-preconditions сохраняются.
- Forced exercise требует реально доставленного предупреждения не менее чем за 60 минут; пропущенное warning-window не создаёт неожиданного forced catch-up.

### Lifecycle / ownership

- Exercise запускает и останавливает двигатель только через существующий GC; DKG116 по-прежнему отвечает за crank retries.
- Дом при штатном exercise остаётся на Grid; TPC не переключает нагрузку на generator bus.
- Maintenance-test не имеет fallback на второй генератор.
- Scheduler-owned RUNNING классифицируется существующим run-context `TEST_RUN` без зависимости от внешнего `input_boolean.generator_test_mode`.
- Результаты: `SUCCESS`, `FAILED`, `DEFERRED`, `INTERRUPTED_BY_OUTAGE`.
- Автоматически запущенный двигатель сохраняет явного policy-owner до подтверждённой остановки либо явного handoff.
- При реальной потере Grid уже работающий подходящий exercise-generator может быть принят обычной outage-сессией без `REMOTE OFF -> cold start PRIMARY`.
- Если handoff не состоялся, Scheduler сохраняет обязанность штатно остановить собственный generator.
- Restart сохраняет active attempt, исходный run timer и stop ownership; повторный REMOTE START не выдаётся.
- GC после restart scheduler-owned unloaded generator консервативно восстанавливает рабочее положение choke, не угадывая потерянную transient phase.

### Persistence / UI / notifications

- Top-level journal остаётся schema 2 и дополняется `exercise_scheduler`; старый 0.4 journal без scheduler-state безопасно получает новый Scheduler state.
- В journal сохраняются scheduler references, due/grace/warning state, active attempt и ограниченная history результатов.
- `sensor.energy_ats_status` дополнен per-generator exercise attributes и active exercise timer.
- FAILED создаёт critical event/notification с фактическим именем generator; SUCCESS достаточно журналируется.
- Время расписания интерпретируется в timezone Home Assistant.

### Tests

- Добавлены чистые unit/scenario tests Scheduler-а, Supervisor handoff, TEST_RUN/bus classification, presence/notification/timezone и end-to-end execution через fake Home Assistant.
- Проверены due/grace/forced warning, missed windows, safety blockers, independent A/B schedules, no-fallback, qualifying history, restart ownership, outage handoff и штатная остановка без переключения дома с Grid.

---

## 0.4.0

Полная переработка EnergyATS вокруг фактической физической топологии.

### Физическая модель

- Удалён виртуальный силовой `Battery path`; автономная работа MAP представляется как `UPS_ONLY`.
- Общая генераторная шина отделена от состояния двигателей A/B.
- Одновременный RUNNING A и B является штатным режимом.
- Добавлен `GeneratorBusTracker`, восстанавливающий аппаратный FIFO-owner по истории RUNNING.
- При остановке текущего owner и продолжающем RUNNING второго генератора owner автоматически переходит ко второму без команды EnergyATS.
- При недостаточной истории owner остаётся `UNKNOWN`; угадывание запрещено.

### Контекст запусков

Для каждого непрерывного RUNNING используется минимальная модель:

- `NONE`;
- `OUTAGE_RELATED`;
- `TEST_RUN`;
- `OTHER`;
- `UNKNOWN`.

После стабильного восстановления Grid EnergyATS сначала возвращает дом на Grid и только затем разрешает остановку всех известных `OUTAGE_RELATED` генераторов. `TEST_RUN`, `OTHER` и `UNKNOWN` этим правилом не останавливаются.

### Управление

- A/B остаются стабильными внутренними аппаратными слотами; UI/log используют фактические имена и модели из HA.
- Реализован единственный managed fallback `PRIMARY -> SECONDARY` без ping-pong.
- Уже работающий SECONDARY не захватывается в managed ownership при отказе PRIMARY.
- Power Transfer Controller управляет только основной парой Grid / общей Generator bus и не знает о A/B owner.
- Силовые переходы выполняются break-before-make с подтверждением каждого шага.
- Generator Controller отвечает только за жизненный цикл одного двигателя; локальная ошибка фиксируется `FAULT`, а системный recovery остаётся ответственностью Supervisor.
- Удалены исторические compatibility aliases и производные Supervisor phases, дублировавшие состояние GC/TPC/GeneratorBusTracker.

### Safety / recovery

- Неизвестное обязательное физическое состояние блокирует активные команды.
- E-stop имеет высший приоритет.
- Внешний генератор не становится managed автоматически.
- Recovery возвращает силовую схему к Grid path и не захватывает внешний генератор.
- Локальный GC fault снимается только у физически остановленного двигателя (`RUNNING=OFF`, `REMOTE=OFF`).

### Runtime / persistence / UI

- App version: `0.4.0`.
- Persistent journal использует top-level `schema_version = 2`.
- Миграция ошибочной внутренней модели 0.3.x намеренно не выполняется.
- `sensor.energy_ats_status` показывает фактический source, phase, bus owner, managed generator, run-context, PRIMARY, fallback и оставшееся время.
- Пользовательские состояния используют `UPS_ONLY` / `NO_POWER`, а не старые Battery-path термины.

### Tests / documentation

- `PHYSICAL_POWER_TOPOLOGY_RU.md` выделен как source of truth по физической электроустановке.
- `REQUIREMENTS_RU.md` полностью отделён от физического описания и задаёт policy EnergyATS.
- Unit и end-to-end suites переписаны под модель 0.4; старые тесты ошибочной модели не поддерживаются ради обратной совместимости.
- Документация repository, App и HA-контракт синхронизированы с 0.4.

---

## 0.3.x — историческая ветка

0.3.x была последовательностью ранних итераций EnergyATS, на которых появились App, GC/TPC/Supervisor, HA-команды, status sensor, persistence, Logbook и первые сценарные тесты.

Часть её внутренних абстракций (`Battery path`, запрет dual RUNNING, прежние transient phases и compatibility-механизмы) впоследствии оказалась несоответствующей реальной электрической схеме. Поэтому 0.4 является не совместимым продолжением этой внутренней модели, а её намеренной заменой.

Подробная история отдельных 0.3.x изменений остаётся доступна в Git history и релизных коммитах repository; runtime 0.4 не содержит compatibility-кода для этих моделей.