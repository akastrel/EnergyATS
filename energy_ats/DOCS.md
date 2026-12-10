# Energy ATS — руководство пользователя

Эта страница показывается во вкладке **Documentation** установленного Home Assistant App. Здесь собрана практическая информация для эксплуатации. Нормативное поведение системы задаёт `docs/REQUIREMENTS_RU.md` в repository.

## 1. Что делает App

EnergyATS управляет резервным электроснабжением дома с двумя генераторами и общей generator bus.

Основные сценарии:

- автоматический запуск резерва после потери Grid;
- ручной переход на generator и обратно;
- один fallback `PRIMARY -> SECONDARY`;
- безопасный Grid / Generator transfer с подтверждением каждого шага;
- работа только от критической UPS-линии (`UPS_ONLY`);
- UPS Run для длительных отключений;
- Scheduled Exercise для периодических пробных запусков и еженедельная сводка их расписания;
- Load Manager для двух некритичных групп;
- Recovery после неоднозначной или незавершённой физической операции;
- причинно-следственный журнал ключевых решений и физических подтверждений;
- отдельный пользовательский светофор состояния АВР.

## 2. Важные особенности физической схемы

- отдельного управляемого Battery contactor нет;
- MAP самостоятельно переводит UPS-линию на АКБ;
- A и B могут одновременно быть RUNNING;
- общей generator bus физически владеет только один generator благодаря аппаратной блокировке;
- `RUNNING`, `REMOTE`, selector command и feedback — разные сигналы;
- качество Grid (`normal / partial / lost`) и положение сетевого контактора — разные физические факты;
- EnergyATS не угадывает неизвестный bus owner;
- внешний RUNNING generator не становится managed автоматически.

### 2.1. Состояние трёхфазной Grid

EnergyATS использует два связанных, но разных сигнала:

```text
binary_sensor.grid_input_ready
sensor.grid_input_state
```

`grid_input_ready = ON` означает, что вся сеть пригодна. `grid_input_state` уточняет физическую ситуацию:

```text
normal  — все три фазы пригодны
partial — одна или две фазы отсутствуют либо отключены защитой
lost    — пригодных фаз не осталось
```

При `partial` АВР не считает силовую топологию неисправной: сетевой контактор может оставаться подтверждённо включённым, пока часть дома питается от оставшихся фаз. И `partial`, и `lost` проходят обычную выдержку `grid_failure_delay`; восстановление в `normal` до её окончания отменяет автоматический запуск.

## 3. Первый запуск

Для первого запуска используйте:

```yaml
armed: false
```

Проверьте в Home Assistant и `sensor.energy_ats_status`:

- Grid определяется правильно;
- `sensor.grid_input_state` показывает `normal`, `partial` или `lost` согласно фактическому состоянию фаз;
- оба generator names/models корректны;
- `select.primary_generator` указывает нужный generator;
- оба RUNNING/REMOTE отображаются правильно;
- `bus_owner = none`, если оба generator остановлены;
- нет `RECOVERY_REQUIRED` без причины;
- optional functions остаются выключенными, если вы ещё не готовы их тестировать.

В режиме `armed: false` `sensor.energy_ats_health` закономерно показывает `red`: аппаратные команды запрещены и автоматическое резервирование нельзя считать работоспособным. Это не означает физическую неисправность установки.

Только после этого переходите к:

```yaml
armed: true
```

и выполняйте физические commissioning-тесты.

## 4. Основные настройки

```text
armed
tick_seconds
log_level
grid_failure_delay
grid_restore_stable_time
transfer_confirmation_timeout
generator_a_enabled
generator_b_enabled
```

PRIMARY выбирается не по A/B-параметру App, а через:

```text
select.primary_generator
```

`generator_a_enabled` / `generator_b_enabled` позволяют временно исключить конкретный physical slot из новых managed sessions.

## 5. Ручные команды

Через `hassio.app_stdin` App принимает:

```text
start_generator
stop_generator
reset
```

### `start_generator`

Начинает manual managed session. Если уже идёт подходящий RUNNING Scheduled Exercise и безопасный handoff однозначен, EnergyATS может использовать этот же generator без stop/cold-start.

### `stop_generator`

Безопасно завершает managed session. Сначала снимается нагрузка дома, затем выполняются cooldown и REMOTE OFF.

Если Grid отсутствует, manual stop переводит дом в `UPS_ONLY` и подавляет автоматический повторный запуск. Если Grid path перед этим был изолирован самим EnergyATS, обязанность восстановить его после устойчивого возврата Grid сохраняется даже через restart App.

