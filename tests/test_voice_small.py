"""Contract between the playable RF-D factory package and SMALL."""

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from check_rf_d_playable_voice import (
    AREA, CONTROL_LAYOUT, PLUGIN_ID, SMALL_INTERFACE, package_template, parameter_schema,
)
from check_rf_d_voice_presets import FEATURES, prepare_catalog


def factory_schema():
    return parameter_schema(
        bank=True, emphasis=True, modulation=True, performance=True, external=True,
        feedback=True, output=True, monitor=True, control_inputs=True,
        left_hand=True, polyphony=True,
    )


class SmallInterfaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = factory_schema()
        cls.ui = json.loads(SMALL_INTERFACE.read_text(encoding="utf8"))
        cls.controls = {p["id"]: p for p in cls.schema["parameters"]}

    def test_only_the_factory_package_includes_the_interface(self):
        AREA.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=AREA) as temporary:
            for factory in (False, True):
                catalog, _ = prepare_catalog(self.schema, FEATURES if factory else FEATURES - {"factory"})
                destination = Path(temporary) / ("factory" if factory else "legacy")
                package_template(destination, self.schema, catalog, "0.0.0", bank=True,
                                 external=True, programs=True, factory=factory)
                file = destination / "metadata/small.json"
                self.assertEqual(file.exists(), factory)
                if factory:
                    self.assertEqual(file.read_bytes(), SMALL_INTERFACE.read_bytes())
                    self.assertEqual(self.ui["plugin_id"], PLUGIN_ID)

    def test_browser_uses_factory_ids_and_all_declared_controls_exist(self):
        catalog, _ = prepare_catalog(self.schema, FEATURES)
        self.assertEqual([item["program"] for item in self.ui["programs"]["items"]],
                         [program["id"] for program in catalog["presets"]])
        presented = [(page["page"], control["parameter"]) for page in self.ui["pages"]
                     for control in page["controls"]]
        self.assertCountEqual(presented, [(p["page"], p["id"]) for p in self.controls.values()])
        for item in self.ui["menu"]["items"]:
            if item["target"].startswith("page:"):
                self.assertIn((item["target"][5:], item["parameter"]), presented)
                self.assertFalse(self.controls[item["parameter"]]["flags"].get("read_only", False))

    def test_optical_variants_have_distinct_drawings_and_preserve_aspect(self):
        from xml.etree import ElementTree

        for symbol in self.ui["symbols"]:
            with self.subTest(symbol=symbol["id"]):
                drawings = [symbol[size] for size in ("small", "medium", "large")]
                self.assertEqual(len(set(drawings)), 3)
                ratios = set()
                for svg in drawings:
                    view_box = ElementTree.fromstring(svg).attrib["viewBox"]
                    _, _, width, height = map(float, view_box.split())
                    ratios.add(width / height)
                self.assertEqual(len(ratios), 1)

    def test_instrument_sections_use_editable_factory_parameters(self):
        home = self.ui["home"]
        self.assertEqual(home["layout"], "instrument")
        mixer, *sections = home["sections"]
        self.assertEqual(len(sections), 11)
        for section in home["sections"]:
            for binding in section["controls"]:
                descriptor = self.controls[binding["parameter"]]
                self.assertFalse(descriptor["flags"].get("read_only", False))
                if "choice_labels" in binding:
                    self.assertEqual(len(binding["choice_labels"]), len(descriptor["kind"]["choices"]))
        for index, row in enumerate(mixer["illustration_rows"]):
            self.assertEqual(row["enabled_by"], mixer["controls"][index * 2]["parameter"])
            self.assertEqual(row["parameter"], sections[index]["controls"][0]["parameter"])
        for section, prefix in zip(sections[5:7], ["filter", "loudness"]):
            self.assertEqual(section["diagram"], "ads")
            self.assertEqual([item["parameter"] for item in section["controls"][:3]],
                             [prefix + "_" + phase for phase in ["attack", "decay", "sustain"]])

    def test_waveforms_follow_each_oscillator_and_its_mixer_switch(self):
        symbols = {"Triangle": "@triangle", "Saw–Triangle": "@hybrid", "Sawtooth": "@saw",
                   "Reverse Sawtooth": "@reverse", "Square": "@square",
                   "Wide Pulse": "@wide", "Narrow Pulse": "@narrow"}
        mixer = self.ui["home"]["sections"][0]
        self.assertEqual(mixer["diagram"], "oscillator_mixer")
        rows = mixer["illustration_rows"]
        self.assertEqual(len(rows), 3)
        for index, row in enumerate(rows, start=1):
            wave = f"osc{index}_wave"
            switch = f"osc{index}_enabled"
            self.assertEqual(row, {"parameter": wave, "enabled_by": switch})
            self.assertEqual(self.controls[switch]["kind"]["type"], "boolean")
            design = next(control for page in self.ui["pages"] for control in page["controls"]
                          if control["parameter"] == wave)
            choices = self.controls[wave]["kind"]["choices"]
            self.assertEqual(design["frames"], [symbols[choice["name"]] for choice in choices])

    def test_stage_actions_follow_factory_switches_and_preserve_the_trigger_release(self):
        layout = json.loads(CONTROL_LAYOUT.read_text(encoding="utf8"))
        slots = {s["slot"]: s for s in layout["slots"]}
        actions = self.ui["actions"]
        self.assertEqual(len({a["id"] for a in actions}), 20)
        for index, action in enumerate(actions):
            with self.subTest(action=action["id"]):
                parameter = self.controls[action["parameter"]]
                self.assertFalse(parameter["flags"].get("read_only", False))
                kind = parameter["kind"]
                if "cycle" in action:
                    self.assertEqual([step["choice"] for step in action["cycle"]],
                                     [option["value"] for option in kind["choices"]])
                if index % 10 >= 8:
                    continue
                slot = slots[f"switch-{index // 10 + 1}.{index % 10 + 1}"]
                self.assertEqual(action["parameter"], slot["parameter_id"])
                self.assertEqual(action.get("momentary", False), slot["mode"]["kind"] == "hold")
                if kind["type"] == "float":
                    self.assertEqual((action["value"], action["off_value"]),
                                     (slot["mode"]["first"], slot["mode"]["second"]))
        self.assertEqual(actions[16]["parameter"], "external_s_trigger")
        self.assertTrue(actions[16]["momentary"])


if __name__ == "__main__":
    unittest.main()
