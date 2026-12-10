# Energy ATS

Home Assistant App для управления резервным электроснабжением дома с двумя генераторами, общей генераторной шиной, UPS-линией и подтверждаемой коммутацией Grid / Generator.

Статус add-on: `experimental` — программная модель и автоматические проверки стабильны, но окончательный ввод конкретной установки требует физических commissioning-тестов.

## Что умеет EnergyATS

- автоматический переход на резерв при непригодной Grid, включая частичную потерю фаз и полный blackout;
- ручной запуск/остановка managed generator session;
- выбор PRIMARY generator из Home Assistant и один fallback `PRIMARY -> SECONDARY` без ping-pong;
- корректная работа физической схемы, в которой A и B могут одновременно быть RUNNING, но общей generator bus владеет только один аппаратно выбранный generator;
- безопасный Grid / Generator transfer с break-before-make и подтверждением каждого шага;
- `UPS_ONLY` без вымышленного Battery contactor: МАП самостоятельно поддерживает критическую UPS-линию;
- **UPS Run** для длительных outage: Delayed Start и опциональные charge cycles по SoC/времени;
- **Scheduled Exercise** для периодических пробных запусков A/B с presence/grace/warning и сохранением ownership через restart;
- общая история физических запусков каждого генератора с total starts/runtime и последним запуском в status;
- еженедельная пользовательская сводка с последним фактическим запуском и следующей плановой проверкой каждого генератора;
- **Load Manager** для двух некритичных групп G1/G2 с pre-transfer shedding, последовательным admission и continuous overload control;
- Recovery при неоднозначном физическом состоянии или незавершённой hardware transaction;
- persisted session/bus/exercise/load/UPS Run/generator-run state;
- причинно-следственный Logbook: trigger -> решение -> аппаратная команда -> подтверждённое физическое состояние;
- диагностический `sensor.energy_ats_status` и отдельный пользовательский `sensor.energy_ats_health` со светофором `green / yellow / red`;
- корректное восстановление после временной недоступности или перезапуска Home Assistant без дублирования аварийных событий.

Все дополнительные функции — UPS Run, Scheduled Exercise и Load Manager — не создают отдельного центра принятия решений. Системный конфликт Manual / Outage / Exercise / Recovery разрешает только `EnergySupervisor`.

## Физическая модель

Ключевые инварианты:

- отдельного управляемого Battery path нет; автономный режим критической линии называется `UPS_ONLY`;
- Generator A и Generator B могут штатно работать одновременно;
- аппаратная взаимная блокировка допускает только одного owner общей generator bus;
- `GeneratorBusTracker` восстанавливает FIFO-owner по истории RUNNING; если историю доказать нельзя, owner остаётся `UNKNOWN`;
- RUNNING двигателя, REMOTE command, selector state и feedback — разные факты;
- качество трёхфазной Grid (`normal / partial / lost`) и положение сетевого контактора — разные физические факты;
- внешний RUNNING generator не становится managed автоматически;
- автоматический fallback ограничен одним переходом на другой slot;
- generator не останавливается под подтверждённой нагрузкой дома;
- пользовательское/внешнее отключение `grid_power` не должно автоматически отменяться EnergyATS без собственного сохранённого права на восстановление.

Подробная физическая схема: [`docs/PHYSICAL_POWER_TOPOLOGY_RU.md`](docs/PHYSICAL_POWER_TOPOLOGY_RU.md).

## Архитектура

```text
EnergySupervisor          единственный владелец системных решений и Recovery policy
    |
    +-- ExerciseScheduler локальная maintenance FSM
    +-- UPS Run           локальная battery/wait/cycle policy
    +-- LoadManager       локальное управление G1/G2
    |
    +-- GeneratorController A/B   observe physical state -> plan engine actions
    +-- PowerTransferController   observe feedback -> plan break-before-make step

GeneratorBusTracker       фактический FIFO-owner общей generator bus
GeneratorRunMonitor       общая физическая история RUNNING и qualifying facts
runtime_observations.py   чистые DTO builders для отдельных subsystem
operator_status.py        чистая проекция status / health / runtime log / weekly summary
StateStore                schema/restore/snapshot/dedup/atomic persistence boundary
HomeAssistantAdapter      HA snapshot, hardware actions и publications
main.py                   composition root: observe -> decide -> plan -> execute -> publish
```

