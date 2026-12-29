"""Compile extracted SEED definitions shared by TacoSeed (https://seed.tacobuild.com/).

SEED game images and data are the property of Klang. Supply your own local
snapshot. From the checkout run python ssm_crafting.py game_data --docker
or pass --directory DIR for a native server (DIR contains the SSM database).
Re-run after updating the extracted files. ZIP archives are never opened.
"""
import argparse
from collections import defaultdict
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import ssm_icons

FILENAME = "crafting-catalog.json"
EXCLUDE = {"ABSTRACT", "TEST", "ARCHIVED", "DISABLED"}


def merge(parent, child):
    """Fill missing properties only. Lists, zeroes and explicit nulls replace defaults."""
    if isinstance(parent, dict) and isinstance(child, dict):
        return {**parent, **{k: merge(parent.get(k), value) for k, value in child.items()}}
    return child


def records(root, group, removed):
    folder = root / "staticdata" / "repositories" / group / "entries"
    entries = {}
    for path in sorted(folder.glob("*.json")):
        if path.relative_to(root).as_posix() in removed:
            continue
        entry = json.loads(path.read_text(encoding="utf-8-sig"))
        key = entry["Identifier"]
        if key in entries:
            raise ValueError(f"Duplicate identifier in {group}: {key}")
        entries[key] = entry
    if not entries:
        raise ValueError(f"Missing {group} entries")

    @lru_cache(None)
    def resolve(key):
        record = entries[key]
        parent = record.get("ParentIdentifier")
        if not parent:
            return record
        if parent not in entries:
            raise ValueError(f"Missing parent {parent} of {key}")
        return merge(resolve(parent), record)

    for key, entry in entries.items():
        if EXCLUDE.isdisjoint(entry.get("Tags", [])):
            yield key, resolve(key)


