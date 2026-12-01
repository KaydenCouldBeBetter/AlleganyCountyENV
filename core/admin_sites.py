"""S-07 Sites list and S-08 add or change a site (US-16; docs/session-11-sites.md), for Stewards and Admins.

The database decides what may be saved: the town comes from the location (site_set_locality), a point outside every town
is refused, Stewards write only in their towns (row-level security) and a water class needs a citation. The forms say
so first, in S-08's words. Three kinds of site:

- Entered by hand (Manual entry source) monitoring sites: everything but the source can be edited.
- Imported monitoring sites: only the water class and its citation; the next import would undo anything else.
- Pressure sites (wells, spills, cleanup sites): view only.

A save writes only what the person changed, compared with what the form showed when it was opened, so it never puts
back a value that someone else or an importer has changed since.
"""
from django import forms
from django.conf import settings
from django.contrib import admin
from django.contrib.gis.geos import Point
from django.db import connection
from django.db.models import Count

from accounts.staff import database_role
from web.queries import town_outlines

from .models import DataSource, Locality, Site, SiteType, WaterClass
from .refusals import sqlstate
from .staff_access import RoleModelAdmin

GROUNDWATER_TYPE, GROUNDWATER_CLASS = 'groundwater_well', 'GA'  # 6 NYCRR 701.15: all fresh groundwater is class GA
COORDINATE_DECIMALS = 6  # about 0.1 m


def staff_towns(request):
    """The towns a Steward is assigned (a county assignment covers its towns), by name: app_localities()."""
    with connection.cursor() as cursor:
        cursor.execute('SELECT app_localities()')
        ids = cursor.fetchone()[0] or []
    return Locality.objects.filter(pk__in=ids, level='town').order_by('name')


def town_of(point):
    """The town the database will give a site at `point` (the same test as the site_set_locality trigger), or None."""
    return Locality.objects.filter(level='town', boundary__covers=point).order_by('pk').first()


def is_manual(site):
    return site.data_source.name == DataSource.MANUAL


def is_monitoring(site):
    return site.site_type.kind == 'monitoring'