Ключевая runtime-граница — `observe -> decide -> plan`. В начале tick GC/TPC ровно один раз принимают physical feedback через `observe()` и не формируют новые команды. После локальных Exercise/UPS Run facts только `EnergySupervisor` принимает общесистемное решение; затем GC/TPC выполняют один `plan()` pass и формируют разрешённые actions. Старый двойной вызов mutating `step()` до и после Supervisor в application loop больше не используется.

Recovery arbitration находится в `EnergySupervisor`: Supervisor решает, можно ли выполнять reset, какие owned generators допустимо остановить и задаёт порядок `Grid path -> owned shutdown -> complete`. `main.py` только исполняет директивы TPC/GC.

Persistence policy вынесена из `main.py` в `StateStore`, а пользовательские status/health/runtime-log projections — в `operator_status.py`. Эти слои не имеют права продвигать управляющие FSM или принимать силовые решения.

Подробно: [`docs/ARCHITECTURE_RU.md`](docs/ARCHITECTURE_RU.md).

## Причинный журнал событий

Logbook предназначен не только для фиксации команд, но и для восстановления причинно-следственной цепочки события через месяцы после его возникновения.

Для ключевых сценариев журнал различает:

```text
что изменилось физически
  -> почему АВР принял решение
  -> какое действие было начато
  -> какой feedback подтвердил результат
```

Отдельно журналируются потеря/возврат Grid, ручные команды, переходы UPS Run, Scheduled Exercise, Recovery, изменения RUNNING/REMOTE, PowerPath/PowerSource, generator bus owner и Emergency Stop. Первый snapshot после start/reconnect считается baseline и не создаёт ложных событий.

App log является полным последовательным журналом и содержит основные и диагностические события, аппаратные команды и отправляемые пользовательские сообщения. Основной поток Home Assistant Logbook намеренно короче: в него публикуются только существенные MAIN events. После фактического возврата дома на Grid итоговое подтверждение питания от основной сети также относится к MAIN.

Раз в ISO-неделю после понедельника 09:00 по локальному времени Home Assistant в MAIN Logbook публикуется одна сводка. Для каждого генератора она показывает последний фактический запуск с доступной длительностью/типом/результатом и следующую плановую дату Exercise с понятным относительным сроком. Если истории запусков ещё нет, используется fallback на последний qualifying run Scheduler-а. Если App не работал в понедельник утром, сводка публикуется при первом последующем tick этой недели; сохранённый ключ недели не допускает дублей после restart.

При временной недоступности Home Assistant один реальный разрыв связи считается одним интервалом outage: повторные reconnect/HTTP 502 не создают новые аварийные события. После восстановления публикуется одна сводка с длительностью разрыва и количеством попыток подключения. Уже существующий `RECOVERY_REQUIRED` не выдаётся за следствие потери HA; `CRITICAL` создаётся только если связь действительно была потеряна во время незавершённой физической операции Supervisor/TPC.

Внешний запуск генератора явно отличается от запуска, которым управляет АВР. Пользовательские причинные сообщения формируются через стабильные message keys и русский каталог `energy_ats/app/user_messages_ru.py`; control logic не зависит от конкретной русской формулировки.

## UPS Run

UPS Run — стратегия работы при длительном отсутствии Grid. В неё входят две независимые opt-in функции:

- **Delayed Start** — после `grid_failure_delay` продолжать `UPS_ONLY`, пока батарея позволяет;
- **Charge Cycling** — автоматически завершать только собственную cycle-owned outage session после Target SoC, возвращаться в `UPS_ONLY` и при необходимости запускать следующий цикл.

Условия автоматического запуска во время UPS wait:

