from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from .models import Employee,Competency,RoleProfile,RoleCompetency,EvaluationCycle,CycleRater,CompetencyResponse
from .competencies import ResponseForm
from .competency_services import open_cycle,finish_cycle

class Readiness360Tests(TestCase):
    def setUp(self):
        self.owner=get_user_model().objects.create_user('responsavel360',is_staff=True)
        self.employee=Employee.objects.create(number='TEST360',name='Técnico de teste')
        self.client.force_login(self.owner)
        self.url=reverse('evaluation_profile',args=[self.employee.pk])

    def test_empty_profile_explains_source_and_provides_action_without_creating_data(self):
        page=self.client.get(self.url)
        self.assertContains(page,'Configurar competências e função')
        self.assertContains(page,'A formação registada não contém respostas de avaliação 360º.')
        self.assertNotContains(page,'<svg class="radar-svg"')
        self.assertEqual(EvaluationCycle.objects.count(),0)

    def test_prepare_from_employee_and_return_navigation(self):
        response=self.client.get(reverse('cycle_create'),{'employee':self.employee.pk})
        self.assertEqual(response.context['form'].initial['employee'],self.employee.pk)
        self.assertContains(response,'Voltar ao mapa do técnico')
        self.assertEqual(self.client.get(reverse('cycle_create'),{'employee':'invalid'}).status_code,404)
        self.assertEqual(EvaluationCycle.objects.count(),0)

    def cycle(self,submitted=3):
        role=RoleProfile.objects.create(title='Perfil de ensaio')
        for name in ['Conhecimento técnico','Aplicação no posto','Procedimentos','Resolução de problemas','Trabalho em equipa','Comunicação']:
            c=Competency.objects.create(name=name)
            RoleCompetency.objects.create(role=role,competency=c,expected=4,weight=1,validated=True,validated_by='Responsável de ensaio',validated_on=timezone.localdate())
        cycle=EvaluationCycle.objects.create(employee=self.employee,owner=self.owner,role=role,moment='Acompanhamento',start=timezone.localdate(),end=timezone.localdate(),weight_self=0,weight_manager=0,weight_peer=100,weight_trainer=0)
        raters=[]
        for i in range(3):
            user=get_user_model().objects.create_user('colega360'+str(i))
            raters.append(CycleRater.objects.create(cycle=cycle,user=user,kind='peer',authorized=True))
        open_cycle(cycle,cycle.revision)
        for rater in raters[:submitted]:
            for item in cycle.items.all():CompetencyResponse.objects.create(rater=rater,item=item,score=4,comment='PRIVATE-NOT-FOR-AGGREGATE')
            CycleRater.objects.filter(pk=rater.pk).update(submitted_at=timezone.now())
        return cycle,raters

    def test_six_axis_radar_uses_actual_closed_answers_and_never_private_comments(self):
        cycle,raters=self.cycle();finish_cycle(cycle,cycle.revision)
        page=self.client.get(self.url)
        self.assertEqual(page.context['selected']['result']['overall'],4)
        self.assertEqual(len(page.context['radar']['axes']),6)
        self.assertEqual(page.context['items'][0]['percent'],80)
        self.assertContains(page,'profile-radar-current')
        self.assertContains(page,'profile-radar-centre')
        self.assertContains(page,'3 de 3 respostas entregues')
        self.assertNotContains(page,'PRIVATE-NOT-FOR-AGGREGATE')

    def test_two_peers_and_unclosed_cycle_never_disclose_scores(self):
        cycle,raters=self.cycle(submitted=2)
        page=self.client.get(self.url)
        self.assertIsNone(page.context['selected']['result']['overall'])
        finish_cycle(cycle,cycle.revision)
        page=self.client.get(self.url)
        self.assertIsNone(page.context['selected']['result']['overall'])
        self.assertIsNone(page.context['radar']['current'])
        self.assertEqual(page.context['strengths'],[])
        self.assertNotContains(page,'PRIVATE-NOT-FOR-AGGREGATE')

    def test_click_scale_keeps_missing_distinct_and_enforces_one_to_five(self):
        cycle,raters=self.cycle(submitted=0);item=cycle.items.first()
        name='item_'+str(item.pk)
        form=ResponseForm(rater=raters[0])
        self.assertEqual(form.fields[name].widget.input_type,'radio')
        base={'revision':raters[0].revision,'reason':'Ensaio'}
        missing=ResponseForm(base|{name:''},rater=raters[0]);self.assertTrue(missing.is_valid());self.assertIsNone(missing.cleaned_data[name])
        self.assertFalse(ResponseForm(base|{name:'0'},rater=raters[0]).is_valid())
        self.assertFalse(ResponseForm(base|{name:'6'},rater=raters[0]).is_valid())

    def test_permissions_unchanged(self):
        reader=get_user_model().objects.create_user('leitor360');self.client.force_login(reader)
        self.assertEqual(self.client.get(self.url).status_code,403)
        self.assertEqual(self.client.get(reverse('cycle_create'),{'employee':self.employee.pk}).status_code,403)