### `reset`

Запускает Recovery. Это не «стереть ошибку».

Recovery проверяет E-stop, физические feedback и внешний RUNNING. Supervisor задаёт порядок:

```text
Grid path
  -> остановка только тех generator, которыми EnergyATS имеет право управлять
  -> завершение Recovery
```

Внешний generator автоматически не захватывается.

## 6. UPS Run

UPS Run — стратегия длительного outage. Она состоит из двух независимых функций.

### Delayed Start

```text
delayed_generator_start_enabled = false
```

После обычного `grid_failure_delay` EnergyATS может продолжать `UPS_ONLY`, если батарея пригодна для ожидания.

Generator требуется, если выполняется хотя бы одно условие:

```text
SoC <= generator_start_soc
OR UPS wait >= generator_max_start_delay_hours
```

Defaults:

```text
generator_start_soc = 40 %
generator_max_start_delay_hours = 6 h
```

### Charge Cycling

```text
generator_charge_cycle_enabled = false
```

Для автоматической cycle-owned outage session generator может быть остановлен после:

```text
SoC >= generator_target_charge_soc
```

Default:

```text
generator_target_charge_soc = 80 %
```

После Target SoC порядок такой:

```text
Generator supply
  -> подтверждённый переход дома в UPS_ONLY
  -> cooldown
  -> generator OFF
  -> новый UPS wait
```

Manual request отменяет automatic Target stop для текущей session. Stable Grid имеет приоритет и возвращает дом сразу по обычному Generator -> Grid сценарию.

### Battery inputs

```text
sensor.ups_battery_charge_level_soc
```

Это soft dependencies core ATS. `binary_sensor.ups_running_on_battery` используется только для диагностики и не блокирует ожидание. Если UPS Run выключен, батарейные данные не влияют на обычный ATS.

Если UPS Run включён, недоступный или некорректный SoC прекращает ожидание и вызывает обычный безопасный generator start. Стабильное неизменившееся значение SoC само по себе не считается устаревшим: Home Assistant может не менять state, пока значение не меняется. Максимальное ожидание всё равно ограничено `generator_max_start_delay_hours`. Внешний `binary_sensor.ups_ready` (логический порог SoC 10%) не участвует в управлении АВР.

## 7. Scheduled Exercise

Scheduled Exercise настраивается отдельно для A и B и по умолчанию выключен.

Defaults:

```text
A: interval=30 дней, start=14:00, run=10 мин, grace=7 дней
B: interval=45 дней, start=15:00, run=10 мин, grace=14 дней
family_presence_entity=group.family
```

Ordinary Exercise:

- требует Grid и устойчивого Grid path;
- не переводит дом на generator bus;
- до forced date откладывается только при подтверждённом присутствии семьи;
- повторно проверяет presence непосредственно перед REMOTE ON;
- при `home`/`on` откладывается как `DEFERRED`; при `unknown`/`unavailable` или отсутствии presence entity не откладывается;
- не имеет fallback на второй generator.

После grace presence больше не блокирует forced run, но safety checks сохраняются. Forced run разрешён только после заранее **успешно доставленного** warning.

**Внутренняя дверь гаража:** `binary_sensor.garage_door_inside = on` означает открыта. **Только при `on`** ordinary или forced Scheduled Exercise откладывается без ограничения срока; `off`, `unknown`, `unavailable` и отсутствие сущности не являются блокирующим условием. Это дополнительное необязательное условие отсрочки, повторно проверяемое перед физическим запуском. Закрытие двери даёт шанс в следующее суточное окно, но не запускает двигатель немедленно. На аварийное/ручное резервное питание датчик не влияет. Сохранённое пользователем время A/B требуется корректировать вручную — новые defaults не перезаписывают add-on options.

Если due-запуск отложен, пользовательская запись создаётся один раз на суточное окно запуска. Причина указывается по фактическим условиям, например:

- Семья дома **и** дверь открыта (обычный запуск): «Пробный запуск генератора Elemax отложен: семья дома и внутренняя дверь гаража открыта».
- Дверь открыта, но семья отсутствует, её присутствие неизвестно или запуск принудительный после grace: «Пробный запуск генератора Elemax отложен: внутренняя дверь гаража открыта».

Если открыта только дверь, сообщение не должно ошибочно утверждать, что семья дома. При недоступном датчике двери отсрочки из-за него нет. Аналогично неизвестное присутствие семьи не является причиной отсрочки; только подтверждённое `home`/`on` блокирует обычный запуск. На следующий день Scheduler повторно проверяет условия в настроенное время.