```text
SoC <= generator_start_soc
OR UPS wait >= generator_max_start_delay_hours
```

`generator_max_start_delay_hours` задаётся в часах; default — `6`. Старое сохранённое значение `generator_max_start_delay` в секундах автоматически преобразуется при обновлении.

Недоступный или некорректный SoC отменяет экономию топлива и приводит к обычному безопасному generator start. Неизменившийся корректный SoC не считается stale только из-за возраста значения; максимальное время ожидания всё равно ограничено `generator_max_start_delay_hours`. Manual request имеет приоритет. Stable Grid имеет приоритет над Target SoC.

Нормативное поведение и все параметры находятся в [`docs/REQUIREMENTS_RU.md`](docs/REQUIREMENTS_RU.md), HA entities — в [`docs/ENTITIES_RU.md`](docs/ENTITIES_RU.md), физические проверки — в [`docs/USER_TESTS_RU.md`](docs/USER_TESTS_RU.md). Отдельного feature-документа для Delayed Start больше нет, чтобы не поддерживать вторую копию тех же правил.

## Scheduled Exercise

Для A/B можно независимо включить автоматические maintenance-запуски. По умолчанию функция выключена.

```text
A: interval 30 дней, start 14:00, run 10 мин, presence grace 7 дней
B: interval 45 дней, start 15:00, run 10 мин, presence grace 14 дней
```

Ordinary Exercise откладывается, только если присутствие семьи подтверждено (`home`/`on`); при `unknown`/`unavailable` или отсутствии датчика присутствия запуск допустим при выполнении остальных условий. Условие повторно проверяется до REMOTE ON. После grace presence перестаёт блокировать forced run, но safety prerequisites сохраняются; forced run требует заранее подтверждённой доставки warning. Exercise не переводит дом на generator bus и не имеет fallback на второй generator.

В Scheduled Exercise есть дополнительное **необязательное условие отсрочки**: если `binary_sensor.garage_door_inside = on` (внутренняя дверь гаража открыта), ordinary и forced пробный запуск откладываются без ограничения срока. Если датчик показывает `off`, `unknown`, `unavailable` или вообще отсутствует, он **не препятствует** запуску при выполнении остальных условий. Проверка повторяется до фактического REMOTE ON. Закрытие двери не запускает двигатель сразу: повторная попытка — в следующее ежедневное окно, и forced warning по-прежнему обязателен. На реальный outage/manual start датчик не влияет.

Если пробный запуск уже due и откладывается из-за подтверждённого присутствия семьи либо открытой двери, Scheduler создаёт не более одной пользовательской записи на календарное окно запуска в день. На следующий день причина откладывания снова будет видна. Если время A/B уже сохранено в настройках Home Assistant add-on, новые значения defaults его не изменят — для A требуется вручную задать `generator_a_exercise_start_time: "14:00"`, для B `15:00`.

Если во время уже RUNNING Exercise возникает manual request или реальный outage, пригодный generator может быть явно передан соответствующей managed session без бессмысленного stop/cold-start.

Qualifying RUNNING больше не вычисляется Scheduler-ом параллельно общей истории. Единый `GeneratorRunMonitor` наблюдает физическую непрерывность RUNNING, fault и требуемую длительность и передаёт Scheduler только подтверждённый qualifying timestamp.

## Load Manager

Load Manager управляет только двумя явно заданными некритичными группами:

```text
G1 = switch.non_critical_loads_first_floor
G2 = switch.non_critical_loads_basement_floor
```

При включении он:

- перед managed generator transfer снимает доступные некритичные нагрузки;
- после transfer возвращает их по одной: `G1 -> G2`;
- использует `Nominal Power` и `Maximum Power` фактического `GeneratorBusOwner`;
- непрерывно контролирует generator power, а не только startup;
- при overload отключает нагрузки в порядке `G2 -> G1`;
- не включает автоматически то, что пользователь оставил OFF;
- при потере meter/metadata/G1/G2 деградирует локально и не создаёт core `RECOVERY_REQUIRED`.

