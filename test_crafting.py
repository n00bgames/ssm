"""Synthetic fixtures only. No extracted SEED data is needed for tests."""
import json
from pathlib import Path
import tempfile
import unittest

import ssm_crafting as craft
import ssm_icons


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
        self.assertEqual(json.loads((self.root / craft.FILENAME).read_bytes()),
                         {k: v for k, v in data.items() if k != "_artwork"})

    def test_interest_tags_do_not_imply_skill_checks(self):
        self.put("Activities", "fold", ActivityInfo={"Name": "FoldPaper"},
                 ActivityTagsInfo={"Tags": ["AT_INTR_ART", "AT_INTR_PAPER", "AT_CAT_INTERESTS"]})
        self.put("Activities", "old", "fold", Tags=["ARCHIVED"], ActivityInfo={"Name": "Other"})
        catalog = craft.compile_catalog(self.root)
        self.assertEqual(catalog["interestActivities"], {"Art": ["Fold Paper"], "Paper": ["Fold Paper"]})

    def test_optional_interest_notes_only_pass_through_public_fields(self):
        path = self.root / "planner-interests.json"
        group = {"perks": {"Tiny Folds": "More paper"}, "skills": ["Folding"]}
        group["contributors"] = ["Fold"]
        path.write_text(json.dumps({"Origami": dict(group, notes="private", contributors=["Fold", "Fold"])}))
        self.assertEqual(craft.compile_catalog(self.root)["interests"], {"Origami": group})
        path.write_text(json.dumps({"Origami": dict(group, perks={"Bad": 1})}))
        with self.assertRaises(ValueError):
            craft.compile_catalog(self.root)

    def test_planner_links_each_outcome_to_its_checked_skill(self):
        check = dict(ImpactedByStat1="Strength", ImpactedByStat2="Memory", ImpactedBySkill="basics")
        self.put("Activities", "practice", ActivityInfo={"Name": "PracticeFold"}, ActivityCharacterOutcomes=check)
        self.put("GameType", "aid", ItemProperties={"Volume": 1}, Info={"Name": "Aid"},
                 RemedyTreatmentOutcomes=check)
        self.put("Schematics", "extra", "make", SchematicActivityOutcomes=check,
                 SchematicProductionSkillXPContribution={"TrainedSkills": ["folding"]})
        data = craft.compile_catalog(self.root)
        checks = data["skills"]["basics"]["checks"]
        self.assertEqual([row["stats"] for row in checks], [["Strength", "Memory"]] * 3)
        self.assertEqual(checks[0]["activity"], "Practice Fold")
        self.assertEqual(checks[1]["treatment"], "aid")
        self.assertEqual(data["recipes"][checks[2]["recipe"]]["trains"], ["folding"])
        self.assertNotIn("checks", data["skills"]["folding"])

    def test_training_and_skill_checks_are_separate(self):
        self.put("Activities", "base", Tags=["ABSTRACT"], ActivityInfo={"Name": "FoldPaper"},
                 ActivityCharacterOutcomes={"ImpactedBySkill": "basics"})
        for key in ("fold", "foldAgain"):
            self.put("Activities", key, "base")
        self.put("Activities", "old", "base", Tags=["ARCHIVED"], ActivityInfo={"Name": "Old"})
        self.put("GameType", "wrap", ItemProperties={"Volume": 1}, Info={"Name": "Wrap"},
                 RemedyTreatmentOutcomes={"ImpactedBySkill": "folding"})
        self.put("Schematics", "practice", "parent",
                 Schematic={"Outputs": {"OutputList": [{"Resource": "wrap", "Amount": 1, "Probability": 100}]}},
                 SchematicProductionSkillXPContribution={"TrainedSkills": ["basics"], "ExperienceMultiplier": 1.3})
        data = craft.compile_catalog(self.root)
        self.assertEqual(data["skills"]["basics"]["activities"], ["Fold Paper"])
        self.assertNotIn("activities", data["skills"]["folding"])
        self.assertEqual(data["items"]["wrap"]["treatmentSkill"], "folding")
        ordinary, practice = data["recipes"]
        self.assertEqual((ordinary["trains"], ordinary["xpMultiplier"]), ([], None))
        self.assertEqual((practice["skill"], practice["trains"], practice["xpMultiplier"]),
                         ("folding", ["basics"], 1.3))

    def test_local_icon_by_inherited_name_and_content(self):
        self.put("GameType", "bench", Tags=["ABSTRACT"], Icon={"Default": "Test-Press"},
                 Info={"Name": "Press"}, ItemProperties={"Volume": 1})
        folder = self.root / "subprojects"
        folder.mkdir()
        svg = b'<svg xmlns="http://www.w3.org/2000/svg"><circle cx="4" cy="4" r="2"/></svg>'
        (folder / "TEST-press.svg").write_bytes(svg)
        data = craft.compile_catalog(self.root)
        name = data["items"]["variant"]["icon"]
        self.assertTrue(name.endswith(".svg"))
        self.assertIsNone(data["items"]["book"]["icon"])
        craft.install(self.root, data)
        self.assertEqual(ssm_icons.read(self.root, name), svg)
        self.assertIsNone(ssm_icons.read(self.root, "../" + name))
        self.assertNotIn("_artwork", json.loads((self.root / craft.FILENAME).read_bytes()))

    def test_icon_validation(self):
        for child in ('<script/>', '<path onclick="x"/>', '<image href="file"/>',
                      '<path fill="url(https://example.org)"/>'):
            with self.assertRaises(ValueError):
                ssm_icons.validate(('<svg xmlns="http://www.w3.org/2000/svg">'+child+'</svg>').encode(), ".svg")

    def test_reject_broken_references(self):
        self.put("GameType", "leaf", Tags=["ARCHIVED"])
        with self.assertRaisesRegex(ValueError, "missing item"):
            craft.compile_catalog(self.root)

    def test_reject_circular_unlock(self):
        self.put("Skills", "basics", Skill={"Name": "Basics", "UnlockedBySkill":
                 {"Skill": "folding", "Level": 4}})
        with self.assertRaisesRegex(ValueError, "prerequisite"):
            craft.compile_catalog(self.root)
