from datetime import date,time
from decimal import Decimal
from collections import Counter
import re
from django.test import TestCase,override_settings
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.db import IntegrityError,transaction
from django.db import connection
from django.test.utils import CaptureQueriesContext
from .models import Employee,Course,Training,TrainingGroup,EvaluationCycle,AuditEvent
from .analytics import statistics
from .ux_presentation import display_rows
from .formative_journey import context,canonical_rows
from .scheduling import save_group
from .attendance_template import make_workbook
from . import attendance_import
from openpyxl import load_workbook
from io import BytesIO

@override_settings(PMF_VALIDATION_ENABLED=False,PMF_HISTORICAL_ENABLED=False)
class FormativeJourneyTests(TestCase):
    def setUp(self):
        self.employee=Employee.objects.create(number='JOURNEY-TEST',name='Pessoa de ensaio')
        self.course=Course.objects.create(title='Comunicação e Segurança',area='Segurança')
        self.staff=get_user_model().objects.create_user('journey-owner',is_staff=True,is_superuser=True)
        self.client.force_login(self.staff)
        self.url=reverse('employee_data',args=[self.employee.pk])

    def row(self,year=2026,day=1,hours=7,present=1,obtained=None,**kw):
        start=date(year,1,day)
        values=dict(employee=self.employee,course=self.course,title=self.course.title,area='Segurança',start=start,end=start,days=1,hours_per_day=hours,attendance=present,attendance_confirmed=True,status='Concluído',source_data={'_attendance_import_v1':{'source_sha256':'SYNTHETIC','hours':str(hours),'dates':[str(start)],'row':{'employee':self.employee.pk,'marks':['P' if present else 'A'],'certificate':obtained}}})
        values.update(kw);return Training.objects.create(**values)

    def journey(self,params=None):
        return context(params or {},display_rows(self.employee.trainings.select_related('evaluation','reaction','document_state','course','group').all()))

    def group(self,day=1):
        d=date(2026,1,day)
        return save_group(self.course.pk,dict(dates=[d],start=d,end=d,trainer='Formador de ensaio',provider='EPAL',location='Local de ensaio',capacity=10,hours_per_day=Decimal(7),break_hours=Decimal(1),start_time=time(8),end_time=time(16)),actor=self.staff.username)

    def test_empty_worker_is_independent_of_performance(self):
        page=self.client.get(self.url)
        self.assertEqual(page.status_code,200)
        self.assertEqual(page.context['stats']['total'],0)
        self.assertIsNone(page.context['stats']['attendance'])
        self.assertContains(page,'Ainda não existem formações registadas')
        self.assertContains(page,'A — Percurso Formativo 360º')
        self.assertEqual(EvaluationCycle.objects.count(),0)

    def test_shared_six_and_seven_hour_calculations_and_certificate_states(self):
        self.row(hours=6,obtained=True,certificate_issued=True,certified=False)
        self.row(day=2,hours=7,obtained=False,certificate_issued=False,certified=False)
        j=self.journey();self.assertEqual(j['stats']['hours'],13)
        self.assertEqual(j['stats']['attendance'],100)
        self.assertEqual(j['stats']['certificates_obtained'],1)
        self.assertEqual(j['stats']['certificates_issued'],1)
        self.assertEqual(j['stats']['certificates_reported'],0)
        self.assertEqual(j['stats']['certification']['to_deliver'],1)
        self.assertEqual(j['annual'][0]['hours'],13)
        self.assertEqual(j['stats'],statistics(j['rows']))

    def test_unknown_is_not_zero_and_confirmed_zero_is_valid(self):
        r=self.row(attendance_confirmed=False);j=self.journey()
        self.assertIsNone(j['annual'][0]['hours']);self.assertIsNone(j['rows'][0].journey_attendance)
        self.assertFalse(j['issued_known']);self.assertFalse(j['delivered_known'])
        r.attendance_confirmed=True;r.attendance=0;r.save()
        j=self.journey();self.assertEqual(j['annual'][0]['hours'],0)
        self.assertEqual(j['stats']['attendance'],0)

    def test_filters_ignore_case_and_accents_and_sort_dates(self):
        self.row(year=2025);self.row(year=2026,day=2)
        j=self.journey({'formacao':'COMUNICACAO','ano':'2025','categoria':'seguranca','ordem':'antigas'})
        self.assertEqual(j['count'],1);self.assertEqual(j['rows'][0].start.year,2025)
        self.assertEqual(self.journey({'ordem':'antigas'})['rows'][0].start.year,2025)
        self.assertEqual(self.journey()['rows'][0].start.year,2026)
        self.assertEqual(self.journey({'ano':'invalid'})['count'],0)

    def test_complete_paginated_history_retains_exactly_eight_columns(self):
        for day in range(1,14):self.row(day=day)
        response=self.client.get(self.url)
        self.assertEqual(response.context['journey']['count'],13)
        self.assertEqual(len(response.context['trainings']),10)
        self.assertEqual(response.context['journey']['page'].paginator.num_pages,2)
        second=self.client.get(self.url,{'pagina':2})
        self.assertEqual(len(second.context['trainings']),3)
        html=response.content.decode().split('<table class="ficha-history-table">')[1].split('</table>')[0]
        self.assertEqual(html.count('<th '),8)
        self.assertContains(response,'Resultados das Formações')
        self.assertNotContains(response,'Mapa de competências técnicas')

    def test_only_real_years_no_synthetic_trend_and_annual_filter_links(self):
        self.row(year=2026)
        j=self.journey();self.assertEqual([x['year'] for x in j['annual']],[2026])
        self.assertIn('ano=2026',j['annual'][0]['url'])
        self.row(year=2024);self.assertEqual([x['year'] for x in self.journey()['annual']],[2024,2026])

    def test_new_group_participation_is_reflected_without_import_or_cache(self):
        self.row();self.assertEqual(self.journey()['count'],1)
        group=self.group(day=2)
        self.row(day=2,group=group);self.assertEqual(self.journey()['count'],2)

    def test_exact_import_replica_is_derived_once_originals_remain(self):
        group=self.group()
        row=self.row(group=group,source_key='replica-one')
        with self.assertRaises(IntegrityError),transaction.atomic():self.row(group=group,source_key='replica-two')
        row=display_rows([row])[0]
        j=context({},[row,row]);self.assertEqual(j['count'],1);self.assertEqual(len(j['duplicates']),1)
        self.assertEqual(Training.objects.count(),1)
        self.assertEqual(j['stats']['hours'],7)
        profile=self.client.get(self.url);pdf=self.client.get(reverse('employee_print',args=[self.employee.pk]))
        self.assertEqual(profile.context['stats']['total'],pdf.context['stats']['total'])

    def test_different_editions_and_conflicting_certificates_never_hidden(self):
        groups=[self.group(day=n) for n in [1,2]]
        self.row(group=groups[0]);self.row(group=groups[1],day=2);self.row(certificate_issued=True)
        j=self.journey();self.assertEqual(j['count'],3);self.assertEqual(j['duplicates'],[])

    def test_recorded_grade_does_not_become_validated_or_performance(self):
        self.row(grade=Decimal('15.80'))
        j=self.journey();self.assertEqual(j['rows'][0].ux_grade_label,'15.8/20')
        self.assertFalse(j['rows'][0].journey_grade_validated)
        self.assertEqual(EvaluationCycle.objects.count(),0)

    def test_read_only_queries_do_not_create_records_or_audit_events(self):
        self.row();before=list(Training.objects.values());audit=AuditEvent.objects.count()
        for data in [{},{'ano':'2026'},{'formacao':'nada'}]:self.assertEqual(self.client.get(self.url,data).status_code,200)
        self.assertEqual(before,list(Training.objects.values()));self.assertEqual(audit,AuditEvent.objects.count())

    def test_existing_permissions_are_preserved_and_tabs_do_not_grant_access(self):
        reader=get_user_model().objects.create_user('journey-reader');self.client.force_login(reader)
        response=self.client.get(self.url);self.assertEqual(response.status_code,200)
        self.assertNotContains(response,'B — Avaliação 360º de Desempenho')
        self.assertEqual(self.client.get(reverse('evaluation_profile',args=[self.employee.pk])).status_code,403)
        self.client.logout();self.assertEqual(self.client.get(self.url).status_code,302)

    def test_filtered_empty_keeps_existing_history_distinct(self):
        self.row();response=self.client.get(self.url,{'formacao':'Não existe'})
        self.assertContains(response,'Sem formações correspondentes aos filtros')
        self.assertEqual(response.context['journey']['all_count'],1)

    def test_cross_year_discloses_start_year_basis(self):
        self.row(year=2025,end=date(2026,1,1))
        response=self.client.get(self.url);self.assertContains(response,'não representam uma repartição diária pelos anos')

    def test_search_uses_catalogue_code_even_when_source_code_is_empty(self):
        self.course.code='CAT-360';self.course.save()
        self.row(source_course_code='')
        self.assertEqual(self.journey({'formacao':'cat-360'})['count'],1)
        self.assertEqual(self.journey({'formacao':'COMUNICACAO'})['count'],1)
        self.course.code='';self.course.internal_code='INT-360';self.course.save()
        self.assertEqual(self.journey({'formacao':'int-360'})['count'],1)

    def test_timeline_attendance_uses_same_confirmed_basis_as_card(self):
        source={'_EPAL_CONSOLIDATED_FACTS':{'absent_count':0,'attendance_percent':'75',
            'attended_hours':'21','total_hours':'21','grades':[]}}
        self.row(days=4,present=3,source_data=source)
        j=self.journey()
        self.assertEqual(j['stats']['attendance'],100)
        self.assertEqual(j['rows'][0].journey_attendance,j['stats']['attendance'])
        self.assertTrue(j['rows'][0].journey_attendance_differs)

    @override_settings(PMF_ATTENDANCE_IMPORT_ENABLED=True)
    def test_approved_attendance_import_refreshes_journey_and_repeat_is_idempotent(self):
        group=self.group()
        before=self.client.get(self.url);self.assertEqual(before.context['journey']['count'],0)
        book=load_workbook(BytesIO(make_workbook(group,people=[self.employee])))
        sheet=book['Assiduidade'];sheet['C5']='P';sheet['D5']='Sim';sheet['E5']='ENSAIO'
        stream=BytesIO();book.save(stream)
        payload=attendance_import.parse_file(stream.getvalue(),group)
        proposal=attendance_import.preview(self.staff,group,payload)
        first=attendance_import.apply(self.staff,group.pk,payload,proposal['token'])
        repeated=attendance_import.apply(self.staff,group.pk,payload,proposal['token'])
        self.assertEqual(first['created'],1);self.assertEqual(repeated['created'],0)
        after=self.client.get(self.url)
        self.assertEqual(after.context['journey']['count'],1)
        self.assertEqual(after.context['stats']['hours'],7)
        self.assertEqual(after.context['stats']['certificates_obtained'],1)
        self.assertEqual(after.context['stats']['certificates_issued'],0)
        self.assertEqual(after.context['stats']['certificates_reported'],0)
        self.assertEqual(EvaluationCycle.objects.count(),0)

    def test_query_count_does_not_grow_per_participation(self):
        self.row()
        with CaptureQueriesContext(connection) as small:self.client.get(self.url)
        for year in [2024,2025]:
            for day in range(1,26):self.row(year=year,day=day)
        with CaptureQueriesContext(connection) as large:response=self.client.get(self.url)
        self.assertEqual(response.context['journey']['count'],51)
        tables=Counter(re.search(r'FROM "([^"]+)"',q['sql']).group(1) if re.search(r'FROM "([^"]+)"',q['sql']) else q['sql'][:40] for q in large)
        audit=Counter(q['sql'][-240:] for q in large if 'FROM "training_auditevent"' in q['sql'])
        self.assertLessEqual(len(large),len(small)+10,str(tables)+' '+str(audit))
        self.assertLessEqual(len(large),60)
