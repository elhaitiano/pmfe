from datetime import date
from decimal import Decimal
from io import BytesIO
from django.test import TestCase,override_settings
from django.core.exceptions import ValidationError,PermissionDenied
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.urls import reverse
from openpyxl import load_workbook
from pypdf import PdfReader
from . import test_formation_surveys as fixtures
from . import formation_survey_service as service,formation_survey_workflow as flow
from .models import FormationSurvey,FormationSurveyResponse,FormationSurveyAggregate,AuditEvent,Employee
from .formation_survey_exports import export

@override_settings(PMF_VALIDATION_ENABLED=False,PMF_HISTORICAL_ENABLED=False,PMF_SIMPLIFIED_PLANNING_ENABLED=True)
class FormationWorkflowTests(TestCase):
    setUp=fixtures.FormationSurveyTests.setUp
    survey=fixtures.FormationSurveyTests.survey
    values=fixtures.FormationSurveyTests.values
    add=fixtures.FormationSurveyTests.add
    aggregate=fixtures.FormationSurveyTests.aggregate
    def test_background_report_context_without_user_keeps_existing_data(self):
        from types import SimpleNamespace
        data={'existing_indicator':23}
        self.assertIs(service.attach_context(SimpleNamespace(),data),data)
        self.assertEqual(data,{'existing_indicator':23})
    def fresh(self,s):return FormationSurvey.objects.select_related('group__course','questionnaire').get(pk=s.pk)
    def received(self,s,n):
        s=self.fresh(s);return flow.set_received(self.user,s.pk,n,s.revision,'Contagem conferida')
    def close(self,s,reason='Conferência das diferenças'):
        s=self.fresh(s);return flow.close(self.user,s.pk,flow.closure_token(self.user,s),True,True,reason)
    def post(self,s,**extra):
        d=dict(revision=0,state='completed',checked='on',q01=5,action='next',submission_token=flow.entry_token(self.user,s))
        d.update(extra);return self.client.post(reverse('formation_survey_entry',args=[s.pk]),d)
    def test_physical_count_is_not_assumed_from_roster(self):
        s=self.survey();self.assertIsNone(flow.progress(s)['physical_received']);self.assertEqual(flow.progress(s)['participants'],2)
    def test_received_introduced_confirmed_and_drafts_distinct(self):
        s=self.received(self.survey(),3);self.add(s);v=self.values('F2');v['state']='draft';service.save_entry(self.user,s.pk,v)
        p=flow.progress(self.fresh(s));self.assertEqual([p[k] for k in ['physical_received','introduced','confirmed','drafts','pending_confirmation','unentered']],[3,2,1,1,2,1])
    def test_first_next_form_preserves_group_and_clears_answers(self):
        s=self.survey();r=self.post(s);self.assertRedirects(r,reverse('formation_survey_entry',args=[s.pk]));self.assertEqual(s.responses.get().reference,'F0001')
        form=self.client.get(r.url).context['form'];self.assertFalse(form.is_bound);self.assertNotIn('q01',form.initial)
    def test_twenty_successive_forms_without_reselection(self):
        s=self.survey()
        for i in range(20):self.assertEqual(self.post(s).status_code,302)
        self.assertEqual(s.responses.count(),20);self.assertEqual(service.summary([self.fresh(s)])['confirmed'],20)
    def test_same_signed_post_cannot_create_two_forms(self):
        s=self.survey();token=flow.entry_token(self.user,s)
        self.assertEqual(self.post(s,submission_token=token).status_code,302);self.assertEqual(self.post(s,submission_token=token).status_code,302);self.assertEqual(s.responses.count(),1)
    def test_reused_submission_with_changed_answers_is_rejected(self):
        s=self.survey();token=flow.entry_token(self.user,s);self.post(s,submission_token=token)
        r=self.post(s,submission_token=token,q01=1);self.assertEqual(r.status_code,200);self.assertEqual(s.responses.count(),1);self.assertEqual(s.responses.get().answers['q01'],5)
    def test_creation_key_survives_later_correction(self):
        s=self.survey();v=self.values(reference='');row=service.save_entry(self.user,s.pk,v,submission_key='create-token')
        changed=self.values(row.reference,{'q01':1});service.save_entry(self.user,s.pk,changed,pk=row.pk,revision=row.revision,reason='Correcção',submission_key='edit-token')
        service.save_entry(self.user,s.pk,v,submission_key='create-token');self.assertEqual(s.responses.count(),1)
    def test_token_is_bound_to_group_user_and_revision(self):
        s=self.survey();token=flow.entry_token(self.user,s)
        with self.assertRaises(ValidationError):flow.verify_entry_token(token+'bad',self.user,s,None,0)
        with self.assertRaises(ValidationError):flow.verify_entry_token(token,self.user,s,33,0)
    def test_confirmation_requires_explicit_conference(self):
        s=self.survey();r=self.post(s,checked='');self.assertEqual(r.status_code,200);self.assertFalse(s.responses.exists())
    def test_draft_saved_without_confirmation_and_resumed(self):
        s=self.survey();r=self.post(s,action='draft',checked='');self.assertEqual(r.status_code,302);row=s.responses.get();self.assertEqual(row.state,'draft')
        form=self.client.get(reverse('formation_survey_entry_edit',args=[s.pk,row.pk])).context['form'];self.assertEqual(form.initial['q01'],5)
    def test_confirm_permission_is_separate_from_entry_permission(self):
        s=self.survey();user=get_user_model().objects.create_user('entry-only',is_staff=True)
        user.user_permissions.add(*Permission.objects.filter(codename__in=['view_training','view_traininggroup','add_formationsurveyresponse','save_partial_survey']))
        with self.assertRaises(PermissionDenied):service.save_entry(user,s.pk,self.values())
        v=self.values();v['state']='draft';self.assertEqual(service.save_entry(user,s.pk,v).state,'draft')
    def test_blank_form_excluded_from_valid_forms_not_invented_zero(self):
        s=self.survey();self.add(s,answers={'q01':None});d=service.summary([s]);self.assertEqual(d['confirmed'],1);self.assertEqual(d['valid_forms'],0);self.assertIsNone(d['questions'][0]['average'])
    def test_open_answer_only_is_valid_form(self):
        s=self.survey();v=self.values(answers={'q01':None});v['improvements']='Mais prática';service.save_entry(self.user,s.pk,v)
        d=service.summary([s]);self.assertEqual(d['valid_forms'],1);self.assertEqual(d['valid_responses'],0)
    def test_response_rate_uses_valid_forms_over_participations(self):
        s=self.survey();self.add(s);d=service.summary([s]);self.assertEqual(d['response_rate'],50)
    def test_rate_over_100_is_flagged_not_capped(self):
        s=self.survey()
        for i in range(3):self.add(s,reference=str(i))
        d=service.summary([s]);self.assertEqual(d['response_rate'],150);self.assertTrue(d['warnings'])
    def test_aggregate_valid_form_total_not_invented(self):
        s=self.survey('aggregate');self.aggregate(s,received=2,counts={'q01':[0,0,0,0,1],'q02':[0,0,0,0,1]})
        d=service.summary([s]);self.assertIsNone(d['valid_forms']);self.assertIsNone(d['response_rate'])
    def test_aggregate_unique_valid_forms_can_be_declared(self):
        s=self.survey('aggregate');self.aggregate(s,received=2,counts={'q01':[0,0,0,0,1]},valid_forms=1)
        self.assertEqual(service.summary([s])['valid_forms'],1)
    def test_aggregate_valid_total_cannot_undercount_question(self):
        s=self.survey('aggregate')
        with self.assertRaises(ValidationError):self.aggregate(s,received=2,counts={'q01':[0,0,0,0,2]},valid_forms=1)
    def test_aggregate_cannot_invent_valid_forms_without_any_answer(self):
        s=self.survey('aggregate')
        with self.assertRaises(ValidationError):self.aggregate(s,received=2,counts={'q01':[0,0,0,0,1]},valid_forms=2)
    def test_course_selection_must_match_group(self):
        from .models import Course
        other=Course.objects.create(title='Outra formação de ensaio',area='Segurança')
        r=self.client.post(reverse('formation_survey_create'),dict(course=other.pk,group=self.g1.pk,questionnaire=self.version.pk,evaluation_date='2026-01-04',mode='individual',anonymous='on'))
        self.assertEqual(r.status_code,200);self.assertFalse(FormationSurvey.objects.exists())
    def test_course_selection_can_create_existing_group_evaluation(self):
        r=self.client.post(reverse('formation_survey_create'),dict(course=self.course.pk,group=self.g1.pk,questionnaire=self.version.pk,evaluation_date='2026-01-04',mode='individual',anonymous='on'))
        self.assertEqual(r.status_code,302);self.assertEqual(FormationSurvey.objects.get().group_id,self.g1.pk)
    def test_annul_preserves_row_audit_and_removes_stats(self):
        s=self.survey();row=self.add(s);flow.annul(self.user,s.pk,row.pk,row.revision,'Transcrição em duplicado',True)
        row.refresh_from_db();self.assertEqual(row.state,'void');self.assertEqual(s.responses.count(),1);self.assertEqual(service.summary([s])['received'],0);self.assertEqual(flow.progress(s)['annulled'],1)
        self.assertTrue(AuditEvent.objects.filter(action='FORMATION_SURVEY_ENTRY_ANNULLED').exists())
    def test_annul_requires_reason_and_confirmation(self):
        s=self.survey();row=self.add(s)
        with self.assertRaises(ValidationError):flow.annul(self.user,s.pk,row.pk,1,'',True)
        with self.assertRaises(ValidationError):flow.annul(self.user,s.pk,row.pk,1,'Motivo',False)
    def test_closed_group_protects_entry_config_received_and_annul(self):
        s=self.received(self.survey(),1);row=self.add(s);s=self.close(s)
        for op in [lambda:self.add(s,reference='F2'),lambda:flow.set_received(self.user,s.pk,2,s.revision,'Motivo'),lambda:service.configure_survey(self.user,s.pk,{},s.revision,'Motivo'),lambda:flow.annul(self.user,s.pk,row.pk,row.revision,'Motivo',True)]:
            with self.subTest(op=op),self.assertRaises(ValidationError):op()
    def test_close_with_pending_requires_acknowledgement_and_reason(self):
        s=self.received(self.survey(),2);self.add(s);s=self.fresh(s);token=flow.closure_token(self.user,s)
        with self.assertRaises(ValidationError):flow.close(self.user,s.pk,token,True,False,'')
        closed=flow.close(self.user,s.pk,token,True,True,'Uma ficha por transcrever, conferência excepcional');self.assertEqual(closed.state,'closed')
    def test_non_response_does_not_block_group_closure(self):
        s=self.received(self.survey(),1);self.add(s);s=self.fresh(s)
        closed=flow.close(self.user,s.pk,flow.closure_token(self.user,s),True);self.assertEqual(closed.state,'closed');self.assertEqual(service.summary([closed])['response_rate'],50)
    def test_stale_close_confirmation_rejected(self):
        s=self.received(self.survey(),1);token=flow.closure_token(self.user,s);self.add(s)
        with self.assertRaises(ValidationError):flow.close(self.user,s.pk,token,True,True,'Conferido')
    def test_close_token_is_signed_and_user_bound(self):
        s=self.survey()
        with self.assertRaises(ValidationError):flow.close(self.user,s.pk,'fake',True,True,'Motivo')
    def test_frozen_final_result_survives_roster_changes(self):
        s=self.received(self.survey(),1);self.add(s);s=self.close(s);before=service.summary([s])
        from .models import Enrollment
        Enrollment.objects.filter(group=s.group).update(confirmation='Não participa')
        after=service.summary([self.fresh(s)]);self.assertEqual(before['participants'],after['participants']);self.assertEqual(after['status'],'final')
    def test_snapshot_integrity_checked(self):
        s=self.close(self.survey());FormationSurvey.objects.filter(pk=s.pk).update(closure_digest='bad')
        with self.assertRaises(ValidationError):service.summary([self.fresh(s)])
    def test_reopen_permission_reason_and_previous_snapshot_audit(self):
        s=self.close(self.survey())
        with self.assertRaises(ValidationError):flow.reopen(self.user,s.pk,s.revision,'',True)
        reopened=flow.reopen(self.user,s.pk,s.revision,'Correcção autorizada',True);self.assertEqual(reopened.state,'open');self.assertEqual(service.summary([reopened])['status'],'provisional')
        self.assertIn('snapshot',AuditEvent.objects.filter(action='FORMATION_SURVEY_REOPENED').last().detail)
    def test_close_and_reopen_not_available_to_reader(self):
        s=self.survey();u=get_user_model().objects.create_user('reader-wf',is_staff=True)
        u.user_permissions.add(*Permission.objects.filter(codename__in=['view_training','view_traininggroup','view_formationsurvey']))
        with self.assertRaises(PermissionDenied):flow.close(u,s.pk,'',True)
        with self.assertRaises(PermissionDenied):flow.reopen(u,s.pk,1,'Motivo',True)
    def test_weighted_consolidation_with_closed_and_open_groups(self):
        a=self.received(self.survey(),1);self.add(a,answers={'q01':1});a=self.close(a);b=self.survey(group=self.g2)
        for i in range(3):self.add(b,reference=str(i),answers={'q01':5})
        d=service.summary([a,b]);self.assertEqual(d['questions'][0]['average'],4);self.assertEqual(d['status'],'provisional')
    def test_final_pdf_excel_same_counts_and_metadata(self):
        s=self.received(self.survey(),1);self.add(s);s=self.close(s);data=service.summary([s]);book=load_workbook(BytesIO(export(data,'xlsx').content))
        self.assertEqual(book['Grupos']['H2'].value,1);self.assertEqual(book['Grupos']['J2'].value,50);self.assertEqual(book['Controlo']['B2'].value,'final')
        text=''.join(p.extract_text() for p in PdfReader(BytesIO(export(data,'pdf').content)).pages);self.assertIn('Relatório final',text);self.assertIn('50.00%',text);self.assertNotIn(self.a.name,text)
    def test_decision_views_require_permission_and_do_not_write_on_get(self):
        s=self.survey();before=AuditEvent.objects.count()
        for op in ['close','reopen']:self.assertEqual(self.client.get(reverse('formation_survey_decision',args=[s.pk,op])).status_code,200)
        self.assertEqual(AuditEvent.objects.count(),before);self.assertEqual(self.fresh(s).state,'open')
    def test_closed_ui_hides_entry_and_shows_final_report(self):
        s=self.close(self.survey());r=self.client.get(reverse('formation_survey_detail',args=[s.pk]));self.assertContains(r,'Exportar relatório final');self.assertNotContains(r,'>Registar ficha<')
    def test_received_correction_requires_current_revision_and_reason(self):
        s=self.received(self.survey(),1)
        with self.assertRaises(ValidationError):flow.set_received(self.user,s.pk,2,s.revision,'')
        with self.assertRaises(ValidationError):flow.set_received(self.user,s.pk,2,0,'Motivo')
    def test_admin_audit_does_not_link_anonymous_respondent(self):
        s=self.received(self.survey(),1);self.add(s);s=self.close(s);event=AuditEvent.objects.filter(action='FORMATION_SURVEY_CLOSED').last()
        self.assertNotIn(self.a.name,event.detail);self.assertNotIn('employee_id',event.detail);self.assertEqual(event.actor,self.user.username)
