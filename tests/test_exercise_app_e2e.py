from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from domain import GeneratorSlot
from exercise_scheduler import ExerciseResult
from generator_bus import GeneratorRunContext
from ha_adapter import ENTITIES
from main import DEFAULT_OPTIONS, EnergySupervisorApp


class ExercisePhysicalFake:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict]] = []
        self.state_writes: list[tuple[str, str, dict]] = []
        self.states = {
            ENTITIES["automatic_transfer"]: "on",
            ENTITIES["test_mode"]: "off",
            ENTITIES["grid_ready"]: "on",
            ENTITIES["garage_door_inside"]: "off",
            ENTITIES["house_grid"]: "on",
            ENTITIES["house_generator"]: "off",
            ENTITIES["generator_a_running"]: "off",
            ENTITIES["generator_b_running"]: "off",
            ENTITIES["generator_a_remote"]: "off",
            ENTITIES["generator_b_remote"]: "off",
            ENTITIES["generator_a_name"]: "Elemax",
            ENTITIES["generator_b_name"]: "Вепрь",
            ENTITIES["generator_a_model"]: "SH7600EX 6.5 / 5.6 кВт",
            ENTITIES["generator_b_model"]: "АПБ 6-230 ВХ-БСГ 6.0 / 5.5 кВт",
            ENTITIES["primary_generator"]: "Elemax",
            ENTITIES["emergency_stop"]: "off",
            ENTITIES["ambient_temperature_external"]: "20",
            ENTITIES["grid_power"]: "on",
            ENTITIES["source_generator"]: "off",
            ENTITIES["generator_a_choke_cold_start"]: "unknown",
            ENTITIES["generator_a_choke_run"]: "unknown",
            ENTITIES["generator_b_choke_cold_start"]: "unknown",
            ENTITIES["generator_b_choke_run"]: "unknown",
            "group.family": "not_home",
        }

    def get_state(self, entity_id):
        return self.states.get(entity_id)

    def has_entity(self, entity_id):
        return entity_id in self.states

    async def call_service(self, domain, service, *, service_data=None):
        data = service_data or {}
        self.calls.append((domain, service, data))
        entity_id = data.get("entity_id")
        if domain != "switch" or not isinstance(entity_id, str):
            return

        self.states[entity_id] = "on" if service == "turn_on" else "off"
        if entity_id == ENTITIES["generator_a_remote"]:
            self.states[ENTITIES["generator_a_running"]] = (
                "on" if service == "turn_on" else "off"
            )
        elif entity_id == ENTITIES["generator_b_remote"]:
            self.states[ENTITIES["generator_b_running"]] = (
                "on" if service == "turn_on" else "off"
            )

    async def set_state(self, entity_id, state, *, attributes=None):
        self.state_writes.append((entity_id, state, attributes or {}))


def app_options(tmp_path: Path) -> dict:
    return {
        **DEFAULT_OPTIONS,
        "armed": True,
        "state_file": str(tmp_path / "state.json"),
        "family_presence_entity": "group.family",
        "generator_a_exercise_enabled": True,
        "generator_a_exercise_interval_days": 1,
        "generator_a_exercise_start_time": "15:00",
        "generator_a_exercise_run_minutes": 1,
        "generator_a_exercise_presence_grace_days": 7,
        "generator_b_exercise_enabled": False,
    }


def attach_fake(app: EnergySupervisorApp, fake: ExercisePhysicalFake) -> None:
    app.local_time_zone = timezone.utc
    app.client = fake
    app.adapter.client = fake


def make_app(tmp_path: Path) -> tuple[EnergySupervisorApp, ExercisePhysicalFake]:
    app = EnergySupervisorApp(app_options(tmp_path), token="test")
    fake = ExercisePhysicalFake()
    attach_fake(app, fake)
    return app, fake


def count_remote_on(fake: ExercisePhysicalFake, entity_id: str) -> int:
    return sum(
        1
        for domain, service, data in fake.calls
        if domain == "switch"
        and service == "turn_on"
        and data.get("entity_id") == entity_id
    )


@pytest.mark.asyncio
async def test_scheduled_exercise_starts_runs_stops_without_touching_house_source(tmp_path):
    app, fake = make_app(tmp_path)
    start = datetime(2026, 3, 10, 15, 0, tzinfo=timezone.utc)
    app.exercise_scheduler.states[GeneratorSlot.A].initial_reference_time = (
        start - timedelta(days=2)
    ).isoformat()

    await app._tick(start.timestamp())
    await app._tick((start + timedelta(seconds=2)).timestamp())
    await app._tick((start + timedelta(seconds=3)).timestamp())

    assert fake.states[ENTITIES["generator_a_running"]] == "on"
    assert (
        app.generator_bus.status().run_contexts[GeneratorSlot.A]
        == GeneratorRunContext.TEST_RUN
    )
    assert fake.states[ENTITIES["house_grid"]] == "on"
    assert fake.states[ENTITIES["house_generator"]] == "off"

    # 60 seconds of confirmed RUNNING, then the ordinary GC cooldown.
    await app._tick((start + timedelta(seconds=64)).timestamp())
    await app._tick((start + timedelta(seconds=125)).timestamp())
    await app._tick((start + timedelta(seconds=126)).timestamp())

    assert fake.states[ENTITIES["generator_a_running"]] == "off"
    assert fake.states[ENTITIES["generator_a_remote"]] == "off"
    assert app.exercise_scheduler.active_attempt is None
    assert (
        app.exercise_scheduler.states[GeneratorSlot.A].last_result
        == ExerciseResult.SUCCESS.value
    )
    assert app.exercise_scheduler.history[-1]["result"] == ExerciseResult.SUCCESS.value

    power_entities = {ENTITIES["grid_power"], ENTITIES["source_generator"]}
    assert not any(
        domain == "switch" and data.get("entity_id") in power_entities
        for domain, _service, data in fake.calls
    )


