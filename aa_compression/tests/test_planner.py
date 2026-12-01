"""Tests. The ore numbers below are made-up test fixtures, not game data -
real yields are loaded from the SDE by `compression_load_sde`."""

import csv
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth.models import Permission, User
from django.test import TestCase
from django.urls import reverse

from allianceauth.eveonline.models import EveCharacter

from ..core.blueprints import JobSettings, job_materials
from ..core.optimizer import Candidate, optimize
from ..core.parser import parse_items
from ..core.planner import build_plan
from ..core.sde import load_sde
from ..models import EveType, Plan

GROUPS = [
    {"groupID": 462, "categoryID": 25, "groupName": "Veldspar"},
    {"groupID": 460, "categoryID": 25, "groupName": "Scordite"},
    {"groupID": 461, "categoryID": 25, "groupName": "Pyroxeres"},
    {"groupID": 18, "categoryID": 4, "groupName": "Mineral"},
]
TYPES = [
    # typeID, groupID, typeName, volume, portionSize, published
    (34, 18, "Tritanium", 0.01, 1, 1),
    (35, 18, "Pyerite", 0.01, 1, 1),
    (36, 18, "Mexallon", 0.01, 1, 1),
    (37, 18, "Isogen", 0.01, 1, 1),
    (38, 18, "Nocxium", 0.01, 1, 1),
    (39, 18, "Zydrine", 0.01, 1, 1),
    (40, 18, "Megacyte", 0.01, 1, 1),
    (11399, 18, "Morphite", 0.01, 1, 1),
    (1230, 462, "Veldspar", 0.1, 100, 1),
    (62516, 462, "Compressed Veldspar", 0.001, 100, 1),
    (28432, 462, "Batch Compressed Veldspar", 15.0, 1, 1),
    (90001, 460, "Compressed Scordite", 0.0015, 100, 1),
    (90002, 461, "Compressed Pyroxeres", 0.003, 100, 1),
    (90003, 461, "Compressed Unpublished Ore", 0.003, 100, 0),
    # fake ship + component + their blueprints
    (91000, 485, "Test Dread", 1000.0, 1, 1),
    (91001, 105, "Test Dread Blueprint", 0.01, 1, 1),
    (91010, 873, "Capital Test Plates", 10.0, 1, 1),
    (91011, 105, "Capital Test Plates Blueprint", 0.01, 1, 1),
    (91020, 1136, "Special Widget", 1.0, 1, 1),
]
BP_PRODUCTS = [
    # typeID (blueprint), activityID, productTypeID, quantity
    (91001, 1, 91000, 1),
    (91011, 1, 91010, 1),
]
BP_MATERIALS = [
    # typeID (blueprint), activityID, materialTypeID, quantity
    (91001, 1, 91010, 20),   # 20 plates per dread
    (91001, 1, 91020, 3),    # widgets: not buildable, not refinable
    (91001, 1, 34, 1000),
    (91011, 1, 34, 2000),    # each plate: 2000 trit, 500 pye
    (91011, 1, 35, 500),
    (91011, 8, 36, 99999),   # not manufacturing - ignored
]
MATERIALS = [
    (62516, 34, 400),
    (28432, 34, 400),
    (90001, 34, 150),
    (90001, 35, 90),
    (90002, 35, 90),
    (90002, 36, 30),
    (90003, 34, 9999),
]
PRICES = {34: 4.0, 35: 7.0, 36: 50.0, 62516: 1.5, 90001: 1.6, 90002: 3.0}


