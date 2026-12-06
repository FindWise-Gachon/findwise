"""Tests for the shared ABM Behavior enum."""

import json
import unittest

import numpy as np

from .behavior_types import Behavior

from .agent import (
    Agent,
    Behavior as AgentBehavior,
)

from .behavior_selector import (
    Behavior as SelectorBehavior,
    BEHAVIORS,
    validate_pmf,
    select_behavior,
)


class BehaviorTypeTests(unittest.TestCase):

    def setUp(self):

        self.expected_values = (
            "RW", "RT", "DT",
            "SP", "VE", "BT",
        )

        self.pmf = {
            "RW": 0.055,
            "RT": 0.377,
            "DT": 0.559,
            "SP": 0.003,
            "VE": 0.006,
            "BT": 0.0,
        }

    def test_agent_uses_shared_enum(self):

        self.assertIs(
            AgentBehavior,
            Behavior,
        )

    def test_selector_uses_shared_enum(self):

        self.assertIs(
            SelectorBehavior,
            Behavior,
        )

    def test_agent_and_selector_same_enum(self):

        self.assertIs(
            AgentBehavior,
            SelectorBehavior,
        )

    def test_exactly_six_behavior_members(self):

        self.assertEqual(len(Behavior), 6)

    def test_behavior_order(self):

        actual = tuple(
            member.value
            for member in Behavior
        )

        self.assertEqual(
            actual,
            self.expected_values,
        )

    def test_selector_behavior_order(self):

        self.assertEqual(
            BEHAVIORS,
            tuple(Behavior),
        )

    def test_all_short_aliases(self):

        pairs = (
            (Behavior.RW, Behavior.RANDOM_WALKING),
            (Behavior.RT, Behavior.ROUTE_TRAVELING),
            (Behavior.DT, Behavior.DIRECTION_TRAVELING),
            (Behavior.SP, Behavior.STAYING_PUT),
            (Behavior.VE, Behavior.VIEW_ENHANCING),
            (Behavior.BT, Behavior.BACKTRACKING),
        )

        for alias, canonical in pairs:

            with self.subTest(alias=alias.value):

                self.assertIs(alias, canonical)

    def test_aliases_do_not_duplicate_iteration(self):

        self.assertEqual(
            len(Behavior.__members__),
            12,
        )

        self.assertEqual(
            len(tuple(Behavior)),
            6,
        )

    def test_canonical_member_names(self):

        expected = (
            "RANDOM_WALKING",
            "ROUTE_TRAVELING",
            "DIRECTION_TRAVELING",
            "STAYING_PUT",
            "VIEW_ENHANCING",
            "BACKTRACKING",
        )

        self.assertEqual(
            tuple(b.name for b in Behavior),
            expected,
        )

    def test_construct_from_string_value(self):

        for value in self.expected_values:

            with self.subTest(value=value):

                member = Behavior(value)

                self.assertIsInstance(
                    member,
                    Behavior,
                )

                self.assertEqual(
                    member.value,
                    value,
                )

    def test_invalid_behavior_value(self):

        with self.assertRaises(ValueError):

            Behavior("UNKNOWN")

    def test_default_agent_behavior(self):

        agent = Agent(5, 5)

        self.assertIs(
            agent.behavior,
            Behavior.RANDOM_WALKING,
        )

        self.assertIsInstance(
            agent.behavior,
            Behavior,
        )

    def test_selector_returns_shared_enum(self):

        rng = np.random.default_rng(42)

        for _ in range(100):

            selected = select_behavior(
                self.pmf,
                rng,
            )

            self.assertIsInstance(
                selected,
                Behavior,
            )

            self.assertIsInstance(
                selected,
                AgentBehavior,
            )

    def test_assign_selected_behavior_to_agent(self):

        agent = Agent(5, 5)

        rng = np.random.default_rng(42)

        for _ in range(100):

            selected = select_behavior(
                self.pmf,
                rng,
            )

            agent.behavior = selected

            self.assertIs(
                agent.behavior,
                selected,
            )

            self.assertIsInstance(
                agent.behavior,
                Behavior,
            )

    def test_pmf_accepts_shared_enum_keys(self):

        enum_pmf = {
            Behavior(key): value
            for key, value in self.pmf.items()
        }

        np.testing.assert_array_equal(
            validate_pmf(enum_pmf),
            validate_pmf(self.pmf),
        )

    def test_all_six_deterministic_profiles(self):

        rng = np.random.default_rng(42)

        for expected in Behavior:

            with self.subTest(
                behavior=expected.value
            ):

                pmf = {
                    member.value:
                        float(member is expected)
                    for member in Behavior
                }

                selected = select_behavior(
                    pmf,
                    rng,
                )

                self.assertIs(
                    selected,
                    expected,
                )

    def test_string_compatibility(self):

        for member in Behavior:

            with self.subTest(
                behavior=member.value
            ):

                self.assertIsInstance(
                    member,
                    str,
                )

                self.assertEqual(
                    member,
                    member.value,
                )

    def test_json_serialization(self):

        for member in Behavior:

            with self.subTest(
                behavior=member.value
            ):

                encoded = json.dumps({
                    "behavior": member,
                })

                decoded = json.loads(encoded)

                self.assertEqual(
                    decoded["behavior"],
                    member.value,
                )


if __name__ == "__main__":
    unittest.main()
