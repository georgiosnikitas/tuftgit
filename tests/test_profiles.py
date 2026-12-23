"""profiles.json validation against the simulator's validateProfile/readProfiles.

simulator_profiles.json holds [kind, JSON text, outcome] rows whose outcomes were
produced by running the simulator's own functions (simulator/tuftgit.js) in Node."""
import json
import os
import unittest

import support  # noqa: F401 - sets up paths and assets
import ojson
import profiles

HERE = os.path.dirname(os.path.abspath(__file__))


def outcome(kind, text):
    value = ojson.loads(text)
    try:
        if kind == "profile":
            return ["ok", profiles.validate_profile(value)["username"]]
        found, default = profiles.read_profiles(value)
        return ["ok", default["username"], [item["username"] for item in found]]
    except profiles.ProfileError as error:
        return ["error", str(error)]


class Profiles(unittest.TestCase):
    def test_matches_the_simulator(self):
        with open(os.path.join(HERE, "simulator_profiles.json"), encoding="utf-8") as handle:
            rows = json.load(handle)
        for kind, text, expected in rows:
            with self.subTest(text=text[:80]):
                self.assertEqual(outcome(kind, text), expected)

    def test_the_shipped_profiles_load(self):
        with open(os.path.join(support.APP, "profiles.json"), encoding="utf-8") as handle:
            found, default = profiles.load(handle.read())
        self.assertIn(default, found)
        self.assertEqual(len({item["username"].lower() for item in found}), len(found))

    def test_invalid_json_has_its_own_message(self):
        for text in ("", "{", '{"profiles": [}', "[1,]", "nul"):
            with self.subTest(text=text), self.assertRaises(profiles.ProfileError) as caught:
                profiles.load(text)
            self.assertEqual(str(caught.exception), "profiles.json is not valid JSON.")

    def test_load_trims_usernames_and_matches_the_default_case_insensitively(self):
        found, default = profiles.load('{"defaultProfile": " github ", "profiles": '
                                       '[{"username": "octocat"}, {"username": " GitHub\\t"}]}')
        self.assertEqual([item["username"] for item in found], ["octocat", "GitHub"])
        self.assertIs(default, found[1])


if __name__ == "__main__":
    unittest.main()