def write_sde(folder):
    with open(Path(folder) / "invGroups.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["groupID", "categoryID", "groupName"])
        w.writeheader()
        w.writerows(GROUPS)
    with open(Path(folder) / "invTypes.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["typeID", "groupID", "typeName", "volume", "portionSize", "published"])
        w.writerows(TYPES)
    with open(Path(folder) / "invTypeMaterials.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["typeID", "materialTypeID", "quantity"])
        w.writerows(MATERIALS)
    with open(Path(folder) / "industryActivityProducts.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["typeID", "activityID", "productTypeID", "quantity"])
        w.writerows(BP_PRODUCTS)
    with open(Path(folder) / "industryActivityMaterials.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["typeID", "activityID", "materialTypeID", "quantity"])
        w.writerows(BP_MATERIALS)


def fake_fetch(type_ids):
    return {i: PRICES[i] for i in type_ids if i in PRICES}


class ParserTests(TestCase):
    def test_formats(self):
        text = (
            "Item\tRequired\tAvailable\n"
            "Tritanium\t1,000,000\t0\n"
            "Pyerite 250000\n"
            "Mexallon x 1.500\n"
            "2000 Isogen\n"
            "tritanium 5\n"
            "Capital Armor Plates\t12\n"
            "complete nonsense\n"
        )
        items, bad = parse_items(text)
        self.assertEqual(items["Tritanium"], 1_000_005)
        self.assertEqual(items["Pyerite"], 250_000)
        self.assertEqual(items["Mexallon"], 1_500)
        self.assertEqual(items["Isogen"], 2_000)
        self.assertEqual(items["Capital Armor Plates"], 12)
        self.assertEqual(bad, ["complete nonsense"])


class OptimizerTests(TestCase):
    def test_picks_cheapest_and_covers_need(self):
        cands = [
            Candidate(1, "Ore A", 1.0, 0.001, 100, {34: 400}),
            Candidate(2, "Ore B", 1.0, 0.001, 100, {34: 100, 35: 100}),
            Candidate(34, "Tritanium", 10.0, 0.01, 1, {34: 1}, refined=False),
        ]
        res = optimize({34: 10_000, 35: 1_000}, cands, 0.9)
        self.assertTrue(res.ok)
        got = {m["id"]: m["produced"] for m in res.materials}
        self.assertGreaterEqual(got[34], 10_000)
        self.assertGreaterEqual(got[35], 1_000)
        for p in res.purchases:
            self.assertEqual(p["units"] % (100 if p["refined"] else 1), 0)

    def test_hauling_makes_ore_win(self):
        cands = [
            Candidate(1, "Ore A", 4.5, 0.001, 100, {34: 400}),  # 450 ISK -> 360 trit at 90%
            Candidate(34, "Tritanium", 1.0, 0.01, 1, {34: 1}, refined=False),
        ]
        cheap_haul = optimize({34: 36_000}, cands, 0.9, haul_isk_per_m3=0)
        self.assertEqual([p["name"] for p in cheap_haul.purchases], ["Tritanium"])
        pricey_haul = optimize({34: 36_000}, cands, 0.9, haul_isk_per_m3=1_000)
        self.assertEqual([p["name"] for p in pricey_haul.purchases], ["Ore A"])


class BlueprintMathTests(TestCase):
    def test_formula(self):
        full = JobSettings(me=10, structure="ec", rig="t2", security="null")
        self.assertEqual(job_materials({34: 200}, 10, full), {34: 1693})
        self.assertEqual(job_materials({34: 100}, 1, JobSettings(me=10, structure="ec")), {34: 90})
        # never less than one per run
        self.assertEqual(job_materials({34: 1}, 5, full), {34: 5})
        self.assertEqual(job_materials({34: 100}, 1, JobSettings(me=0, structure="station")), {34: 100})


@patch("aa_compression.core.prices.fetch_prices", side_effect=fake_fetch)
class PlannerTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        write_sde(self.tmp.name)
        load_sde(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_sde_filters(self, _):
        ores = set(EveType.objects.filter(is_compressed_ore=True).values_list("name", flat=True))
        self.assertEqual(ores, {"Compressed Veldspar", "Compressed Scordite", "Compressed Pyroxeres"})

    def test_build_plan(self, _):
        plan = build_plan(
            "Tritanium\t1000000\nPyerite 200000\nMexallon 20000\nCapital Armor Plates 10",
            have_text="Pyerite 10000\nCompressed Veldspar 1000",
            yield_percent=90.6,
        )
        self.assertTrue(plan["ok"], plan.get("message"))
        produced = {m["name"]: m["produced"] for m in plan["materials"]}
        needed = {m["name"]: m["needed"] for m in plan["materials"]}
        self.assertEqual(needed["Pyerite"], 190_000)
        self.assertEqual(needed["Tritanium"], 1_000_000 - 3624)  # 10 batches * 400 * 0.906
        for name in needed:
            self.assertGreaterEqual(produced[name], needed[name])
        self.assertIn("Compressed", plan["multibuy"])
        self.assertEqual(plan["other_multibuy"], "Capital Armor Plates\t10")
        for line in plan["multibuy"].splitlines():
            name, qty = line.split("\t")
            self.assertTrue(qty.isdigit())

    def test_disabled_ore_not_used(self, _):
        EveType.objects.filter(name="Compressed Veldspar").update(enabled=False)
        plan = build_plan("Tritanium 100000", allow_minerals=False)
        self.assertNotIn("Compressed Veldspar", plan["multibuy"])

    def test_views(self, _):
        user = User.objects.create_user("pilot", password="pw")
        user.user_permissions.add(Permission.objects.get(codename="basic_access"))
        char = EveCharacter.objects.create(
            character_id=90000001, character_name="Test Pilot",
            corporation_id=98000001, corporation_name="Test Corp", corporation_ticker="TEST",
        )
        user.profile.main_character = char
        user.profile.save()
        self.client.force_login(user)
        r = self.client.get(reverse("aa_compression:index"))
        self.assertEqual(r.status_code, 200)
        r = self.client.post(
            reverse("aa_compression:index"),
            {"name": "Moros", "needed_text": "Tritanium 500000\nPyerite 100000",
             "yield_percent": "90.6", "haul_isk_per_m3": "0", "allow_minerals": "on"},
        )
        plan = Plan.objects.get()
        self.assertRedirects(r, reverse("aa_compression:plan", args=[plan.pk]))
        r = self.client.get(reverse("aa_compression:plan", args=[plan.pk]))
        self.assertContains(r, "Shopping list")
        self.assertContains(r, "Compressed")
        r = self.client.post(reverse("aa_compression:plan_recalculate", args=[plan.pk]))
        self.assertEqual(r.status_code, 302)
        r = self.client.get(reverse("aa_compression:plan_edit", args=[plan.pk]))
        self.assertContains(r, "Tritanium 500000")
        r = self.client.post(reverse("aa_compression:plan_delete", args=[plan.pk]))
        self.assertFalse(Plan.objects.exists())

    def test_no_permission(self, _):
        user = User.objects.create_user("nobody", password="pw")
        self.client.force_login(user)
        r = self.client.get(reverse("aa_compression:index"))
        self.assertNotEqual(r.status_code, 200)


@patch("aa_compression.core.prices.fetch_prices", side_effect=fake_fetch)
class BlueprintPlanTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        write_sde(self.tmp.name)
        load_sde(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_blueprints_loaded_and_priced_flags(self, _):
        from ..models import Blueprint
        self.assertEqual(Blueprint.objects.count(), 2)
        self.assertFalse(EveType.objects.get(id=91010).track_price)
        self.assertTrue(EveType.objects.get(id=34).track_price)

    def test_build_components(self, _):
        settings = {"product": "test dread blueprint", "runs": 2, "me": 10, "structure": "station",
                    "rig": "none", "security": "high", "build_components": True,
                    "component_me": 0, "component_rig": "none"}
        plan = build_plan(blueprint=settings, yield_percent=100, allow_minerals=False)
        self.assertTrue(plan["ok"], plan.get("message"))
        bp = plan["blueprint"]
        self.assertEqual(bp["product"], "Test Dread")
        # dread x2 at ME10: plates 36, trit 1800, widgets 6
        top = {m["name"]: m["quantity"] for m in bp["jobs"][0]["materials"]}
        self.assertEqual(top, {"Capital Test Plates": 36, "Special Widget": 6, "Tritanium": 1800})
        # 36 plates at ME0: 72000 trit + 18000 pye; plus 1800 trit from the dread itself
        needed = {m["name"]: m["needed"] for m in plan["materials"]}
        self.assertEqual(needed, {"Tritanium": 73800, "Pyerite": 18000})
        self.assertEqual(plan["other_multibuy"], "Special Widget\t6")
        self.assertIn("Capital Test Plates\t36", bp["component_multibuy"])

    def test_buy_components(self, _):
        settings = {"product": "Test Dread", "runs": 1, "me": 0, "structure": "station",
                    "rig": "none", "security": "high", "build_components": False}
        plan = build_plan(blueprint=settings)
        other = {r["name"]: r["quantity"] for r in plan["other_items"]}
        self.assertEqual(other, {"Capital Test Plates": 20, "Special Widget": 3})
        self.assertEqual({m["name"]: m["needed"] for m in plan["materials"]}, {"Tritanium": 1000})

    def test_unknown_blueprint(self, _):
        plan = build_plan(blueprint={"product": "Nope"})
        self.assertFalse(plan["ok"])

    def test_view_with_blueprint_and_search(self, _):
        user = User.objects.create_superuser("boss", password="pw")
        char = EveCharacter.objects.create(
            character_id=90000002, character_name="Boss", corporation_id=98000001,
            corporation_name="Test Corp", corporation_ticker="TEST",
        )
        user.profile.main_character = char
        user.profile.save()
        self.client.force_login(user)
        r = self.client.get(reverse("aa_compression:blueprint_search"), {"q": "dread"})
        self.assertEqual(r.json()["results"], ["Test Dread"])
        r = self.client.post(reverse("aa_compression:index"), {
            "product": "Test Dread", "runs": "1", "me": "10", "structure": "ec", "rig": "t2",
            "security": "null", "build_components": "on", "component_me": "10", "component_rig": "t2",
            "needed_text": "", "yield_percent": "90.6", "haul_isk_per_m3": "0", "allow_minerals": "on",
        })
        plan = Plan.objects.get()
        self.assertEqual(plan.name, "Test Dread x1")
        r = self.client.get(reverse("aa_compression:plan", args=[plan.pk]))
        self.assertContains(r, "Job breakdown")
        r = self.client.get(reverse("aa_compression:plan_edit", args=[plan.pk]))
        self.assertContains(r, 'value="Test Dread"')
        # bad blueprint name -> form error, no plan
        r = self.client.post(reverse("aa_compression:index"), {
            "product": "Nothing Real", "runs": "1", "yield_percent": "90", "haul_isk_per_m3": "0",
        })
        self.assertContains(r, "No blueprint found")
        # neither blueprint nor list
        r = self.client.post(reverse("aa_compression:index"), {"yield_percent": "90", "haul_isk_per_m3": "0"})
        self.assertContains(r, "Choose a blueprint or paste")
