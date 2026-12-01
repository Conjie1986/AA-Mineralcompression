from django.contrib.auth.models import User
from django.db import models


class General(models.Model):
    """Holds the app's permissions. No data."""

    class Meta:
        managed = False
        default_permissions = ()
        permissions = (("basic_access", "Can use the compression planner"),)


class EveType(models.Model):
    """An item we care about: compressed ores and the materials they refine into."""

    MINERAL_IDS = (34, 35, 36, 37, 38, 39, 40, 11399)

    id = models.PositiveIntegerField(primary_key=True)
    name = models.CharField(max_length=200, db_index=True)
    group_id = models.PositiveIntegerField(default=0)
    volume = models.FloatField(default=0, help_text="m³ per unit")
    portion_size = models.PositiveIntegerField(
        default=1, help_text="Units needed for one reprocessing batch"
    )
    is_compressed_ore = models.BooleanField(default=False, db_index=True)
    track_price = models.BooleanField(
        default=False, db_index=True, help_text="Fetch market prices for this item"
    )
    enabled = models.BooleanField(
        default=True,
        help_text="Untick to stop the planner from ever suggesting this ore.",
    )
    price = models.FloatField(null=True, blank=True, help_text="ISK per unit")
    price_updated = models.DateTimeField(null=True, blank=True)

    class Meta:
        default_permissions = ()
        ordering = ("name",)

    def __str__(self):
        return self.name

    @property
    def is_mineral(self):
        return self.id in self.MINERAL_IDS


class TypeMaterial(models.Model):
    """What one reprocessing batch (portion_size units) of an ore gives at 100%."""

    eve_type = models.ForeignKey(EveType, on_delete=models.CASCADE, related_name="materials")
    material = models.ForeignKey(EveType, on_delete=models.CASCADE, related_name="+")
    quantity = models.PositiveIntegerField()

    class Meta:
        default_permissions = ()
        unique_together = (("eve_type", "material"),)

    def __str__(self):
        return f"{self.eve_type} -> {self.quantity} {self.material}"


class Blueprint(models.Model):
    """A manufacturing blueprint from the SDE (id = the blueprint's type id)."""

    id = models.PositiveIntegerField(primary_key=True)
    product = models.ForeignKey(EveType, on_delete=models.CASCADE, related_name="blueprints")
    product_quantity = models.PositiveIntegerField(default=1, help_text="Units made per run")

    class Meta:
        default_permissions = ()

    def __str__(self):
        return f"{self.product.name} Blueprint"


class BlueprintMaterial(models.Model):
    """Base (ME 0) quantity of a material needed for one run."""

    blueprint = models.ForeignKey(Blueprint, on_delete=models.CASCADE, related_name="materials")
    material = models.ForeignKey(EveType, on_delete=models.CASCADE, related_name="+")
    quantity = models.PositiveIntegerField()

    class Meta:
        default_permissions = ()
        unique_together = (("blueprint", "material"),)


class Plan(models.Model):
    """A saved calculation."""

    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name="+")
    name = models.CharField(max_length=100)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)
    needed_text = models.TextField(blank=True, default="")
    blueprint_settings = models.JSONField(
        default=dict, blank=True, help_text="Product, runs, ME, structure, rigs..."
    )
    have_text = models.TextField(blank=True, default="")
    yield_percent = models.FloatField()
    haul_isk_per_m3 = models.FloatField(default=0)
    allow_minerals = models.BooleanField(default=True)
    result = models.JSONField(default=dict)

    class Meta:
        default_permissions = ()
        ordering = ("-updated",)

    def __str__(self):
        return self.name