def compile_catalog(root):
    manifest = root / "DELETED_FILES.txt"
    lines = manifest.read_text(encoding="utf-8-sig").splitlines() if manifest.exists() else []
    removed = {x.strip().replace("\\", "/") for x in lines}
    artwork = ssm_icons.Artwork(root, removed)
    version = re.search(r"release/([\d.]+)", lines[0]) if lines else None
    catalog = {"version": version[1] if version else None, "items": {}, "skills": {}, "recipes": []}
    skills = catalog["skills"]
    for key, entry in records(root, "Skills", removed):
        skill = entry.get("Skill")
        if not skill:
            continue
        # Only the explicit unlock relationship defines the progression graph.
        req = skill.get("UnlockedBySkill") or {}
        skills[key] = dict(name=skill["Name"], id=entry["UniqueId"],
                           icon=artwork.lookup(skill.get("IconPath")),
                           category=skill.get("SkillCategory", "Other").removesuffix("_Category").replace("_", " "),
                           description=skill.get("Description"), max=skill.get("MaxLevel"),
                           xp=skill.get("BaseExperiencePerSimHour"),
                           bonus=entry.get("SkillSpeedBonus", {}).get("SpeedBonusPerLevel"),
                           parent=req.get("Skill"), level=req.get("Level"))
    for key in skills:
        seen = set()
        while key:
            if key in seen or key not in skills:
                raise ValueError(f"Invalid skill prerequisite: {key}")
            seen.add(key)
            key = skills[key]["parent"]

    def add_check(outcome, **source):
        # Outcome checks, training XP and prerequisites are independent links.
        outcome = outcome or {}
        skill = skills.get(outcome.get("ImpactedBySkill"))
        stats = [outcome.get(f"ImpactedByStat{i}") for i in (1, 2)]
        if skill and any(stats):
            skill.setdefault("checks", []).append(dict(stats=list(dict.fromkeys(filter(None, stats))), **source))

    # Older snapshots can omit Activities. An outcome check alone does not
    # establish that performing the activity awards experience.
    if any((root / "staticdata/repositories/Activities/entries").glob("*.json")):
        activities = defaultdict(set)
        tagged = defaultdict(set)
        for _, entry in records(root, "Activities", removed):
            target = (entry.get("ActivityCharacterOutcomes") or {}).get("ImpactedBySkill")
            info = entry.get("ActivityInfo") or {}
            name = info.get("Name") or info.get("Verb")
            if not name:
                continue
            name = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name.strip())
            for tag in (entry.get("ActivityTagsInfo") or {}).get("Tags", []):
                if tag.startswith("AT_INTR_"):
                    tagged[tag.removeprefix("AT_INTR_").replace("_", " ").title()].add(name)
            if target in skills:
                activities[target].add(name)
                add_check(entry["ActivityCharacterOutcomes"], activity=name)
        for key, names in activities.items():
            skills[key]["activities"] = sorted(names, key=str.casefold)
        if tagged:
            catalog["interestActivities"] = {key: sorted(names, key=str.casefold)
                                             for key, names in sorted(tagged.items())}

    tags = defaultdict(list)
    items = catalog["items"]
    for key, entry in records(root, "GameType", removed):
        info = entry.get("Info", {})
        group = entry.get("GameCategory", {}).get("Category", "")
        if not info.get("Name") or not (group or "ItemProperties" in entry or "Production" in entry
                                         or "BookEducationOutcomes" in entry):
            continue
        parts = group.split("_")[2:]
        category = parts[0].title() if parts else "Other"
        if "RemedyTreatmentOutcomes" in entry:
            category = "Remedies"
        item = dict(name=info["Name"], id=entry["UniqueId"], category=category,
                    icon=artwork.lookup(entry.get("Icon", {}).get("Default")),
                    subtype=" ".join(parts[1:]).title(), description=info.get("Description"),
                    volume=entry.get("ItemProperties", {}).get("Volume"),
                    uses=entry.get("Durability", {}).get("BaseMaxUses"),
                    lifespan=entry.get("ItemAging", {}).get("LifespanSimDays"))
        if category == "Machines" or "Production" in entry:
            item["machine"] = True
        treatment = (entry.get("RemedyTreatmentOutcomes") or {}).get("ImpactedBySkill")
        if treatment in skills:
            item["treatmentSkill"] = treatment
            add_check(entry["RemedyTreatmentOutcomes"], treatment=key)
        book = entry.get("BookEducationOutcomes", {})
        if book.get("TargetSkill") in skills:
            item["book"] = dict(skill=book["TargetSkill"], low=book.get("MinLevelToUseBook"),
                                high=book.get("MaxTeachableLevel"))
        items[key] = item
        for tag in entry.get("GameTags", {}).get("Tags", []):
            tags[tag].append(key)

    for key, entry in records(root, "Schematics", removed):
        recipe = entry["Schematic"]
        timing = recipe.get("Process", {}).get("CraftingTime", {})
        skill = entry.get("SchematicProductionSkillRequirement", {})
        training = entry.get("SchematicProductionSkillXPContribution") or {}
        inputs = [[x["Resource"], x["Amount"]] for x in recipe.get("Inputs", [])]
        outputs = [[x["Resource"], x["Amount"], x["Probability"]] for x in recipe["Outputs"]["OutputList"]]
        for resource, qty, *_ in inputs + outputs:
            if resource not in items or not isinstance(qty, int) or qty <= 0:
                raise ValueError(f"Invalid quantity or missing item {resource} in {key}")
        stations = recipe.get("Machines", {}).get("CraftedBy", [])
        machines = sorted({m for tag in stations for m in tags[tag]})
        for m in machines:
            items[m]["machine"] = True
        add_check(entry.get("SchematicActivityOutcomes"), recipe=len(catalog["recipes"]))
        catalog["recipes"].append(dict(id=entry["UniqueId"], inputs=inputs, outputs=outputs,
            machines=machines, unresolved=[tag for tag in stations if not tags[tag]],
            manual=timing.get("ManualTimeInSeconds"), auto=timing.get("AutoTimeInSeconds"),
            skill=skill.get("Skill"), level=skill.get("Level"),
            trains=training.get("TrainedSkills") or [], xpMultiplier=training.get("ExperienceMultiplier")))
    # Optional player observations live separately from the extracted files.
    # Publish only the displayed names, links and concise effects to members.
    notes = root / "planner-interests.json"
    if notes.is_file():
        interests = {}
        for name, group in json.loads(notes.read_text(encoding="utf-8-sig")).items():
            perks = group["perks"]
            links = group["skills"]
            if (not isinstance(links, list) or not isinstance(perks, dict)
                    or any(not isinstance(s, str) or not s.strip() or len(s) > 100
                           for s in [name, *links, *perks])
                    or any(not isinstance(effect, str) or len(effect) > 256 for effect in perks.values())):
                raise ValueError("Invalid interest or perk in planner-interests.json")
            interests[name] = dict(skills=links, perks=perks)
            if "contributors" in group:
                tasks = group["contributors"]
                if not isinstance(tasks, list) or any(not isinstance(t, str) or not t.strip()
                                                      or len(t) > 256 for t in tasks):
                    raise ValueError("Invalid contributing activities")
                interests[name]["contributors"] = list(dict.fromkeys(t.strip() for t in tasks))
                if "variants" in group:
                    variants = group["variants"]
                    if not isinstance(variants, dict) or any(
                            task not in tasks or type(n) is not int or n < 2 for task, n in variants.items()):
                        raise ValueError("Invalid contributor variant count")
                    interests[name]["variants"] = variants
        catalog["interests"] = interests
    catalog["_artwork"] = artwork.payload
    return catalog


def install(directory, data):
    if not all(data.get(key) for key in ("skills", "items", "recipes")):
        raise ValueError("Empty or incomplete crafting catalog")
    # Publish new content-addressed files before swapping the catalog. Keep old
    # images available for browsers still using the previous snapshot.
    data = data.copy()
    payload = data.pop("_artwork", {})
    for group in ("items", "skills"):
        for record in data[group].values():
            if record.get("icon") and record["icon"] not in payload:
                raise ValueError("Missing catalog icon")
    ssm_icons.install(directory, payload)
    with tempfile.NamedTemporaryFile(dir=directory, delete=False, mode="w", encoding="utf8") as tmp:
        json.dump(data, tmp, allow_nan=False, separators=(",", ":"))
    os.replace(tmp.name, directory / FILENAME)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, nargs="?")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--directory", type=Path)
    mode.add_argument("--docker", action="store_true")
    mode.add_argument("--install", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.install:
        install(Path("/data"), json.load(sys.stdin))
        return
    if not args.source:
        parser.error("Provide the directory with the extracted game data")
    data = compile_catalog(args.source)
    if args.docker:
        subprocess.run(["docker", "compose", "exec", "-T", "seed", "python", "-m",
                        "ssm_crafting", "--install"], input=json.dumps(data, allow_nan=False).encode(), check=True)
    else:
        install(args.directory, data)
    print("Installed", len(data["items"]), "items,", len(data["skills"]), "skills,",
          len(data["recipes"]), "recipes,", len(data["_artwork"]), "icons")


if __name__ == "__main__":
    main()