class WaterClassChoice(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f'{obj.code}: {obj.description}'


class ClassificationForm(forms.ModelForm):
    """The water class and citation: all that can be changed on an imported site, and part of every other form."""
    water_class = WaterClassChoice(
        WaterClass.objects.order_by('code'), required=False, label='Water class',
        help_text='Decides which 6 NYCRR Part 703 standards apply.')

    class Meta:
        model = Site
        fields = ('water_class', 'water_class_citation')
        labels = {'water_class_citation': 'Citation'}
        help_texts = {'water_class_citation': 'Required when a class is set: the Part 800-941 section that classifies '
                                              'this stream (for groundwater, 6 NYCRR 701.15).'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Each field carries the value it was shown with, so `changed_data` means "changed by this person" even if
        # the row has changed since the form was opened.
        for field in self.fields.values():
            field.show_hidden_initial = True

    def site_type_code(self, cleaned):
        return self.instance.site_type_id

    def clean(self):
        cleaned = super().clean()
        water_class, citation = cleaned.get('water_class'), cleaned.get('water_class_citation')
        if water_class and not citation:
            self.add_error('water_class_citation', 'Give the section that sets this class.')
        kind = self.site_type_code(cleaned)
        if water_class and kind:
            if kind == GROUNDWATER_TYPE and water_class.code != GROUNDWATER_CLASS:
                self.add_error('water_class', 'A groundwater well can only be class GA (6 NYCRR 701.15).')
            elif kind != GROUNDWATER_TYPE and water_class.code == GROUNDWATER_CLASS:
                self.add_error('water_class', 'Class GA is for groundwater. Choose a stream class.')
        return cleaned


class SiteForm(ClassificationForm):
    """Add or change a site entered by hand."""
    latitude = forms.FloatField(min_value=-90, max_value=90, help_text='Decimal degrees, WGS 84.',
                                widget=forms.NumberInput(attrs={'step': 'any'}))
    longitude = forms.FloatField(min_value=-180, max_value=180, help_text='West of Greenwich is negative.',
                                 widget=forms.NumberInput(attrs={'step': 'any'}))
    request = None  # set by SiteAdmin.get_form

    class Meta(ClassificationForm.Meta):
        fields = ('name', 'site_type', 'source_site_id', 'water_class', 'water_class_citation')
        labels = {**ClassificationForm.Meta.labels, 'site_type': 'Type', 'source_site_id': 'Source site ID'}
        help_texts = {**ClassificationForm.Meta.help_texts, 'source_site_id': 'Unique within Manual entry.'}

    def __init__(self, *args, **kwargs):
        if kwargs.get('instance') is not None and kwargs['instance'].pk:
            point = kwargs['instance'].location
            kwargs['initial'] = {'latitude': round(point.y, COORDINATE_DECIMALS),
                                 'longitude': round(point.x, COORDINATE_DECIMALS), **kwargs.get('initial', {})}
        super().__init__(*args, **kwargs)
        self.fields['site_type'].queryset = SiteType.objects.filter(kind='monitoring').order_by('name')

    def site_type_code(self, cleaned):
        site_type = cleaned.get('site_type')
        return site_type.code if site_type else None

    def clean_source_site_id(self):
        # Django skips the unique check because the source isn't a field of this form.
        value = self.cleaned_data['source_site_id']
        others = Site.objects.filter(data_source__name=DataSource.MANUAL, source_site_id=value)
        if others.exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError('Another site entered by hand already has this ID.')
        return value

    def location_changed(self):
        return not self.instance.pk or bool({'latitude', 'longitude'} & set(self.changed_data))

    def clean(self):
        cleaned = super().clean()
        latitude, longitude = cleaned.get('latitude'), cleaned.get('longitude')
        if latitude is None or longitude is None or not self.location_changed():
            return cleaned
        point = Point(longitude, latitude, srid=4326)
        town = town_of(point)
        if town is None:
            self.add_error(None, 'This location is outside every town in the database. The site wasn’t saved.')
            self.add_error('latitude', 'Choose a location inside a town.')
        elif self.request and database_role(self.request) == 'steward':
            mine = list(staff_towns(self.request))
            if town not in mine:
                assigned = ', '.join(t.name for t in mine) or 'none'
                self.add_error(None, f'This location is in the Town of {town.name}, which isn’t one of your assigned '
                                     f'towns ({assigned}). The site wasn’t saved. Ask an Admin to assign {town.name}, '
                                     'or choose a location in your towns.')
                self.add_error('latitude', 'Choose a location inside your towns.')
        cleaned['point'] = point
        return cleaned


class TownFilter(admin.SimpleListFilter):
    title = 'town'
    parameter_name = 'town'

    def lookups(self, request, model_admin):
        towns = staff_towns(request) if database_role(request) == 'steward' \
            else Locality.objects.filter(level='town').order_by('name')
        return [(str(t.pk), t.name) for t in towns]

    def queryset(self, request, queryset):
        value = self.value() or ''
        return queryset.filter(locality_id=int(value)) if value.isdigit() else queryset


class ClassFilter(admin.SimpleListFilter):
    title = 'water class'
    parameter_name = 'class'

    def lookups(self, request, model_admin):
        return [('yes', 'Has a class'), ('no', 'No class yet')]

    def queryset(self, request, queryset):
        if self.value() == 'yes':
            return queryset.filter(water_class__isnull=False)
        if self.value() == 'no':  # only sites that could have one
            return queryset.filter(water_class__isnull=True, site_type__kind='monitoring')
        return queryset


@admin.register(Site)
class SiteAdmin(RoleModelAdmin):
    form = SiteForm
    change_form_template = 'admin/core/site/change_form.html'
    list_display = ('name', 'type_text', 'town_text', 'source_text', 'class_text', 'readings')
    list_display_links = ('name',)
    list_filter = (('site_type', admin.RelatedOnlyFieldListFilter), TownFilter, ClassFilter)
    search_fields = ('name', 'source_site_id')
    list_per_page = 50
    show_full_result_count = False
    actions = None

    view_roles = ('steward', 'admin')
    add_roles = ('steward', 'admin')
    change_roles = ('steward', 'admin')

    def get_queryset(self, request):
        sites = super().get_queryset(request).select_related('site_type', 'locality', 'data_source', 'water_class')
        if database_role(request) == 'steward':  # convenience; row-level security guards the writes
            sites = sites.filter(locality__in=staff_towns(request))
        return sites.annotate(reading_count=Count('observations')).order_by('name', 'pk')

    def has_change_permission(self, request, obj=None):
        # Pressure sites come from the DEC imports, with detail records this form doesn't have: view only.
        return super().has_change_permission(request, obj) and (obj is None or is_monitoring(obj))

    # --- the form ---------------------------------------------------------------------------------------
    def editable_fields(self, request, obj):
        allowed = self.has_change_permission(request, obj) if obj else self.has_add_permission(request)
        if not allowed:
            return ()
        if obj is None or is_manual(obj):
            return ('name', 'site_type', 'source_site_id', 'latitude', 'longitude', 'water_class', 'water_class_citation')
        return ('water_class', 'water_class_citation')

    def get_fieldsets(self, request, obj=None):
        editable = self.editable_fields(request, obj)

        def field(name, shown):
            return name if name in editable else shown

        location = [field('latitude', 'latitude_text'), field('longitude', 'longitude_text')]
        if obj and obj.location_precision == 'town':
            location = ['precision_text']  # the stored point is only a stand-in: never shown as a place (D67)
        sets = [('Site', {'fields': [field('name', 'name'), field('site_type', 'type_text'), 'source_text',
                                     field('source_site_id', 'source_site_id')]}),
                ('Location', {'fields': [*location, 'town_text']})]
        if obj is None or is_monitoring(obj):
            sets.append(('Water class', {'fields': [field('water_class', 'class_text'),
                                                    field('water_class_citation', 'water_class_citation')]}))
        return sets

    def get_readonly_fields(self, request, obj=None):
        editable = self.editable_fields(request, obj)
        return [name for _title, options in self.get_fieldsets(request, obj) for name in options['fields']
                if name not in editable]

    def get_form(self, request, obj=None, change=False, **kwargs):
        if obj is not None and not is_manual(obj):
            kwargs['form'] = ClassificationForm
        form = super().get_form(request, obj, change=change, **kwargs)
        form.request = request
        for name in ('site_type', 'water_class'):
            if name in form.base_fields:  # reference data is added on its own pages (S-14), not from here
                widget = form.base_fields[name].widget
                widget.can_add_related = widget.can_change_related = widget.can_view_related = False
        return form

    def save_model(self, request, obj, form, change):
        point = form.cleaned_data.get('point')
        if not change:
            obj.data_source = DataSource.objects.get(name=DataSource.MANUAL)
            obj.location = point
            obj.save(force_insert=True)
            return
        columns = [name for name in form.changed_data if name not in ('latitude', 'longitude')]
        if point is not None:
            obj.location = point
            columns.append('location')
        # Only these columns. A row that row-level security hides still raises (NotUpdated), as with force_update.
        obj.save(update_fields=columns)

    def refusal_message(self, request, error):
        said = str(error.__cause__ or '')
        if sqlstate(error) == '23505' and 'site_source_id_uniq' in said:
            return 'Another site entered by hand was just saved with this ID. Nothing was saved.'
        if sqlstate(error) == '23514' and 'site_water_class_needs_citation' in said:
            return 'A water class needs a citation. Nothing was saved.'
        return super().refusal_message(request, error)

    # --- pages ------------------------------------------------------------------------------------------
    def changelist_view(self, request, extra_context=None):
        return super().changelist_view(request, {'title': 'Sites', **(extra_context or {})})

    def render_change_form(self, request, context, add=False, change=False, form_url='', obj=None):
        county = Locality.objects.filter(level='county', fips=settings.HOME_COUNTY_FIPS).first()
        if county and not (obj and obj.location_precision == 'town'):
            context['pin_towns'] = town_outlines(county)
            # A view-only page has no latitude field to read the pin from.
            if obj and 'latitude' not in self.editable_fields(request, obj):
                context['pin_point'] = [obj.location.y, obj.location.x]
        return super().render_change_form(request, context, add=add, change=change, form_url=form_url, obj=obj)

    # --- columns and read-only values -------------------------------------------------------------------
    @admin.display(description='Type', ordering='site_type__name')
    def type_text(self, obj):
        return obj.site_type.name

    @admin.display(description='Town', ordering='locality__name')
    def town_text(self, obj):
        return obj.locality.name if obj and obj.pk else 'Set from the location when saved'

    @admin.display(description='Data source', ordering='data_source__name')
    def source_text(self, obj):
        return obj.data_source.name if obj and obj.pk else DataSource.MANUAL

    @admin.display(description='Water class', ordering='water_class__code')
    def class_text(self, obj):
        return obj.water_class.code if obj.water_class_id else '—'

    @admin.display(description='Readings', ordering='reading_count')
    def readings(self, obj):
        return f'{obj.reading_count:,}' if is_monitoring(obj) else '—'

    @admin.display(description='Latitude')
    def latitude_text(self, obj):
        return f'{obj.location.y:.{COORDINATE_DECIMALS}f}'

    @admin.display(description='Longitude')
    def longitude_text(self, obj):
        return f'{obj.location.x:.{COORDINATE_DECIMALS}f}'

    @admin.display(description='Location')
    def precision_text(self, obj):
        return 'Town only: the source names the town, not the place.'
