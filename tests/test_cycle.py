"""Regression tests for the directly wired start switch and command starts.

Developers run these manually before merging changes to cycle handling.
The controller and installer never invoke this module. From the repository
root with Python 3.11+ and the project dependencies available, run

    PYTHONPATH=app python -m unittest discover -s tests -p test_cycle.py -v

The mock delivers edges immediately. Verify electrical debounce on the Pi.
"""
import threading
import unittest
from unittest.mock import Mock, patch

import gpio_handler
import sequence
from command_interpreter import CommandInterpreter
from dunemock import MockGPIO


class CycleTests(unittest.TestCase):
    def setUp(self):
        # Keep the real cycle lock and events, replacing hardware and playback only.
        self.gpio = MockGPIO()
        self.gpio.setup([6], self.gpio.IN, self.gpio.PUD_DOWN)
        self.enterContext(patch.object(gpio_handler, "GPIO", self.gpio))
        self.enterContext(patch.object(sequence.settings, "bouncingTreshold", 0.15))
        pins = gpio_handler.GPIOHandler.__new__(gpio_handler.GPIOHandler)
        pins.GPIOMap = {sequence.settings.startButtonGPIOName: 6}
        pins.getGPIOLabel = Mock(return_value="button")
        with patch.object(sequence.atexit, "register"), patch.object(
            sequence.SequencesHandler, "validate_all_sequence_files", return_value=True
        ):
            self.show = sequence.SequencesHandler(pins, self.gpio, Mock(), Mock(), None, Mock())
        for method in ("get_random_actions_state", "disable_random_actions",
                       "start_cycle_time_thread", "start", "stop_cycle_time_thread",
                       "restore_random_actions_state", "setStandByMode"):
            setattr(self.show, method, Mock())
        self.commands = CommandInterpreter(pins, self.show)

    def test_press_reserves_before_thread_runs(self):
        self.show.enable_start_button()
        with patch("sequence.threading.Thread") as worker:
            self.gpio.set_gpio_state(6, 1)
            self.assertTrue(self.show.get_cycle_state())
            self.assertEqual(self.commands.handle_cycle_start(), "Cycle is already running")
            self.gpio.set_gpio_state(6, 0)
            self.gpio.set_gpio_state(6, 1)
            worker.return_value.start.assert_called_once()

    def test_press_during_standby_returns_before_standby_finishes(self):
        entered, finish = threading.Event(), threading.Event()
        # Hold standby open until we verify the GPIO callback can return independently.
        self.show.setStandByMode.side_effect = lambda: (entered.set(), finish.wait(3))
        self.show.enable_start_button()
        self.assertTrue(self.show.cycle_trigger())
        try:
            self.assertTrue(entered.wait(1))
            callback = threading.Thread(target=self.gpio.set_gpio_state, args=(6, 1))
            callback.start()
            callback.join(1)
            self.assertFalse(callback.is_alive())
            self.assertTrue(self.show.get_cycle_state())
        finally:
            finish.set()
        self.assertTrue(self.show.cycle_event.wait(1))
        self.show.start.assert_called_once()

    def test_debounce_release_and_delayed_edge(self):
        with patch.object(self.gpio, "add_event_detect", wraps=self.gpio.add_event_detect) as add:
            self.show.enable_start_button()
            self.assertEqual(add.call_args.args, (6, self.gpio.BOTH))
            self.assertEqual(add.call_args.kwargs["bouncetime"], 150)
        with patch("sequence.threading.Thread") as worker, patch("sequence.time.monotonic") as clock:
            clock.return_value = 10
            self.assertEqual(self.commands.handle_cycle_start(), "Cycle started")
            self.show.cycle()
            # Simulate a callback delivered 100 ms into the 150 ms debounce window.
            clock.return_value = 10.1
            self.gpio.set_gpio_state(6, 1)
            clock.return_value = 11
            self.show._button_changed(6)  # still held
            worker.assert_called_once()
            self.gpio.set_gpio_state(6, 0)
            self.gpio.set_gpio_state(6, 1)
            self.assertEqual(worker.call_count, 2)

    def test_disabled_and_held_at_enable(self):
        self.gpio.set_gpio_state(6, 1)
        self.show.enable_start_button()
        with patch("sequence.threading.Thread") as worker:
            self.show._button_changed(6)
            self.gpio.set_gpio_state(6, 0)
            self.show.disable_start_button()
            self.gpio.set_gpio_state(6, 1)
            worker.assert_not_called()

    def test_startup_and_playback_failure_release_reservation(self):
        with patch("sequence.threading.Thread") as worker:
            worker.return_value.start.side_effect = RuntimeError
            with self.assertRaises(RuntimeError):
                self.show.cycle_trigger()
            self.assertFalse(self.show.get_cycle_state())
            worker.return_value.start.side_effect = None
            self.assertTrue(self.show.cycle_trigger())
            self.show.start.side_effect = RuntimeError
            with self.assertRaises(RuntimeError):
                self.show.cycle()
            self.show.stop_cycle_time_thread.assert_called_once()
            self.assertFalse(self.show.get_cycle_state())

    def test_invalid_sequence_never_reports_started(self):
        self.show.sequences_validated = False
        with self.assertRaisesRegex(ValueError, "not validated"):
            self.commands.handle_cycle_start()
        self.assertFalse(self.show.get_cycle_state())

    def test_press_observed_while_busy_cannot_cross_cycle_boundary(self):
        self.show.enable_start_button()
        with patch("sequence.threading.Thread") as worker, patch("sequence.time.monotonic") as clock:
            self.assertTrue(self.show.cycle_trigger())
            clock.return_value = 10

            # Force standby to finish between callback entry and the pin read returning.
            def delayed_read(channel):
                clock.return_value = 11
                self.show.cycle()
                clock.return_value = 12
                return 1

            self.gpio.input = delayed_read
            self.show._button_changed(6)
            worker.assert_called_once()
