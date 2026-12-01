"""A-06 Saved comparisons (US-12): save an A-05 comparison, then list, open, rename or delete it.

Only your own, by row-level security (0009, owner_only): another person's comparison is simply not found, for an Admin
too. A saved comparison keeps the towns in the order picked (the order of its SavedComparisonLocality rows), the
measure, raw or per km², and for exceedances the dates. The provisional switch is never saved (D46).
"""
from urllib.parse import urlencode

from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models import Prefetch
from django.http import QueryDict
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from core.models import SavedComparison, SavedComparisonLocality

from .analyze_views import (COMPARE_MEASURES, FIRST_DAY, _home_county, analyst_required, compare_filters,
                            export_hidden, period_text)
from .sites import EASTERN

NAME_LENGTH = SavedComparison._meta.get_field('name').max_length
FILTER_KEYS = ('town', 'measure', 'basis', 'from', 'to')


def _name(request):
    """(name, error) from the form."""
    name = ' '.join(request.POST.get('name', '').split())
    if '\x00' in name:   # the database can't store it, and Django only checks this in a forms.CharField
        return name.replace('\x00', ''), 'The name contains a character that can’t be saved.'
    if not name:
        return name, 'Give the comparison a name.'
    if len(name) > NAME_LENGTH:
        return name, f'Use {NAME_LENGTH} characters or fewer.'
    return name, None


def _taken(error, name):
    if 'saved_comparison_name_uniq' not in str(error):
        raise error
    return f'You already have a comparison called “{name}”.'


def _filters_only(params):
    kept = QueryDict(mutable=True)
    for key in FILTER_KEYS:
        if key in params:
            kept.setlist(key, params.getlist(key))
    return kept


def _create(user, name, filters):
    with transaction.atomic():
        saved = SavedComparison.objects.create(
            user=user, name=name, measure=filters['measure'], basis=filters['basis'],
            # A date left at its default is stored empty, so reopening later still runs up to that day. compare_filters
            # gives the defaults for every measure but exceedances, so only they store dates.
            period_start=filters['start'] if filters['start'] != FIRST_DAY else None,
            period_end=filters['end'] if filters['end'] != filters['today'] else None)
        for town in filters['towns']:   # one at a time: the order of the ids is the order picked
            SavedComparisonLocality.objects.create(saved_comparison=saved, locality=town)


@require_http_methods(['GET', 'POST'])
@analyst_required
def new(request):
    """Save: the dialog on A-05 posts here; a GET is the same form as a page, for browsers without JavaScript. Filters
    that can't be compared go back to A-05, which says what is wrong."""
    params = _filters_only(request.POST if request.method == 'POST' else request.GET)
    filters, errors = compare_filters(params, _home_county())
    back = f'{reverse("web:analyze_compare")}?{params.urlencode()}'
    if errors or not filters['towns']:
        return redirect(back)
    name, error = '', None
    if request.method == 'POST':
        name, error = _name(request)
        if not error:
            try:
                _create(request.user, name, filters)
            except IntegrityError as refused:
                error = _taken(refused, name)
            else:
                messages.success(request, f'Saved “{name}”.')
                return redirect('web:saved')
    return render(request, 'analyze/saved_form.html', {
        'title': 'Save comparison', 'what': filters['label'], 'name': name, 'error': error, 'back': back,
        'action': reverse('web:saved_new'), 'hidden': export_hidden(params), 'button': 'Save', 'max': NAME_LENGTH})


def _row(saved):
    towns = [link.locality for link in saved.savedcomparisonlocality_set.all()]
    query = [('town', t.fips) for t in towns] + [('measure', saved.measure), ('basis', saved.basis)]
    if saved.period_start:
        query.append(('from', saved.period_start.isoformat()))
    if saved.period_end:
        query.append(('to', saved.period_end.isoformat()))
    what = dict(COMPARE_MEASURES).get(saved.measure, saved.measure)
    if saved.basis == 'per_km2':
        what += ' per km²'
    if saved.measure == 'exceedances':
        today = saved.created_at.astimezone(EASTERN).date()
        if saved.period_end:
            what += f' · {period_text(saved.period_start or FIRST_DAY, saved.period_end, today)}'
        else:
            start = saved.period_start
            what += f' · {start.isoformat() if start else FIRST_DAY.year} to today'
    elif saved.basis == 'raw':
        what += ' · raw counts'
    return {'pk': saved.pk, 'name': saved.name, 'towns': ', '.join(t.name for t in towns), 'what': what,
            'saved': saved.created_at.astimezone(EASTERN).date().isoformat(),
            'url': f'{reverse("web:analyze_compare")}?{urlencode(query)}'}


@analyst_required
def saved_list(request):
    """The list, newest first. Row-level security leaves only your own."""
    links = SavedComparisonLocality.objects.select_related('locality').order_by('id')
    rows = SavedComparison.objects.prefetch_related(
        Prefetch('savedcomparisonlocality_set', queryset=links)).order_by('-created_at', '-pk')
    return render(request, 'analyze/saved_list.html', {'rows': [_row(s) for s in rows], 'max': NAME_LENGTH})


@require_http_methods(['GET', 'POST'])
@analyst_required
def rename(request, pk):
    saved = get_object_or_404(SavedComparison, pk=pk)
    name, error = saved.name, None
    if request.method == 'POST':
        name, error = _name(request)
        if not error:
            saved.name = name
            try:
                with transaction.atomic():
                    saved.save(update_fields=['name'])
            except IntegrityError as refused:
                error = _taken(refused, name)
            else:
                messages.success(request, f'Renamed to “{name}”.')
                return redirect('web:saved')
    return render(request, 'analyze/saved_form.html', {
        'title': 'Rename comparison', 'name': name, 'error': error, 'back': reverse('web:saved'),
        'action': request.path, 'button': 'Rename', 'max': NAME_LENGTH})


@require_http_methods(['GET', 'POST'])
@analyst_required
def delete(request, pk):
    """GET asks; only a POST deletes."""
    saved = get_object_or_404(SavedComparison, pk=pk)
    if request.method == 'POST':
        name = saved.name
        saved.delete()
        messages.success(request, f'Deleted “{name}”.')
        return redirect('web:saved')
    return render(request, 'analyze/saved_delete.html', {'saved': saved})
