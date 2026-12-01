"""A-08 Watchlist (US-25): follow towns and monitoring sites, and see their latest status.

Only your own, by row-level security (0009, owner_only). Only towns of the county and monitoring sites can be followed.
Statuses come from validated readings only, in the words of P-06 (web.sites.status_phrase). Alerts are created by the
database once A-09 exists; until then the page says they aren't switched on (D133).
"""
from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from core.models import Locality, Notification, Site, Watch

from .analyze_views import _home_county, analyst_required
from .display import site_display_name
from .queries import town_nearest, town_status
from .sites import EASTERN, LABELS, agency_code, status_phrase

NOT_FOLLOWABLE = 'Choose a town or a monitoring site from the list.'


def _towns():
    return Locality.objects.filter(level='town', parent=_home_county())


def _sites():
    return Site.objects.filter(site_type__kind='monitoring', locality__in=_towns())


def _target(value):
    """{'locality': town} or {'site': site} for "town-<fips>" or "site-<id>", or None."""
    if '\x00' in value:   # the database refuses a NUL (%00) outright
        return None
    kind, _, key = value.partition('-')
    if kind == 'town':
        town = _towns().filter(fips=key).first()
        return {'locality': town} if town else None
    if kind == 'site' and key.isascii() and key.isdigit() and len(key) < 19:
        site = _sites().filter(pk=int(key)).first()
        return {'site': site} if site else None
    return None


def _said(target):
    """'the Town of Alfred' or a site's name, for messages."""
    return f'the Town of {target["locality"].name}' if 'locality' in target else site_display_name(target['site'].name)


def _back(request):
    """The page the button was on, if it is one of ours; else the watchlist."""
    url = request.POST.get('next', '')
    if url and '\x00' not in url and url_has_allowed_host_and_scheme(url, allowed_hosts={request.get_host()},
                                               require_https=request.is_secure()):
        return url
    return reverse('web:watchlist')


@require_POST
@analyst_required
def follow(request):
    target = _target(request.POST.get('target', ''))
    if target is None:
        messages.error(request, NOT_FOLLOWABLE)
        return redirect(_back(request))
    try:
        with transaction.atomic():
            Watch.objects.create(user=request.user, **target)
    except IntegrityError as refused:
        if 'watch_user_' not in str(refused):
            raise
        messages.info(request, f'You already follow {_said(target)}.')
    else:
        messages.success(request, f'Following {_said(target)}.')
    return redirect(_back(request))


@require_POST
@analyst_required
def unfollow(request, pk):
    watch = Watch.objects.select_related('locality', 'site').filter(pk=pk).first()   # row-level security: yours only
    if watch is None:
        raise Http404
    said = _said({'locality': watch.locality} if watch.locality_id else {'site': watch.site})
    watch.delete()
    messages.success(request, f'You no longer follow {said}.')
    return redirect(_back(request))


def _last_alert(where, name_site):
    """"2024-07-01 · Chloride", with " at <site>" for a town; None without one. Row-level security leaves only your own
    alerts, and only readings you may still see."""
    alert = (Notification.objects.filter(where).order_by('-created_at', '-pk')
             .values_list('observation__observed_at', 'observation__parameter__name', 'observation__site__name').first())
    if alert is None:
        return None
    observed, measure, site = alert
    text = f'{observed.astimezone(EASTERN).date().isoformat()} · {measure}'
    return f'{text} at {site_display_name(site)}' if name_site else text


def _town_row(watch, followed_sites):
    town = watch.locality
    count = _sites().filter(locality=town).count()
    row = {'name': f'Town of {town.name}', 'url': reverse('web:town_detail', args=[town.fips]), 'sites': count,
           'is_town': True}
    if count:
        row.update(status=status_phrase(town_status(town.pk)),
                   alert=_last_alert(Q(observation__site__locality=town), name_site=True))
    else:
        nearest = town_nearest(town)
        row.update(status='No site', nearest=nearest if nearest['site_id'] else None,
                   nearest_followed=nearest['site_id'] in followed_sites)
    return row


def _site_row(watch):
    site = watch.site
    code = agency_code(site.source_site_id)
    return {'name': site_display_name(site.name), 'url': reverse('web:site_detail', args=[site.pk]), 'is_town': False,
            'caption': ' · '.join(filter(None, [LABELS.get(site.site_type_id, site.site_type_id), code])),
            'status': status_phrase(town_status(site.locality_id, site.pk)),
            'alert': _last_alert(Q(observation__site=site), name_site=False)}


def _picker():
    towns = _towns().order_by('name')
    sites = _sites().select_related('locality').order_by('name', 'pk')
    return {
        'id': 'pick-watch', 'name': 'target', 'label': 'Follow a town or monitoring site', 'multiple': False, 'max': 1,
        'noun': 'town or site', 'nouns': 'items', 'empty_label': 'Choose a town or site', 'help': '',
        'js_help': 'Type a town or site name, then press Enter.',
        'groups': [
            ('Towns', [{'value': f'town-{t.fips}', 'label': t.name, 'caption': 'Town', 'selected': False}
                       for t in towns]),
            ('Monitoring sites', [{'value': f'site-{s.pk}', 'label': site_display_name(s.name),
                                   'caption': f'Town of {s.locality.name}', 'selected': False} for s in sites]),
        ],
    }


@analyst_required
def watchlist(request):
    """The list, newest first. Row-level security leaves only your own."""
    watches = list(Watch.objects.select_related('locality', 'site').order_by('-created_at', '-pk'))
    followed_sites = {w.site_id for w in watches if w.site_id}
    rows = [{'pk': w.pk, **(_town_row(w, followed_sites) if w.locality_id else _site_row(w))} for w in watches]
    return render(request, 'alerts/watchlist.html', {'rows': rows, 'pick': _picker()})
