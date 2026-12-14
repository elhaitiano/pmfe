"""Read-only journey projection. All KPI calculations remain in the shared services."""
from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
import unicodedata
from urllib.parse import urlencode
from django.core.paginator import Paginator
from .analytics import statistics, document_value
from .operational_kpis import attendance_summary, certificate_obtained


def normalized(value):
    return ''.join(c for c in unicodedata.normalize('NFKD', str(value or '')).casefold() if not unicodedata.combining(c))


def canonical_rows(rows):
    """Do not count a repeated ORM object twice; never infer a historical merge.

    Canonical bindings/exclusions are already handled by history_queryset and
    display_rows. The existing DB constraint prevents two participations of
    the same employee in one group. Ambiguous distinct records stay visible.
    """
    selected=[];duplicates=[];seen=set()
    for row in rows:
        if row.pk in seen:
            duplicates.append({'record':row.pk,'canonical':row.pk});continue
        seen.add(row.pk)
        selected.append(row)
    return selected,duplicates


def certificate_state(row):
    obtained=certificate_obtained(row)
    issued=document_value(row,'issued')
    delivered=True if row.delivery_reported else document_value(row,'learner_delivered')
    pending=[]
    if obtained is True and issued is False:pending.append('Emissão pendente')
    if issued is True and delivered is False:pending.append('Entrega pendente')
    return {'obtained':obtained,'issued':issued,'delivered':delivered,
        'eligible':bool(row.operational.get('eligible_count')),
        'pending':pending,'unknown':obtained is None or issued is None or delivered is None}


def context(params, all_rows):
    # The caller supplies exactly the same history selection/canonical display
    # projection as the existing individual record; no additional ORM records.
    all_rows,duplicates=canonical_rows(list(all_rows))
    query=str(params.get('formacao','')).strip()[:160]
    year=str(params.get('ano','')).strip()
    category=str(params.get('categoria','')).strip()
    order=params.get('ordem','recentes')
    if order not in ('recentes','antigas'):order='recentes'
    years=sorted({r.start.year for r in all_rows if r.start},reverse=True)
    categories=sorted({r.area or 'Sem categoria' for r in all_rows},key=normalized)
    def searchable(row):
        course=row.course if row.course_id else None
        return normalized(' '.join([getattr(row,'ux_title',row.title),row.source_course_code or '',course.code if course else '',course.internal_code if course else '']))
    rows=[r for r in all_rows if (not query or normalized(query) in searchable(r))
        and (not year or r.start and str(r.start.year)==year)
        and (not category or normalized(r.area or 'Sem categoria')==normalized(category))]
    rows.sort(key=lambda r:(r.start or date.min,r.end or date.min,r.pk),reverse=order=='recentes')
    stats=statistics(rows)
    attendance=attendance_summary(rows)
    hours=attendance.hours_by_participation
    annual=defaultdict(list);areas=defaultdict(list)
    for row in rows:
        row.journey_certificate=certificate_state(row)
        row.journey_hours=hours.get(row.pk)
        pair=attendance.attendance_pairs.get(row.pk)
        # Use the same verified hours numerator/denominator as the main card,
        # including consolidated records with a distinct historical duration.
        row.journey_attendance=(pair[0]*100/pair[1]).quantize(Decimal('.01'),rounding=ROUND_HALF_UP) if pair and pair[1] else None
        recorded_attendance=row.attendance_percent
        row.journey_attendance_differs=bool(recorded_attendance is not None and row.journey_attendance is not None
            and abs(recorded_attendance-row.journey_attendance)>=Decimal('.1'))
        evaluation=getattr(row,'evaluation',None)
        row.journey_grade_validated=bool(evaluation and evaluation.validation=='Validado'
            and evaluation.validated_grade==row.grade and evaluation.validated_result==row.result and row.status=='Concluído')
        annual[row.start.year if row.start else None].append(row)
        areas[row.area or 'Sem categoria'].append(row)
    state={k:v for k,v in [('formacao',query),('ano',year),('categoria',category),('ordem',order)] if v}
    def link(**changes):
        values={**state,**changes};return '?'+urlencode({k:v for k,v in values.items() if v not in (None,'')})
    annual_data=[]
    for key,group in sorted(annual.items(),key=lambda p:p[0] or 0):
        known=[hours[r.pk] for r in group if r.pk in hours]
        annual_data.append({'year':key,'label':key or 'Sem data','count':len(group),
            'hours':sum(known,Decimal(0)) if known else None,'unknown_hours':len(group)-len(known),
            'url':link(ano=key or '',pagina=None)})
    count_max=max((a['count'] for a in annual_data),default=1)
    hours_max=max((a['hours'] or Decimal(0) for a in annual_data),default=Decimal(0))
    for item in annual_data:
        item['count_width']=item['count']*100/count_max
        item['hours_width']=float(item['hours']*100/hours_max) if item['hours'] is not None and hours_max else 0
    category_data=[{'label':name,'count':len(group),'url':link(categoria=name,pagina=None)} for name,group in sorted(areas.items(),key=lambda p:normalized(p[0]))]
    for item in category_data:item['width']=item['count']*100/len(rows) if rows else 0
    page=Paginator(rows,10).get_page(params.get('pagina'))
    return {'rows':rows,'stats':stats,'page':page,'years':years,'categories':categories,
        'query':query,'year':year,'category':category,'order':order,'annual':annual_data,'areas':category_data,
        'duplicates':duplicates,'issued_known':any(r.journey_certificate['issued'] is not None for r in rows),
        'delivered_known':any(r.journey_certificate['delivered'] is not None for r in rows),
        'filtered':bool(query or year or category),'all_count':len(all_rows),'count':len(rows),
        'previous_url':link(pagina=page.previous_page_number()) if page.has_previous() else None,
        'next_url':link(pagina=page.next_page_number()) if page.has_next() else None,
        'cross_year':any(r.start and r.end and r.start.year!=r.end.year for r in rows)}
