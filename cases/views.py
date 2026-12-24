import csv
import json
import secrets
from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.core.paginator import Paginator
from django.db import DatabaseError, transaction
from django.db.models import Count, OuterRef, Subquery, Value
from django.db.models.functions import Coalesce
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_POST

from .forms import Filters, ReviewForm
from .models import Decision, Visitor
from .scoring import contributions, current_model

EVALUATION = json.loads((settings.BASE_DIR / "reports/evaluation.json").read_text())


def workspace(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if settings.DEMO:
            if "workspace" not in request.session:
                if request.method != "GET":
                    return HttpResponse("Session expired. Reload the queue.", status=403)
                request.session["workspace"] = secrets.token_hex(16)
            reviewer = "demo:" + request.session["workspace"]
        elif request.user.is_authenticated:
            reviewer = f"user:{request.user.pk}"
        else:
            return redirect_to_login(request.get_full_path())
        return view(request, reviewer, *args, **kwargs)

    return wrapped


def history(reviewer, visitor):
    return Decision.objects.filter(reviewer=reviewer, visitor=visitor)


def queue(reviewer):
    previous = history(reviewer, OuterRef("pk")).values("state")[:1]
    return Visitor.objects.annotate(
        status=Coalesce(Subquery(previous), Value(Decision.State.OPEN))
    )


def filtered(items, form):
    params = form.cleaned_data
    if params["q"]:
        items = items.filter(reference__icontains=params["q"])
    if params["tier"]:
        items = items.filter(tier=params["tier"])
    if params["state"]:
        items = items.filter(status=params["state"])
    order = {
        "lowest": ("score", "reference"),
        "reference": ("reference",),
        "": ("-score", "reference"),
    }
    return items.order_by(*order[params["sort"]])


def summary(items):
    tiers = dict(items.order_by().values_list("tier").annotate(n=Count("pk")))
    states = dict(items.order_by().values_list("status").annotate(n=Count("pk")))
    total = sum(tiers.values())
    open_count = states.get("open", 0)
    return {
        "total": total,
        "high": tiers.get("high", 0),
        "medium": tiers.get("medium", 0),
        "low": tiers.get("low", 0),
        "open": open_count,
        "completed": total - open_count,
        "priorities": states.get("priority", 0),
        "watched": states.get("watch", 0),
        "reviewed_pct": round(100 * (total - open_count) / total) if total else 0,
    }


def url_for_queue(request):
    query = request.GET.copy()
    query.pop("page", None)
    return query.urlencode()


@require_GET
@workspace
def dashboard(request, reviewer):
    items = queue(reviewer)
    form = Filters(request.GET)
    valid = form.is_valid()
    subset = filtered(items, form) if valid else items.none()
    page = Paginator(subset, 10).get_page(request.GET.get("page"))
    return render(
        request,
        "cases/dashboard.html",
        {
            "summary": summary(items),
            "form": form,
            "page": page,
            "query": url_for_queue(request),
            "demo": settings.DEMO,
            "section": "queue",
            "labels": dict(Decision.State.choices),
        },
        status=200 if valid else 400,
    )


@require_GET
@workspace
def export(request, reviewer):
    form = Filters(request.GET)
    if not form.is_valid():
        return HttpResponse("Invalid filters", status=400)
    items = filtered(queue(reviewer), form)
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="retention-queue.csv"'
    writer = csv.writer(response)
    # Import accepts uppercase references only. No free-text cells in exports.
    writer.writerow(["reference", "score", "risk_tier", "review_status", "model_version"])
    for row in items.iterator(chunk_size=500):
        writer.writerow(
            [row.reference, round(row.score, 6), row.tier, row.status, row.model_version]
        )
    return response


def return_to(request):
    target = request.GET.get("back", "/")
    if target.split("?")[0] == reverse("queue") and url_has_allowed_host_and_scheme(
        target, {request.get_host()}, require_https=request.is_secure()
    ):
        return target
    return reverse("queue")


@require_GET
@workspace
def detail(request, reviewer, reference):
    visitor = get_object_or_404(queue(reviewer), pk=reference)
    decisions = history(reviewer, visitor)
    latest = decisions.first()
    form = ReviewForm(
        initial={
            "state": visitor.status if latest else Decision.State.WATCH,
            "reason": latest.reason if latest else Decision.Reason.OTHER,
            "revision": latest.revision if latest else 0,
        }
    )
    return render(
        request,
        "cases/detail.html",
        {
            "visitor": visitor,
            "terms": contributions(visitor.features),
            "history": decisions[:10],
            "form": form,
            "intercept": current_model().intercept,
            "back": return_to(request),
            "demo": settings.DEMO,
            "section": "queue",
        },
    )


@require_POST
@workspace
def decide(request, reviewer, reference):
    form = ReviewForm(request.POST)
    if not form.is_valid():
        return render(
            request,
            "cases/problem.html",
            {"reference": reference, "problem": "Choose a valid status and reason."},
            status=400,
        )
    data = form.cleaned_data
    with transaction.atomic():
        visitor = get_object_or_404(Visitor.objects.select_for_update(), pk=reference)
        latest = history(reviewer, visitor).first()
        if data["revision"] != (latest.revision if latest else 0):
            return render(
                request,
                "cases/problem.html",
                {
                    "reference": reference,
                    "problem": "This review changed in another tab. Load the latest version before saving.",
                },
                status=409,
            )
        Decision.objects.create(
            visitor=visitor,
            reviewer=reviewer,
            revision=data["revision"] + 1,
            state=data["state"],
            reason=data["reason"],
        )
    messages.success(
        request, f"{reference} saved as {Decision.State(data['state']).label.lower()}."
    )
    return redirect(return_to(request))


@require_GET
def methodology(request):
    capacity = EVALUATION["capacity"]
    choices = [row["percent"] for row in capacity["logistic"]]
    requested = request.GET.get("budget", "10")
    if requested not in {str(p) for p in choices}:
        return HttpResponse("Unknown review budget", status=400)
    index = choices.index(int(requested))
    rows = [
        {"label": label, **capacity[key][index]}
        for label, key in [
            ("Recency only", "recency_only"),
            ("Logistic regression", "logistic"),
            ("Random forest", "random_forest"),
        ]
    ]
    return render(
        request,
        "cases/model.html",
        {
            "study": EVALUATION,
            "demo": settings.DEMO,
            "section": "model",
            "rows": rows,
            "choices": choices,
            "selected": int(requested),
            "served": rows[1],
        },
    )


@require_GET
def health(request):
    try:
        ready = Visitor.objects.filter(model_version=current_model().version).exists()
    except DatabaseError:
        ready = False
    return JsonResponse(
        {"status": "ready" if ready else "unavailable"}, status=200 if ready else 503
    )