### Еженедельная сводка пробных запусков

Раз в ISO-неделю после понедельника 09:00 по локальному времени Home Assistant в MAIN Logbook появляется одна запись вида:

> Плановые проверки генераторов. Elemax: последний успешный запуск — 5 сентября; следующий пробный запуск — 5 октября (через 6 дней). Вепрь: последний успешный запуск — 2 сентября; следующий пробный запуск — 8 октября (через 9 дней).

Сводка использует те же `last_qualifying_run` и `next_due`, которые уже рассчитывает `ExerciseScheduler`; отдельного расписания для сообщения нет. Если App не работал в понедельник утром, сообщение публикуется при первом последующем tick текущей недели. Ключ последней опубликованной ISO-недели сохраняется в persistent state, поэтому restart не создаёт дубль.

Если automatic Exercise для конкретного генератора выключен, сводка прямо сообщает об этом. Просроченный due показывается как «просрочен на …».

Если во время RUNNING Exercise появляется manual request или реальный outage, EnergyATS может явно передать этот же generator соответствующей managed session. До подтверждённого handoff Scheduler остаётся ответственным за stop.

## 8. Load Manager

Load Manager выключен по умолчанию:

```text
load_management_enabled = false
```

Он управляет только:

```text
G1 = switch.non_critical_loads_first_floor
G2 = switch.non_critical_loads_basement_floor
```

При включении:

1. после готовности generator, но до transfer, отключает доступные G1/G2;
2. после generator transfer измеряет base load;
3. возвращает группы по одной `G1 -> G2` при достаточном запасе;
4. непрерывно контролирует generator power;
5. при overload снимает `G2 -> G1`;
6. после Grid возвращает только те группы, которые отключил сам.

Defaults:

```text
load_measurement_stabilization_time = 10 s
load_restore_margin_percent = 15 %
nominal_overload_time = 20 s
maximum_overload_confirmation_time = 4 s
load_restore_retry_interval = 300 s
```

Soft dependencies:

```text
sensor.generator_a_nominal_power
sensor.generator_a_maximum_power
sensor.generator_b_nominal_power
sensor.generator_b_maximum_power
binary_sensor.generator_meter_status
sensor.generator_power
switch.non_critical_loads_first_floor
switch.non_critical_loads_basement_floor
```

Потеря meter или load entity переводит только Load Manager в `DEGRADED`; core ATS продолжает работу. Stale power stream также считается потерей достоверного measurement и требует нового stabilization после восстановления.

## 9. Status и Health

EnergyATS публикует два read-only sensor:

```text
sensor.energy_ats_status
sensor.energy_ats_health
```

### `sensor.energy_ats_status`

Наиболее полезные поля:

```text
source
grid_input_state
phase
generator
generator_model
generator_slot
managed_generator
bus_owner
primary_generator
session_reason
fallback_used
remaining_seconds
armed
```

Дополнительно status содержит:

- run-context A/B;
- Exercise due/history/active/result;
- UPS Run battery/wait/cycle state;
- Load Manager phase/reason/power/limits/G1/G2 ownership.

### `sensor.energy_ats_health`

Это пользовательский светофор, который не повторяет подробную FSM, а сводит уже известные факты к вопросу «нужно ли сейчас вмешательство?»:

```text
green   — всё в порядке
yellow  — АВР работает, но требуется внимание
red     — АВР неработоспособен как автоматический резерв
```

Примеры `yellow`: один разрешённый generator имеет fault, второй остаётся доступен; Grid находится в `partial`; UPS Run или Load Manager локально `DEGRADED`.

Примеры `red`: `armed=false`, автоматический transfer отключён, Emergency Stop активен/неизвестен, обязательные feedback неизвестны, Supervisor находится в `RECOVERY_REQUIRED`, невозможно определить owner работающей generator bus либо все разрешённые генераторы находятся в fault.

Обычный полный Grid outage не является неисправностью АВР. Если резервирование работает штатно, сам факт `lost` не переводит health в `yellow/red`.

Атрибуты health:

```text
level
summary
reasons
icon
```

`reasons` содержит конкретные причины текущего `yellow/red`, а не отдельную историю ошибок. Поэтому одна и та же неисправность не ведётся параллельно в нескольких состояниях.

Оба sensor — только диагностика. Управляющая логика не использует их как input.

## 10. Logbook и notifications

Logbook строится как причинно-следственный журнал. Для ключевых сценариев события разделены на четыре типа:

```text
trigger / физическое изменение
  -> принятое решение
  -> аппаратное действие
  -> подтверждённый feedback / результат
```

