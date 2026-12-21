import logging

import pytest

from robowatch.logging_setup import setup_logging, shutdown_logging


@pytest.fixture(autouse=True)
def clean_up_logging():
    yield
    shutdown_logging()


def test_messages_are_written_to_the_log_file(tmp_path):
    log_file = tmp_path / "logs" / "robowatch.log"
    setup_logging(str(log_file))
    logging.getLogger("robowatch.test").warning("battery low on R1")
    shutdown_logging()
    text = log_file.read_text(encoding="utf-8")
    assert "WARNING" in text
    assert "battery low on R1" in text
    assert "robowatch.test" in text


def test_debug_messages_are_left_out_at_info_level(tmp_path):
    log_file = tmp_path / "robowatch.log"
    setup_logging(str(log_file), level=logging.INFO)
    logging.getLogger("robowatch.test").debug("too detailed")
    logging.getLogger("robowatch.test").info("worth keeping")
    shutdown_logging()
    text = log_file.read_text(encoding="utf-8")
    assert "worth keeping" in text
    assert "too detailed" not in text


def test_calling_setup_twice_does_not_repeat_lines(tmp_path):
    log_file = tmp_path / "robowatch.log"
    setup_logging(str(log_file))
    setup_logging(str(log_file))
    logging.getLogger("robowatch.test").warning("only once please")
    shutdown_logging()
    text = log_file.read_text(encoding="utf-8")
    assert text.count("only once please") == 1
