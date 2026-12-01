from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .core.planner import build_plan
from .forms import BLUEPRINT_FIELDS, PlanForm
from .models import Blueprint, EveType, Plan

PERM = "aa_compression.basic_access"

# Remembered between plans so you don't retype your setup every time.
STICKY = ("yield_percent", "haul_isk_per_m3", "allow_minerals")
STICKY_BP = ("me", "structure", "rig", "security", "build_components", "component_me", "component_rig")


def _initial_from_last_plan(user):
    last = Plan.objects.filter(owner=user).first()
    if not last:
        return {}
    initial = {key: getattr(last, key) for key in STICKY}
    for key in STICKY_BP:
        if key in (last.blueprint_settings or {}):
            initial[key] = last.blueprint_settings[key]
    return initial


def _run(plan):
    return build_plan(
        plan.needed_text,
        plan.have_text,
        plan.yield_percent,
        plan.haul_isk_per_m3,
        plan.allow_minerals,
        blueprint=plan.blueprint_settings or None,
    )


def _page(request, form, result=None):
    return render(
        request,
        "aa_compression/index.html",
        {
            "form": form,
            "result": result,
            "plans": Plan.objects.filter(owner=request.user)[:25],
            "ore_count": EveType.objects.filter(is_compressed_ore=True, enabled=True).count(),
            "blueprint_count": Blueprint.objects.count(),
        },
    )


@login_required
@permission_required(PERM)
def index(request):
    if request.method != "POST":
        return _page(request, PlanForm(initial=_initial_from_last_plan(request.user)))

    form = PlanForm(request.POST)
    if not form.is_valid():
        return _page(request, form)
    data = form.cleaned_data
    bp = form.blueprint_settings()
    default_name = f"{bp['product']} x{bp['runs']}" if bp else f"Plan {timezone.localtime():%Y-%m-%d %H:%M}"
    plan = Plan(
        owner=request.user,
        name=data["name"] or default_name,
        needed_text=data["needed_text"],
        have_text=data["have_text"],
        yield_percent=data["yield_percent"],
        haul_isk_per_m3=data["haul_isk_per_m3"],
        allow_minerals=data["allow_minerals"],
        blueprint_settings=bp,
    )
    result = _run(plan)
    if not result.get("ok"):
        return _page(request, form, result)
    plan.result = result
    plan.save()
    return redirect("aa_compression:plan", plan.pk)


@login_required
@permission_required(PERM)
def plan_detail(request, pk):
    plan = get_object_or_404(Plan, pk=pk, owner=request.user)
    return render(
        request,
        "aa_compression/plan.html",
        {"plan": plan, "result": plan.result, "plans": Plan.objects.filter(owner=request.user)[:25]},
    )


@login_required
@permission_required(PERM)
@require_POST
def plan_recalculate(request, pk):
    plan = get_object_or_404(Plan, pk=pk, owner=request.user)
    result = _run(plan)
    if result.get("ok"):
        plan.result = result
        plan.save()
        messages.success(request, "Recalculated with current prices.")
    else:
        messages.error(request, result.get("message") or "Recalculation failed.")
    return redirect("aa_compression:plan", plan.pk)


@login_required
@permission_required(PERM)
def plan_edit(request, pk):
    """Open the form pre-filled from an existing plan (saves as a new plan)."""
    plan = get_object_or_404(Plan, pk=pk, owner=request.user)
    initial = {
        "name": plan.name,
        "needed_text": plan.needed_text,
        "have_text": plan.have_text,
        "yield_percent": plan.yield_percent,
        "haul_isk_per_m3": plan.haul_isk_per_m3,
        "allow_minerals": plan.allow_minerals,
    }
    for key in BLUEPRINT_FIELDS:
        if key in (plan.blueprint_settings or {}):
            initial[key] = plan.blueprint_settings[key]
    return _page(request, PlanForm(initial=initial))


@login_required
@permission_required(PERM)
@require_POST
def plan_delete(request, pk):
    plan = get_object_or_404(Plan, pk=pk, owner=request.user)
    plan.delete()
    messages.info(request, f"Deleted {plan.name}.")
    return redirect("aa_compression:index")


@login_required
@permission_required(PERM)
def blueprint_search(request):
    """Autocomplete for the blueprint box: names starting with / containing the text."""
    q = (request.GET.get("q") or "").strip()
    if len(q) < 2:
        return JsonResponse({"results": []})
    qs = Blueprint.objects.select_related("product")
    starts = list(qs.filter(product__name__istartswith=q).values_list("product__name", flat=True)[:15])
    contains = list(
        qs.filter(product__name__icontains=q)
        .exclude(product__name__in=starts)
        .values_list("product__name", flat=True)[: 20 - len(starts)]
    )
    return JsonResponse({"results": sorted(starts) + sorted(contains)})
