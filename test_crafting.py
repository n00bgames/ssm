"""Synthetic fixtures only. No extracted SEED data is needed for tests."""
import json
from pathlib import Path
import tempfile
import unittest

import ssm_crafting as craft


class CatalogTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.put("Skills", "basics", Skill={"Name": "Basics", "MaxLevel": 40})
        self.put("Skills", "folding", "basics", Skill={"Name": "Folding", "UnlockedBySkill":
                 {"Skill": "basics", "Level": 8}})
        self.put("GameType", "bench", Tags=["ABSTRACT"], Info={"Name": "Press"},
                 GameTags={"Tags": ["PRESS"]}, GameCategory={"Category": "CAT_SUB_MACHINES_PRESS"})
        self.put("GameType", "variant", "bench", ItemProperties={"Volume": 0})
        for key in ("leaf", "book", "off", "deleted"):
            self.put("GameType", key, Tags=["DISABLED"] if key == "off" else [],
                     Info={"Name": key}, ItemProperties={"Volume": 1})
        (self.root / "DELETED_FILES.txt").write_text(
            "Deleted in release/1.2\n\nstaticdata/repositories/GameType/entries/deleted.json\n")
        self.put("GameType", "guide", Info={"Name": "Manual"},
                 BookEducationOutcomes={"TargetSkill": "folding","MaxTeachableLevel": 10})
        self.put("Schematics", "parent", Tags=["ABSTRACT"], Schematic={
            "Machines": {"CraftedBy": ["PRESS", "MISSING"]},
            "Process": {"CraftingTime": {"ManualTimeInSeconds": 45, "AutoTimeInSeconds": 55}},
            "Inputs": [{"Resource": "leaf", "Amount": 2}]},
            SchematicProductionSkillRequirement={"Skill": "folding", "Level": 4})
        self.put("Schematics", "make", "parent", Schematic={
            "Process": {"CraftingTime": {"AutoTimeInSeconds": 0}},
            "Outputs": {"OutputList": [{"Resource": "book", "Amount": 1, "Probability": 100}]}},
            SchematicProductionSkillRequirement={"Level": 0})

    def put(self, group, key, parent=None, **fields):
        path = self.root / "staticdata" / "repositories" / group / "entries" / (key + ".json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(dict(Identifier=key, ParentIdentifier=parent, UniqueId=17, **fields)))

    def test_inheritance_filters_ids_and_zero(self):
        data = craft.compile_catalog(self.root)
        self.assertEqual(data["version"], "1.2")
        self.assertEqual(set(data["items"]), {"variant", "leaf", "book", "guide"})
        self.assertEqual(data["items"]["guide"]["book"]["high"], 10)
        self.assertEqual(data["items"]["variant"]["name"], "Press")
        self.assertEqual(data["skills"]["folding"]["level"], 8)
        self.assertEqual(data["skills"]["folding"]["max"], 40)
        r, = data["recipes"]
        self.assertEqual(r["inputs"], [["leaf", 2]])
        self.assertEqual(r["machines"], ["variant"])
        self.assertEqual(r["unresolved"], ["MISSING"])
        self.assertEqual((r["manual"], r["auto"], r["level"], r["skill"]), (45, 0, 0, "folding"))
        craft.install(self.root, data)
        with self.assertRaises(ValueError):
            craft.install(self.root, {})
        self.assertEqual(json.loads((self.root / craft.FILENAME).read_bytes()), data)

    def test_reject_broken_references(self):
        self.put("GameType", "leaf", Tags=["ARCHIVED"])
        with self.assertRaisesRegex(ValueError, "missing item"):
            craft.compile_catalog(self.root)

    def test_reject_circular_unlock(self):
        self.put("Skills", "basics", Skill={"Name": "Basics", "UnlockedBySkill":
                 {"Skill": "folding", "Level": 4}})
        with self.assertRaisesRegex(ValueError, "prerequisite"):
            craft.compile_catalog(self.root)
