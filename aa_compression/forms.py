from django import forms

from . import app_settings
from .core.blueprints import RIGS, SECURITY, STRUCTURES
from .core.planner import find_product

BLUEPRINT_FIELDS = (
    "product", "runs", "me", "structure", "rig", "security",
    "build_components", "component_me", "component_rig",
)


def _choices(table):
    return [(key, label) for key, (label, _value) in table.items()]

NEEDED_HELP = (
    "Paste the materials list from the industry window (Copy button), or one item per line, "
    "e.g. <code>Tritanium 1000000</code>. Anything that can't come from ore is listed separately."
)


class PlanForm(forms.Form):
    name = forms.CharField(
        max_length=100,
        required=False,
        label="Plan name",
        widget=forms.TextInput(attrs={"placeholder": "e.g. Moros #3"}),
    )
    # ---- blueprint (optional) ----
    product = forms.CharField(
        max_length=200,
        required=False,
        label="Build from blueprint",
        widget=forms.TextInput(attrs={"placeholder": "e.g. Moros", "list": "bp-options", "autocomplete": "off"}),
        help_text="Type the item you're building. Leave empty to only use the pasted list.",
    )
    runs = forms.IntegerField(label="Runs", min_value=1, max_value=100000, initial=1, required=False)
    me = forms.IntegerField(label="Blueprint ME", min_value=0, max_value=10, initial=10, required=False)
    structure = forms.ChoiceField(label="Built in", choices=_choices(STRUCTURES), initial="ec", required=False)
    rig = forms.ChoiceField(label="Material rig", choices=_choices(RIGS), initial="none", required=False)
    security = forms.ChoiceField(label="System security", choices=_choices(SECURITY), initial="null", required=False)
    build_components = forms.BooleanField(
        label="I build the components myself",
        required=False,
        initial=True,
        help_text="Breaks components (e.g. Capital Armor Plates) down into minerals using their blueprints.",
    )
    component_me = forms.IntegerField(
        label="Component blueprint ME", min_value=0, max_value=10, initial=10, required=False
    )
    component_rig = forms.ChoiceField(
        label="Material rig for components", choices=_choices(RIGS), initial="none", required=False
    )

    needed_text = forms.CharField(
        label="Extra materials (optional if you chose a blueprint)",
        required=False,
        help_text=NEEDED_HELP,
        widget=forms.Textarea(attrs={"rows": 10, "class": "font-monospace"}),
    )
    have_text = forms.CharField(
        label="Already in your hangar (optional)",
        required=False,
        help_text="Minerals or compressed ore you already have. Ore is counted as if refined.",
        widget=forms.Textarea(attrs={"rows": 4, "class": "font-monospace"}),
    )
    yield_percent = forms.FloatField(
        label="Your refining yield %",
        min_value=1,
        max_value=100,
        initial=app_settings.COMPRESSION_DEFAULT_YIELD_PERCENT,
        help_text="Shown in the in-game reprocessing window at your structure.",
    )
    haul_isk_per_m3 = forms.FloatField(
        label="Hauling cost (ISK per m³)",
        min_value=0,
        initial=app_settings.COMPRESSION_DEFAULT_HAUL_ISK_PER_M3,
        help_text="What it costs to move goods from market to your refinery. 0 to ignore.",
    )
    allow_minerals = forms.BooleanField(
        label="Allow topping up with minerals bought directly",
        required=False,
        initial=True,
        help_text="Lets the planner buy a mineral outright when that's cheaper than ore.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            w = field.widget
            if isinstance(w, forms.CheckboxInput):
                css = "form-check-input"
            elif isinstance(w, forms.Select):
                css = "form-select"
            else:
                css = "form-control"
            w.attrs["class"] = (w.attrs.get("class", "") + " " + css).strip()
        self.fields["yield_percent"].widget.attrs["step"] = "0.01"

    def clean(self):
        data = super().clean()
        product = (data.get("product") or "").strip()
        if product:
            found = find_product(product)
            if not found:
                self.add_error("product", f"No blueprint found for '{product}'. Pick one from the list.")
            else:
                data["product"] = found.name
        elif not (data.get("needed_text") or "").strip():
            raise forms.ValidationError("Choose a blueprint or paste a list of materials.")
        defaults = {"runs": 1, "me": 10, "structure": "ec", "rig": "none", "security": "null",
                    "component_me": 10, "component_rig": "none"}
        for key, value in defaults.items():
            if data.get(key) in (None, ""):
                data[key] = value
        return data

    def blueprint_settings(self):
        data = self.cleaned_data
        if not data.get("product"):
            return {}
        return {key: data.get(key) for key in BLUEPRINT_FIELDS}