По умолчанию `load_management_enabled=false`.

## Home Assistant contract

Core contract включает Grid/Generator feedback, RUNNING/REMOTE A/B, choke buttons, E-stop, generator names/models и `select.primary_generator`. Дополнительные UPS Run, Exercise и Load Manager inputs разделены на обязательные и soft dependencies.

Полный список и точный смысл entities: [`docs/ENTITIES_RU.md`](docs/ENTITIES_RU.md).

App публикует read-only:

```text
sensor.energy_ats_status
sensor.energy_ats_health
```

`sensor.energy_ats_status` показывает фактический source, Supervisor phase, generator/bus owner, managed session, PRIMARY, fallback, Exercise, UPS Run, Load Manager и компактную статистику фактических запусков генераторов. Полный bounded history намеренно не публикуется в HA attributes, чтобы не раздувать Recorder.

`sensor.energy_ats_health` отвечает на более простой вопрос «нужно ли человеку сейчас вмешиваться?»:

- `green` — АВР работоспособен, причин для внимания нет;
- `yellow` — основная функция АВР сохраняется, но есть конкретная проблема/деградация для проверки;
- `red` — автоматическое безопасное резервирование сейчас нельзя считать работоспособным.

Обычный полный outage при корректно работающем АВР сам по себе не ухудшает health: работа от генератора в этом случае является штатным выполнением задачи. Частичная потеря фаз (`partial`) отображается как `yellow`. Health и Status — только диагностические выходы и не являются входами управляющей логики.

## Установка

Repository для Home Assistant Apps:

```text
https://github.com/akastrel/EnergyATS
```

Рекомендуемый первый запуск — `armed: false`. После проверки entities/status/PRIMARY можно переходить к `armed: true` и физическим испытаниям.

Подробно: [`docs/INSTALL_RU.md`](docs/INSTALL_RU.md).

## Ручные команды

Через `hassio.app_stdin` поддерживаются:

```text
start_generator
stop_generator
reset
```

- `start_generator` — начать/принять manual managed session;
- `stop_generator` — безопасно завершить managed session;
- `reset` — выполнить контролируемый Recovery, а не просто «стереть ошибку».

## Документация

| Документ | Роль |
|---|---|
| [`docs/PHYSICAL_POWER_TOPOLOGY_RU.md`](docs/PHYSICAL_POWER_TOPOLOGY_RU.md) | фактическая силовая схема и физические сигналы |
| [`docs/REQUIREMENTS_RU.md`](docs/REQUIREMENTS_RU.md) | **нормативное поведение EnergyATS**, `REQ-*` / `TC-*` |
| [`docs/ARCHITECTURE_RU.md`](docs/ARCHITECTURE_RU.md) | программные компоненты и границы ответственности |
| [`docs/ENTITIES_RU.md`](docs/ENTITIES_RU.md) | Home Assistant contract и status/health attributes |
| [`docs/INSTALL_RU.md`](docs/INSTALL_RU.md) | установка, обновление и безопасный первый запуск |
| [`docs/USER_TESTS_RU.md`](docs/USER_TESTS_RU.md) | физический commissioning |
| [`energy_ats/DOCS.md`](energy_ats/DOCS.md) | пользовательская справка, показываемая вместе с HA App |
| [`energy_ats/CHANGELOG.md`](energy_ats/CHANGELOG.md) | история изменений |

Правило документации: один факт должен иметь один нормативный источник. README и HA docs объясняют использование, но не создают отдельные требования. Фактические результаты конкретных commissioning-прогонов в repository не хранятся.

## Проверка разработки

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
pytest -q
```

CI запускает полный Python suite, отдельно проверяет границу `observe -> plan`, собирает реальный add-on Docker image и внутри него выполняет production smoke через локальный test Home Assistant WebSocket/REST endpoint.

Зелёный CI подтверждает программную модель и production packaging, но не заменяет commissioning на реальных генераторах, контакторах, DKG116, MAP, meter и G1/G2.