@pytest.mark.asyncio
async def test_garage_door_open_defers_exercise_until_next_daily_window(tmp_path):
    app, fake = make_app(tmp_path)
    window = datetime(2026, 3, 10, 15, 0, tzinfo=timezone.utc)
    app.exercise_scheduler.states[GeneratorSlot.A].initial_reference_time = (
        window - timedelta(days=2)
    ).isoformat()

    fake.states[ENTITIES["garage_door_inside"]] = "on"
    await app._tick(window.timestamp())
    assert count_remote_on(fake, ENTITIES["generator_a_remote"]) == 0
    assert app.exercise_scheduler.active_attempt is None
    assert "дверь гаража открыта" in app.exercise_scheduler.history[-1]["failure_reason"]

    fake.states[ENTITIES["garage_door_inside"]] = "off"
    await app._tick((window + timedelta(minutes=15)).timestamp())
    assert count_remote_on(fake, ENTITIES["generator_a_remote"]) == 0

    next_window = window + timedelta(days=1)
    await app._tick(next_window.timestamp())
    await app._tick((next_window + timedelta(seconds=2)).timestamp())
    await app._tick((next_window + timedelta(seconds=3)).timestamp())
    assert count_remote_on(fake, ENTITIES["generator_a_remote"]) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("door_state", ["unknown", "unavailable", None])
async def test_unknown_or_missing_garage_door_does_not_block_exercise(tmp_path, door_state):
    app, fake = make_app(tmp_path)
    window = datetime(2026, 3, 10, 15, 0, tzinfo=timezone.utc)
    app.exercise_scheduler.states[GeneratorSlot.A].initial_reference_time = (
        window - timedelta(days=2)
    ).isoformat()
    if door_state is None:
        fake.states.pop(ENTITIES["garage_door_inside"])
    else:
        fake.states[ENTITIES["garage_door_inside"]] = door_state

    assert ENTITIES["garage_door_inside"] not in app.adapter.missing_required_entities(
        include_control_entities=False
    )
    await app._tick(window.timestamp())
    await app._tick((window + timedelta(seconds=2)).timestamp())
    await app._tick((window + timedelta(seconds=3)).timestamp())
    assert count_remote_on(fake, ENTITIES["generator_a_remote"]) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("presence_state", ["unknown", "unavailable", None])
async def test_unknown_or_missing_family_presence_allows_exercise(tmp_path, presence_state):
    app, fake = make_app(tmp_path)
    window = datetime(2026, 3, 10, 15, 0, tzinfo=timezone.utc)
    app.exercise_scheduler.states[GeneratorSlot.A].initial_reference_time = (
        window - timedelta(days=2)
    ).isoformat()

    if presence_state is None:
        fake.states.pop("group.family")
    else:
        fake.states["group.family"] = presence_state

    await app._tick(window.timestamp())
    await app._tick((window + timedelta(seconds=2)).timestamp())
    await app._tick((window + timedelta(seconds=3)).timestamp())

    assert count_remote_on(fake, ENTITIES["generator_a_remote"]) == 1


@pytest.mark.asyncio
async def test_restart_during_running_exercise_preserves_timer_and_never_restarts_engine(tmp_path):
    app, fake = make_app(tmp_path)
    start = datetime(2026, 3, 10, 15, 0, tzinfo=timezone.utc)
    app.exercise_scheduler.states[GeneratorSlot.A].initial_reference_time = (
        start - timedelta(days=2)
    ).isoformat()

    await app._tick(start.timestamp())
    await app._tick((start + timedelta(seconds=2)).timestamp())
    await app._tick((start + timedelta(seconds=3)).timestamp())
    await app._tick((start + timedelta(seconds=4)).timestamp())

    assert fake.states[ENTITIES["generator_a_running"]] == "on"
    assert count_remote_on(fake, ENTITIES["generator_a_remote"]) == 1
    original_run_until = app.exercise_scheduler.active_attempt.run_until
    assert original_run_until is not None

    # Новый process: Scheduler/Bus/Supervisor восстанавливаются из journal,
    # а GC создаётся заново. Физические HA states остаются теми же.
    restarted = EnergySupervisorApp(app_options(tmp_path), token="test")
    attach_fake(restarted, fake)
    assert restarted.exercise_scheduler.active_attempt is not None
    assert restarted.exercise_scheduler.active_attempt.run_until == original_run_until

    await restarted._tick((start + timedelta(seconds=5)).timestamp())
    assert count_remote_on(fake, ENTITIES["generator_a_remote"]) == 1

    # Консервативное восстановление GC может повторно дать CHOKE_TO_RUN,
    # но не REMOTE START. Исходный exercise timer при этом не начинается заново.
    await restarted._tick((start + timedelta(seconds=16)).timestamp())
    assert count_remote_on(fake, ENTITIES["generator_a_remote"]) == 1

    await restarted._tick((start + timedelta(seconds=64)).timestamp())
    await restarted._tick((start + timedelta(seconds=125)).timestamp())
    await restarted._tick((start + timedelta(seconds=126)).timestamp())

    assert fake.states[ENTITIES["generator_a_running"]] == "off"
    assert restarted.exercise_scheduler.active_attempt is None
    assert (
        restarted.exercise_scheduler.states[GeneratorSlot.A].last_result
        == ExerciseResult.SUCCESS.value
    )