Например, потеря Grid, начало ожидания на UPS, достижение порога SoC, старт генератора, изменение RUNNING/REMOTE, выбор generator bus, возврат Grid и завершение сессии журналируются раздельно. Это позволяет понять не только «что переключилось», но и почему EnergyATS сделал именно это.

Физически наблюдаемые изменения фиксируются только при реальном изменении state. Первый snapshot после start или reconnect задаёт baseline и намеренно не создаёт ложный поток событий. Внешний запуск генератора отличается от запуска, которым управляет EnergyATS.

Новые причинные пользовательские формулировки адресуются стабильными message keys; русский текст находится в `app/user_messages_ru.py`. Благодаря этому текст можно локализовать без изменения FSM и safety policy.

Полную последовательность событий следует смотреть в App log: туда попадают MAIN/DETAIL events, команды Generator Controller, Power Transfer и Load Manager, а также отправляемые пользовательские сообщения. Основной поток Home Assistant Logbook намеренно содержит только существенные MAIN events; отдельная DETAIL-сущность не используется.

Critical events используют `script.notify_critical`. Обычные status/health/Logbook/user publications выполняются best-effort и не должны задерживать control tick из-за сетевого timeout. `sensor.energy_ats_status` и `sensor.energy_ats_health` используют один общий последовательный latest-wins publisher с retry; после reconnect оба REST-created sensor публикуются заново.

Исключение — warning перед forced Scheduled Exercise: Scheduler считает его доставленным только после успешного ответа Home Assistant.

## 11. Restart и reconnect

EnergyATS сохраняет состояние, необходимое для безопасного restart:

- managed session;
- GeneratorBusTracker;
- Scheduled Exercise;
- ключ последней опубликованной weekly Exercise summary;
- UPS Run;
- Load Manager ownership;
- незавершённые core hardware actions.

Устойчивая однозначная session может быть восстановлена без повторного start/transfer. Restart во время неподтверждённой hardware transaction требует Recovery, если безопасное продолжение нельзя доказать.

Потеря Home Assistant во время transient physical operation также может зафиксировать Recovery вместо слепого продолжения после reconnect.

## 12. Что обязательно проверить физически

Автоматические tests и container smoke не проверяют реальные контакторы, DKG116, генераторы, MAP, meter и проводку. Поэтому физический commissioning в `USER_TESTS_RU.md` отбирается по другому принципу: тест остаётся только тогда, когда проверяет уникальный hardware/integration risk.

Для базового ATS перед unattended эксплуатацией:

- M1–M7 — core ATS;
- R1–R4 — restart, реальные переходы и топология;
- P1 — electrical acceptance каждого generator, включая MAP/заряд АКБ;
- R5 — если нужен полностью подтверждённый fallback на конкретной feedback-схеме и отказ PRIMARY можно вызвать безопасно;
- P2 — перед длительной unattended эксплуатацией каждого generator.

Для optional features:

- U1–U2 — UPS Run;
- X1–X3 — Scheduled Exercise;
- L1–L3 — Load Manager;
- L4 — optional meter-loss test, только если данные можно безопасно отключить.

Отдельно не повторяются симметричные A/B permutations, двойной отказ ради проверки software ping-pong, manual Target-override без нового аппаратного эффекта и искусственные feedback faults без безопасного штатного способа. Это automated/HIL territory.

## 13. Полная документация

- [Физическая схема](https://github.com/akastrel/EnergyATS/blob/main/docs/PHYSICAL_POWER_TOPOLOGY_RU.md)
- [Нормативные требования](https://github.com/akastrel/EnergyATS/blob/main/docs/REQUIREMENTS_RU.md)
- [Архитектура](https://github.com/akastrel/EnergyATS/blob/main/docs/ARCHITECTURE_RU.md)
- [HA entities](https://github.com/akastrel/EnergyATS/blob/main/docs/ENTITIES_RU.md)
- [Установка и обновление](https://github.com/akastrel/EnergyATS/blob/main/docs/INSTALL_RU.md)
- [Физические испытания](https://github.com/akastrel/EnergyATS/blob/main/docs/USER_TESTS_RU.md)
- [Changelog](https://github.com/akastrel/EnergyATS/blob/main/energy_ats/CHANGELOG.md)

Отдельного `DELAYED_START_RU.md` больше нет: UPS Run описывается здесь для пользователя, нормативно — в `REQUIREMENTS_RU.md`, HA contract — в `ENTITIES_RU.md`, а commissioning — в `USER_TESTS_RU.md`.
