"""Controller behavior behind the redesigned desktop UI."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture
def controller(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from jobhub import config, db, scheduler
    from jobhub.desktop.controller import DesktopController
    from jobhub.desktop.ui import JobHubWindow

    monkeypatch.setenv("JOBHUB_REDUCED_MOTION", "1")
    db.close()
    for name, value in {
        "DATA": tmp_path, "DB_PATH": tmp_path / "test.db", "RESUMES": tmp_path / "resumes",
        "TAILORED": tmp_path / "tailored", "SCREENSHOTS": tmp_path / "screenshots",
    }.items():
        monkeypatch.setattr(config, name, value)
    db.init()
    rescored = []
    monkeypatch.setattr(scheduler, "rescore", lambda: rescored.append(True))
    app = QApplication.instance() or QApplication([])
    window = JobHubWindow()
    instance = DesktopController(window, scheduler_enabled=False, show_setup_on_start=False)
    instance.rescored = rescored
    yield instance
    instance.stop()
    window.close()
    window.deleteLater()
    db.close()
    scheduler.STATE.stop = False
    from jobhub.desktop.styles import apply_appearance

    apply_appearance(app, "Light")


def test_appearance_applies_and_persists_immediately(controller):
    from PySide6.QtWidgets import QApplication

    from jobhub import db

    controller.set_appearance("Dark")
    assert db.get_settings()["appearance"] == "Dark"
    assert QApplication.instance().property("jobhubResolvedAppearance") == "Dark"
    assert controller.rescored == []


def test_rescore_runs_only_when_ranking_inputs_change(controller):
    import time

    from PySide6.QtWidgets import QApplication

    from jobhub import db

    def settle(until: str = ""):
        deadline = time.time() + (5 if until else 0.3)
        while time.time() < deadline and controller.window.sidebar.console.last_text != until:
            QApplication.processEvents()
            time.sleep(0.01)

    controller.save_settings({"dry_run": True, "scan_interval_min": 30})
    settle()
    assert controller.rescored == []
    # The Settings page sends every value; unchanged ranking inputs never re-rank.
    unchanged = {key: db.get_settings()[key] for key in ("target_titles", "preferred_locations", "min_salary")}
    controller.save_settings(unchanged)
    settle()
    assert controller.rescored == []
    controller.save_settings({"target_titles": ["Data Engineer"]})
    settle("Job rankings updated")
    assert controller.rescored == [True]                  # in the background, never on the UI thread
    assert controller.window.sidebar.console.last_text == "Job rankings updated"


def test_skip_and_restore_from_the_jobs_menu(controller):
    from jobhub import db
    from jobhub.models import Job

    job = Job(source="fixture", company="Example", title="Analyst", url="https://example.test/jobs/1")
    db.upsert_jobs([job])
    controller.set_job_status(job.id, "skipped")
    assert db.get_job(job.id).status == "skipped"
    assert controller.window.sidebar.console.last_tone == "success"
    controller.set_job_status(job.id, "new")
    assert db.get_job(job.id).status == "new"


def test_status_messages_use_toasts_with_tones(controller):
    controller._status("Could not refresh", tone="error")
    assert controller.window.sidebar.console.last_text == "Could not refresh"
    assert controller.window.sidebar.console.last_tone == "error"


def test_an_unreachable_mail_server_postpones_the_inbox_check_once(controller, monkeypatch):
    from jobhub import db, email_tracker
    from jobhub.desktop import controller as module

    scheduled = []
    monkeypatch.setattr(module.QTimer, "singleShot", lambda ms, fn: scheduled.append((ms, fn)))
    offline = f"{email_tracker.OFFLINE} (The read operation timed out)"
    controller._assist_failed("mail_sync", False, offline)
    controller._assist_failed("mail_sync", False, offline)
    assert [ms for ms, _ in scheduled] == [module.MAIL_RETRY_MS]   # one retry, however many failures
    assert controller.window.sidebar.console.last_tone == "warning"
    assert not any(e["level"] == "error" for e in db.list_events(10))

    checks = []
    monkeypatch.setattr(controller, "sync_email", lambda manual=False: checks.append(manual))
    db.set_settings({"email_tracking": {"enabled": True}})
    scheduled[0][1]()
    assert checks == [False] and not controller._mail_retry_pending

    controller._assist_failed("mail_sync", False, "The mail server rejected the sign-in")
    assert controller.window.sidebar.console.last_tone == "error"


def test_an_internship_resume_turns_on_the_resume_bank(controller, tmp_path, monkeypatch):
    from jobhub import config, db
    from tests.conftest import write_pdf

    monkeypatch.setattr(config, "RESUME_LIBRARY", tmp_path / "resumes" / "library")
    new_grad = write_pdf(tmp_path / "Ada_Example_resume.pdf", ["React TypeScript Node"])
    second = write_pdf(tmp_path / "Ada_Example_resume_2.pdf", ["React TypeScript Node"])
    assert db.get_settings()["resume_strategy"] == "tailored"
    controller.add_resume_file(str(new_grad), "auto")
    controller.add_resume_file(str(second), "auto")
    assert db.get_settings()["resume_strategy"] == "tailored"   # nothing is marked for internships yet

    files = {f["label"]: f for f in db.list_resume_files()}
    controller._resume_file_update(int(files["Ada Example resume 2"]["id"]), level="intern")
    assert db.get_settings()["resume_strategy"] == "library"

    # Choosing another Send option afterwards sticks through unrelated edits.
    controller.set_resume_strategy("tailored")
    controller._resume_file_update(int(files["Ada Example resume"]["id"]), label="New grad")
    assert db.get_settings()["resume_strategy"] == "tailored"

    rows = controller.window.profile.files
    rows.set_files(db.list_resume_files())
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QComboBox
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)   # rows from earlier refreshes
    levels = [box for box in rows.panel.findChildren(QComboBox) if box.accessibleName() == "Use for"]
    assert sorted(box.currentData() for box in levels) == ["auto", "intern"]


def test_an_internship_file_name_is_enough(controller, tmp_path, monkeypatch):
    from jobhub import config, db
    from tests.conftest import write_pdf

    monkeypatch.setattr(config, "RESUME_LIBRARY", tmp_path / "resumes" / "library")
    controller.add_resume_file(str(write_pdf(tmp_path / "resume.pdf", ["Python"])), "auto")
    controller.add_resume_file(str(write_pdf(tmp_path / "resume_internship.pdf", ["Python"])), "auto")
    assert db.get_settings()["resume_strategy"] == "library"
